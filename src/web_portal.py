"""Unified Tornado Web Portal: /health + Confidential Browser-Side OCR Uploader (/admin-upload)."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
from http import HTTPStatus
from typing import Any

import tornado.web

from .config import Settings
from .pdf_processor import build_processed_pdf_from_pages
from .security import sanitize_pdf_filename
from .vector_store import KnowledgeBaseStore


def _check_passcode(handler: tornado.web.RequestHandler, expected_passcode: str) -> bool:
    if not expected_passcode:
        handler.set_status(HTTPStatus.SERVICE_UNAVAILABLE)
        handler.finish(
            json.dumps({"error": "Admin Upload Portal disabled: ADMIN_UPLOAD_PASSCODE is not configured."})
        )
        return False

    provided = handler.request.headers.get("X-Admin-Passcode", "").strip()
    if not provided or not hmac.compare_digest(provided, expected_passcode):
        handler.set_status(HTTPStatus.UNAUTHORIZED)
        handler.finish(json.dumps({"error": "Invalid Admin Upload Passcode."}))
        return False
    return True


class HealthHandler(tornado.web.RequestHandler):
    """Lightweight health check for Render and keep-alive pingers (GET / or /health)."""

    def get(self) -> None:
        self.set_header("Content-Type", "text/plain; charset=utf-8")
        self.set_status(HTTPStatus.OK)
        self.finish("OK")


class AdminUploadPageHandler(tornado.web.RequestHandler):
    """Serves the single-page Browser-Side OCR Uploader UI."""

    def get(self) -> None:
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.set_header("Cache-Control", "no-store")
        self.set_status(HTTPStatus.OK)
        self.finish(ADMIN_UPLOAD_HTML)


class DocsApiHandler(tornado.web.RequestHandler):
    """List or delete indexed documents (protected by X-Admin-Passcode)."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def get(self) -> None:
        if not _check_passcode(self, self.app_settings.admin_upload_passcode):
            return
        docs = await asyncio.to_thread(self.store.list_documents)
        self.finish(
            json.dumps(
                {
                    "documents": [
                        {
                            "filename": d.filename,
                            "doc_title": d.doc_title,
                            "total_pages": d.total_pages,
                            "chunk_count": d.chunk_count,
                            "source_type": d.source_type,
                            "indexed_at": d.indexed_at,
                        }
                        for d in docs
                    ]
                }
            )
        )

    async def delete(self) -> None:
        if not _check_passcode(self, self.app_settings.admin_upload_passcode):
            return
        raw_name = self.get_query_argument("filename", default="").strip()
        if not raw_name:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Missing filename query parameter."}))
            return
        safe_name = sanitize_pdf_filename(raw_name)
        deleted = await asyncio.to_thread(self.store.delete_document, safe_name)
        self.logger.info("WEB_PORTAL | DELETE %s | deleted=%s", safe_name, deleted)
        self.finish(json.dumps({"deleted": deleted, "filename": safe_name}))

    async def patch(self) -> None:
        if not _check_passcode(self, self.app_settings.admin_upload_passcode):
            return
        try:
            payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
        except Exception:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Invalid JSON payload."}))
            return
        raw_name = str(payload.get("filename") or "").strip()
        new_title = str(payload.get("doc_title") or "").strip()
        if not raw_name or not new_title:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Missing filename or doc_title."}))
            return
        safe_name = sanitize_pdf_filename(raw_name)
        renamed = await asyncio.to_thread(self.store.rename_document, safe_name, new_title)
        self.logger.info("WEB_PORTAL | RENAME %s -> %s | ok=%s", safe_name, new_title, renamed)
        self.finish(json.dumps({"renamed": renamed, "filename": safe_name, "doc_title": new_title}))


class IngestPagesHandler(tornado.web.RequestHandler):
    """Accepts pre-extracted/browser-OCR'd page texts and indexes them confidentially."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def post(self) -> None:
        if not _check_passcode(self, self.app_settings.admin_upload_passcode):
            return

        try:
            payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
        except Exception:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Invalid JSON payload."}))
            return

        raw_filename = str(payload.get("filename") or "").strip()
        if not raw_filename:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Missing filename."}))
            return

        pages = payload.get("pages")
        if not isinstance(pages, list) or not pages:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "pages must be a non-empty list."}))
            return

        safe_name = sanitize_pdf_filename(raw_filename)
        custom_title = str(payload.get("custom_title") or payload.get("doc_title") or "").strip()
        meta_title = str(payload.get("meta_title") or "").strip()
        file_hash = str(payload.get("file_hash") or "").strip()

        ordered = sorted(pages, key=lambda p: int(p.get("page_number", 0)))
        page_texts = [str(p.get("text") or "") for p in ordered]
        ocr_pages = [int(p.get("page_number", i + 1)) for i, p in enumerate(ordered) if p.get("ocr_used")]

        if not file_hash:
            file_hash = hashlib.sha256("\n".join(page_texts).encode("utf-8")).hexdigest()

        parsed = await asyncio.to_thread(
            build_processed_pdf_from_pages,
            safe_name,
            page_texts,
            file_hash,
            custom_title,
            self.app_settings.chunk_size_chars,
            self.app_settings.chunk_overlap_chars,
            ocr_pages,
            None,
            None,
            meta_title,
        )
        await asyncio.to_thread(self.store.ingest_processed_pdf, parsed, "web_portal")

        self.logger.info(
            "WEB_PORTAL | INGESTED %s | title=%s | pages=%d | ocr_pages=%d | chunks=%d",
            parsed.filename,
            parsed.doc_title,
            parsed.total_pages,
            len(parsed.ocr_pages),
            len(parsed.chunks),
        )
        self.finish(
            json.dumps(
                {
                    "ok": True,
                    "filename": parsed.filename,
                    "doc_title": parsed.doc_title,
                    "total_pages": parsed.total_pages,
                    "ocr_pages": len(parsed.ocr_pages),
                    "chunk_count": len(parsed.chunks),
                    "ocr_warning_pages": parsed.ocr_warning_pages,
                }
            )
        )


class BackfillVectorsHandler(tornado.web.RequestHandler):
    """Generates Gemini semantic vectors for already-indexed chunks missing embeddings."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def post(self) -> None:
        if not _check_passcode(self, self.app_settings.admin_upload_passcode):
            return
        res = await asyncio.to_thread(self.store.backfill_missing_embeddings, 80, 20, 0.0)
        self.logger.info("WEB_PORTAL | BACKFILL_VECTORS | %s", res)
        self.finish(json.dumps(res))


def build_web_handlers(
    settings: Settings,
    store: KnowledgeBaseStore,
    logger: logging.Logger,
) -> list[tuple[str, Any, dict[str, Any]] | tuple[str, Any]]:
    deps = {"settings": settings, "store": store, "logger": logger}
    return [
        (r"/", HealthHandler),
        (r"/health/?", HealthHandler),
        (r"/admin-upload/?", AdminUploadPageHandler),
        (r"/api/docs/?", DocsApiHandler, deps),
        (r"/api/ingest-pages/?", IngestPagesHandler, deps),
        (r"/api/backfill-vectors/?", BackfillVectorsHandler, deps),
    ]


ADMIN_UPLOAD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Bank Internal Audit — Confidential PDF Uploader</title>
  <style>
    :root { --navy:#1b365d; --bg:#f4f6f9; --card:#ffffff; --border:#d8e0eb; --ok:#166534; --err:#991b1b; }
    * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    body { margin: 0; background: var(--bg); color: #1e293b; padding: 24px; }
    .wrap { max-width: 860px; margin: 0 auto; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 22px; margin-bottom: 18px; box-shadow: 0 2px 8px rgba(15,23,42,0.04); }
    h1 { margin: 0 0 6px; color: var(--navy); font-size: 22px; }
    .sub { color: #475569; font-size: 13.5px; margin-bottom: 16px; }
    .row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
    input[type="password"] { flex: 1; min-width: 240px; padding: 10px 12px; border: 1px solid var(--border); border-radius: 7px; font-size: 14px; }
    button { background: var(--navy); color: #fff; border: none; border-radius: 7px; padding: 10px 16px; font-size: 14px; font-weight: 600; cursor: pointer; }
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    button.sec { background: #475569; }
    button.del { background: #b91c1c; padding: 5px 10px; font-size: 12px; }
    .drop { border: 2px dashed #94a3b8; border-radius: 10px; padding: 28px; text-align: center; background: #f8fafc; cursor: pointer; margin-top: 14px; }
    .drop.drag { border-color: var(--navy); background: #eff6ff; }
    .bar-bg { width: 100%; height: 10px; background: #e2e8f0; border-radius: 99px; overflow: hidden; margin: 12px 0 6px; }
    .bar { height: 100%; width: 0%; background: var(--navy); transition: width 0.2s; }
    .log { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12.5px; background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 8px; max-height: 220px; overflow-y: auto; white-space: pre-wrap; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 10px; }
    th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid var(--border); }
    th { color: var(--navy); font-weight: 700; }
    .badge { display: inline-block; padding: 2px 7px; border-radius: 5px; font-size: 11px; background: #e2e8f0; }
  </style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>🏦 Confidential Policy &amp; Directive Uploader</h1>
    <div class="sub">
      <b>Browser-Side OCR:</b> PDFs are OCR'd directly on your laptop's CPU. The raw PDF file <b>never leaves your browser</b>—only encrypted text chunks &amp; page citations are stored in Supabase. No 20 MB limit.
    </div>

    <div class="row">
      <input id="passcode" type="password" placeholder="Enter Admin Upload Passcode" autocomplete="off" />
      <button id="btnLoadDocs" class="sec" type="button">Unlock &amp; Load Indexed Docs</button>
      <button id="btnBackfill" type="button" title="Generate Gemini semantic vectors for already-uploaded chunks">⚡ Index Semantic Vectors</button>
    </div>

    <div class="row" style="margin-top:10px;">
      <input id="customTitle" type="text" style="flex:1;min-width:260px;padding:10px 12px;border:1px solid var(--border);border-radius:7px;font-size:13.5px;" placeholder="Optional: Official Procedure / NBE Directive Name (e.g., Credit Procedure Edition 2, NBE Directive No. ...)" />
    </div>

    <div id="dropZone" class="drop">
      <div><b>Drag &amp; drop PDF files here</b> or click to select (multiple PDFs supported)</div>
      <div style="font-size:12px;color:#64748b;margin-top:6px;">Supports both native text PDFs and scanned image PDFs (English OCR)</div>
      <input id="fileInput" type="file" accept="application/pdf,.pdf" multiple style="display:none" />
    </div>

    <div class="bar-bg"><div id="progBar" class="bar"></div></div>
    <div id="progText" style="font-size:13px;color:#334155;margin-bottom:10px;">Idle.</div>
    <div id="logBox" class="log">Ready. Enter your Admin Upload Passcode and select PDF files.</div>
  </div>

  <div class="card">
    <h2 style="margin:0 0 8px;color:var(--navy);font-size:17px;">📚 Indexed Confidential Knowledge Base</h2>
    <div id="docsArea" style="font-size:13px;color:#64748b;">Enter passcode and click "Unlock &amp; Load Indexed Docs".</div>
  </div>
</div>

<script src="https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js"></script>
<script type="module">
  import * as pdfjsLib from "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.8.69/build/pdf.min.mjs";
  pdfjsLib.GlobalWorkerOptions.workerSrc = "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.8.69/build/pdf.worker.min.mjs";

  const passEl = document.getElementById("passcode");
  const customTitleEl = document.getElementById("customTitle");
  const dropZone = document.getElementById("dropZone");
  const fileInput = document.getElementById("fileInput");
  const progBar = document.getElementById("progBar");
  const progText = document.getElementById("progText");
  const logBox = document.getElementById("logBox");
  const docsArea = document.getElementById("docsArea");
  const btnLoad = document.getElementById("btnLoadDocs");
  const btnBackfill = document.getElementById("btnBackfill");

  let ocrWorker = null;

  function log(msg) {
    const t = new Date().toLocaleTimeString();
    logBox.textContent += `\n[${t}] ${msg}`;
    logBox.scrollTop = logBox.scrollHeight;
  }

  async function getOcrWorker() {
    if (!ocrWorker) {
      log("Initializing English OCR engine in browser (first time only)...");
      ocrWorker = await Tesseract.createWorker("eng");
    }
    return ocrWorker;
  }

  async function sha256Hex(buffer) {
    const hashBuf = await crypto.subtle.digest("SHA-256", buffer);
    return Array.from(new Uint8Array(hashBuf)).map(b => b.toString(16).padStart(2, "0")).join("");
  }

  function extractLinesFromTextContent(content) {
    const lines = [];
    let current = "";
    let lastY = null;
    for (const item of content.items) {
      const str = item.str || "";
      const y = item.transform ? item.transform[5] : null;
      if (lastY !== null && y !== null && Math.abs(y - lastY) > 4) {
        if (current.trim()) lines.push(current.trim());
        current = str;
      } else {
        current += (current && str && !current.endsWith(" ") ? " " : "") + str;
      }
      if (item.hasEOL) {
        if (current.trim()) lines.push(current.trim());
        current = "";
        lastY = null;
      } else {
        lastY = y;
      }
    }
    if (current.trim()) lines.push(current.trim());
    return lines.join("\n");
  }

  async function processSinglePdf(file) {
    const pass = passEl.value.trim();
    if (!pass) {
      alert("Please enter the Admin Upload Passcode first.");
      return;
    }

    const buf = await file.arrayBuffer();
    const fileHash = await sha256Hex(buf);
    const pdf = await pdfjsLib.getDocument({ data: new Uint8Array(buf) }).promise;
    const meta = await pdf.getMetadata().catch(() => ({}));
    const metaTitle = (meta?.info?.Title || "").trim();

    const total = pdf.numPages;
    const pages = [];
    let ocrUsedCount = 0;
    log(`Opened ${file.name} (${total} pages, ${(file.size / 1048576).toFixed(2)} MB)`);

    for (let i = 1; i <= total; i++) {
      progBar.style.width = `${Math.round((i / total) * 100)}%`;
      progText.textContent = `${file.name}: Processing page ${i} / ${total}...`;

      const page = await pdf.getPage(i);
      const tc = await page.getTextContent();
      let text = extractLinesFromTextContent(tc).trim();
      let ocrUsed = false;

      if (text.length < 25) {
        const viewport = page.getViewport({ scale: 2.0 });
        const canvas = document.createElement("canvas");
        canvas.width = viewport.width;
        canvas.height = viewport.height;
        const ctx = canvas.getContext("2d");
        await page.render({ canvasContext: ctx, viewport }).promise;

        const worker = await getOcrWorker();
        const res = await worker.recognize(canvas);
        text = (res?.data?.text || "").trim();
        ocrUsed = true;
        ocrUsedCount++;
        canvas.width = 0;
        canvas.height = 0;
      }

      pages.push({ page_number: i, text, ocr_used: ocrUsed });
    }

    progText.textContent = `${file.name}: Uploading encrypted chunks to knowledge base...`;
    const resp = await fetch("/api/ingest-pages", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Admin-Passcode": pass,
      },
      body: JSON.stringify({
        filename: file.name,
        custom_title: customTitleEl.value.trim(),
        meta_title: metaTitle,
        file_hash: fileHash,
        pages,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data.error || `HTTP ${resp.status}`);
    }
    log(`✅ Indexed ${data.doc_title} | Pages: ${data.total_pages} | OCR'd: ${ocrUsedCount} | Chunks: ${data.chunk_count}`);
    progText.textContent = `Completed ${file.name}.`;
  }

  async function handleFiles(fileList) {
    const files = Array.from(fileList).filter(f => f.name.toLowerCase().endsWith(".pdf"));
    if (!files.length) return;
    for (const f of files) {
      try {
        await processSinglePdf(f);
      } catch (err) {
        log(`❌ Error on ${f.name}: ${err.message}`);
      }
    }
    await loadDocs();
  }

  async function loadDocs() {
    const pass = passEl.value.trim();
    if (!pass) return;
    const resp = await fetch("/api/docs", { headers: { "X-Admin-Passcode": pass } });
    const data = await resp.json();
    if (!resp.ok) {
      docsArea.innerHTML = `<span style="color:#991b1b">${data.error || "Unauthorized"}</span>`;
      return;
    }
    const docs = data.documents || [];
    if (!docs.length) {
      docsArea.textContent = "No documents indexed yet.";
      return;
    }
    let html = `<table><thead><tr><th>Official Procedure / Directive Name</th><th>Ref</th><th>Pages</th><th>Chunks</th><th>Source</th><th>Actions</th></tr></thead><tbody>`;
    for (const d of docs) {
      html += `<tr>
        <td><b>${d.doc_title.replace(/</g,"&lt;")}</b></td>
        <td><code>${d.filename.replace(/</g,"&lt;")}</code></td>
        <td>${d.total_pages}</td>
        <td>${d.chunk_count}</td>
        <td><span class="badge">${d.source_type}</span></td>
        <td style="white-space:nowrap;">
          <button class="sec ren" style="padding:5px 9px;font-size:12px;margin-right:4px;" data-fn="${encodeURIComponent(d.filename)}" data-title="${encodeURIComponent(d.doc_title)}">Rename</button>
          <button class="del" data-fn="${encodeURIComponent(d.filename)}">Delete</button>
        </td>
      </tr>`;
    }
    html += `</tbody></table>`;
    docsArea.innerHTML = html;
    docsArea.querySelectorAll("button.ren").forEach(btn => {
      btn.addEventListener("click", async () => {
        const fn = decodeURIComponent(btn.dataset.fn);
        const cur = decodeURIComponent(btn.dataset.title);
        const next = prompt(`Enter official Procedure / Policy / NBE Directive Name for ${fn}:`, cur);
        if (!next || !next.trim()) return;
        await fetch("/api/docs", {
          method: "PATCH",
          headers: { "Content-Type": "application/json", "X-Admin-Passcode": passEl.value.trim() },
          body: JSON.stringify({ filename: fn, doc_title: next.trim() }),
        });
        await loadDocs();
      });
    });
    docsArea.querySelectorAll("button.del").forEach(btn => {
      btn.addEventListener("click", async () => {
        const fn = decodeURIComponent(btn.dataset.fn);
        if (!confirm(`Delete ${fn} from knowledge base?`)) return;
        await fetch(`/api/docs?filename=${encodeURIComponent(fn)}`, {
          method: "DELETE",
          headers: { "X-Admin-Passcode": passEl.value.trim() },
        });
        await loadDocs();
      });
    });
  }

  btnLoad.addEventListener("click", loadDocs);
  btnBackfill.addEventListener("click", async () => {
    const pass = passEl.value.trim();
    if (!pass) { alert("Please enter the Admin Upload Passcode first."); return; }
    btnBackfill.disabled = true;
    log("Generating Gemini semantic vectors for existing chunks...");
    try {
      const resp = await fetch("/api/backfill-vectors", { method: "POST", headers: { "X-Admin-Passcode": pass } });
      const data = await resp.json();
      if (!resp.ok) { log("❌ " + (data.error || resp.status)); }
      else { log(`⚡ Semantic vectors: updated=${data.updated}, remaining=${data.remaining}, status=${data.status}${data.error ? " | " + data.error : ""}`); }
    } catch (e) {
      log("❌ Vector backfill error: " + e.message);
    } finally {
      btnBackfill.disabled = false;
    }
  });
  dropZone.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => handleFiles(fileInput.files));
  dropZone.addEventListener("dragover", e => { e.preventDefault(); dropZone.classList.add("drag"); });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag"));
  dropZone.addEventListener("drop", e => {
    e.preventDefault();
    dropZone.classList.remove("drag");
    handleFiles(e.dataTransfer.files);
  });
</script>
</body>
</html>
"""
