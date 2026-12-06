# Bank Internal Audit Assistant — Telegram Bot

A zero-budget, production-ready **Internal Audit Assistant Telegram Bot** designed for banking internal auditors. It ingests internal bank policies, SOPs, and National Bank directives (**including scanned image PDFs via OCR**), keeps raw PDF files strictly confidential, evaluates branch or department audit observations into the 5 standard audit report sections, and exports formatted **Audit Working Papers (`.docx` & `.xlsx`)**.

1. **Condition**
2. **Criteria** *(strictly cited from uploaded PDFs with Document Title, Section/Article, and Page Number — or `"Policy reference not found in uploaded documents."`)*
3. **Root Cause**
4. **Risk / Severity Level** *(High / Medium / Low + justification)*
5. **Recommendation**

---

## Key Features Built In

- **Scanned Image PDF OCR (English):** Automatically detects image-only scanned PDF pages and extracts text using local **Tesseract OCR** (`tesseract-ocr-eng`, zero API cost, included in `Dockerfile`) with optional Gemini Vision fallback.
- **Confidential PDF Handling (Zero File Retention):**
  - Admins (`ADMIN_USER_IDS`) and authorized personnel (`ALLOWED_USER_IDS` when `ALLOW_AUTHORIZED_UPLOADS=true`, or `UPLOADER_USER_IDS`) can upload PDFs directly in Telegram.
  - Raw PDF files are processed in a temporary file and **securely overwritten & deleted immediately** after indexing (`DELETE_RAW_PDF_AFTER_INGEST=true`)—no one can view or download the raw PDF files through the bot or from server disk.
  - Optional **AES encryption at rest** (`KB_ENCRYPTION_KEY`) encrypts stored policy text chunks inside the database.
- **Audit Working Paper Export (`.docx` & `.xlsx`):** Every finding includes inline buttons (`📄 Export Working Paper (.docx)` and `📊 Export Issue Tracker (.xlsx)`) plus `/export_docx` and `/export_xlsx` commands, generated purely in memory.
- **Render Free Tier Ready (`Dockerfile` + `render.yaml`):** Supports Telegram **Webhook mode** (`WEBHOOK_URL`) so Render auto-wakes when an auditor messages the bot, and **PostgreSQL (`DATABASE_URL`)** so your indexed knowledge base survives Render's ephemeral disk resets.

---

## Enterprise Governance Layer (30-Branch Pilot)

Beyond drafting documents, the platform now runs a real audit management
workflow for a **30-branch / 3-district pilot**:

- **Branch register & coverage** — 30 branches across Addis East, Addis West and
  Adama districts with risk tiers, last/next audit dates, and overdue detection.
- **Engagement lifecycle** — planned → fieldwork → submitted → reviewed →
  approved → locked → closed, with a branch report lock that also advances the
  audit cycle date.
- **Maker-checker enforced in code** — no self-approval, approver ≠ reviewer, and
  a distinct verifier closes remediation. Locked findings are immutable; re-opening
  requires Director authority and a written reason.
- **Hash-chained audit trail** — every action appends an immutable version with
  `prev_hash`/`hash` plus a daily anchor; `GET /api/lineage?...&verify=1` proves
  integrity and names the broken version if anything was altered.
- **Follow-up / Management Action Plan register** — owner, target date, ageing
  buckets, progress log, evidence, and segregated verification (IIA 2500).
- **Deterministic branch rating** — 5-band score computed from severity weights and
  remediation status; the model never chooses a rating.
- **Row-level access scope** — 22 roles mapped to districts/branches, fail-closed.
- **Confidentiality guardrail** — customer account numbers, phones, TINs/IDs and
  person names are replaced with reversible tokens **before** any Groq/Gemini call
  and re-hydrated locally; GL codes, amounts and voucher references are preserved.

- **Immutable evidence custody** — evidence files are encrypted in-process, stored
  content-addressed by SHA-256 in a private Supabase Storage bucket, re-verified on
  every read, verified by a second officer, and sealed when the finding is locked.
- **Board Audit Committee / NBE pack** — one-click `.docx` pack (heatmap, systemic
  patterns, ageing, NBE summary) computed from the register, with **period locking**
  that freezes the snapshot and its hash in the audit trail.
- **Deliverables that actually arrive** — every export button works in a desktop
  browser and inside Telegram: the file is sent into the chat by the bot *and* saved
  to the device where the client allows it, with single-artifact, short-lived
  download links so no passcode is ever pasted into a URL.
- **Reports that explain themselves** — every table in the Board and management
  reports is followed by deterministic commentary (what it shows, why it moved,
  what it implies, what is asked), with key messages, an explicit list of decisions
  requested, and appendices for the finding register, definitions and limitations.
- **Consolidated audit report** — enterprise, district or branch pack in **.docx**
  and a 10-sheet analyst **.xlsx**: district and branch league tables, four-period
  trend, systemic and recurring patterns, exposure ranking, MAP ageing, NBE summary
  and evidence custody, plus **QAIP metrics and all 52 IIA 2024 Standards** mapped.
- **Web sign-in for management and the Board** — email + password (scrypt) with
  **TOTP 2FA**, recovery codes, server-side sessions, lockout and a full audit trail,
  alongside the Telegram channel for auditors.

Full details: [`docs/ENTERPRISE_GOVERNANCE.md`](docs/ENTERPRISE_GOVERNANCE.md).
New Telegram commands: `/queue`, `/tickets`, `/branches`, `/engage ADE-002 2026-12`.


---

## Folder Structure

```text
bank_audit_bot/
├── Dockerfile                   # Render-ready image with Tesseract OCR (eng) & Python 3.12
├── render.yaml                  # Render Blueprint (Free Docker Web Service)
├── .env.example                 # Environment variable template
├── .gitignore                   # Excludes .env, PDFs, DB, and logs from Git
├── requirements.txt             # Python dependencies
├── run_bot.py                   # Entry point (Webhook on Render or Polling locally)
├── knowledge_base/              # Optional local folder for bulk CLI ingestion
├── data/                        # Local SQLite fallback (when DATABASE_URL is empty)
├── logs/                        # Security & access audit trail (audit_bot.log)
├── scripts/
│   ├── ingest.py                # CLI tool for indexing, updating, listing & searching PDFs
│   └── create_sample_pdfs.py    # Generates 2 sample banking PDFs for testing
├── src/
│   ├── config.py                # Env configuration loader & validator
│   ├── security.py              # User ID whitelist, Uploader/Admin RBAC, AES chunk encryption
│   ├── pdf_processor.py         # Page/section PDF extractor + Scanned PDF OCR engine
│   ├── embeddings.py            # Google Gemini free-tier embeddings (+ local fallback)
│   ├── vector_store.py          # SQLite & PostgreSQL Hybrid Vector + BM25 RRF engine
│   ├── llm_client.py            # Free-tier LLM wrapper (Gemini / Groq / local Ollama)
│   ├── audit_engine.py          # Grounded RAG prompt & strict 5-section report renderer
│   ├── exporter.py              # In-memory .docx Working Paper & .xlsx Issue Tracker
│   └── bot.py                   # Telegram handlers (Webhook/Polling, OCR upload, exports)
└── tests/
    └── test_audit_bot.py        # Automated test suite (pytest)
```

---

## Setup Guide: What You Need & How to Deploy on Render (100% Free)

### Step 1: Gather Your 4 Free Credentials
1. **Telegram Bot Token (`TELEGRAM_BOT_TOKEN`):**
   - Message **`@BotFather`** on Telegram → `/newbot` → copy the token.
2. **Authorized User IDs (`ALLOWED_USER_IDS`, `ADMIN_USER_IDS`):**
   - Have each authorized auditor and admin message **`@userinfobot`** on Telegram to get their numeric `Id`.
   - Put all authorized auditors' IDs in `ALLOWED_USER_IDS`, and lead auditor/IT admin IDs in `ADMIN_USER_IDS`.
   - With `ALLOW_AUTHORIZED_UPLOADS=true`, both Admins and authorized personnel can upload PDFs; only Admins can run `/delete_doc` or `/reload`.
3. **Free AI API Key (`GEMINI_API_KEY`):**
   - Go to **[Google AI Studio](https://aistudio.google.com/apikey)** → **Create API Key** (free tier: `gemini-3.8-flash` + `gemini-embedding-001`, no credit card required).
   - *(Alternative: Groq Free Tier `GROQ_API_KEY` with `LLM_PROVIDER=groq` and `GROQ_CHAT_MODEL=openai/gpt-oss-120b`.)*
4. **Free Persistent Cloud Database (Supabase REST API — Critical for Render Free Tier!):**
   - Render Free Web Services wipe local disk files whenever they spin down or redeploy, and Render's free Postgres expires after 30 days.
   - To keep your uploaded bank policies permanently at **$0/month**, create a free **[Supabase](https://supabase.com)** project, open **SQL Editor**, paste and run `scripts/supabase_schema.sql`, and set `SUPABASE_API_URL` + `SUPABASE_SECRET_KEY` in Render. (Or alternatively set `DATABASE_URL` for Neon/Postgres.)

### Step 2: Deploy to Render
1. Push this `bank_audit_bot/` repository to a **private** GitHub/GitLab repository (`.gitignore` already blocks `.env`, `.db`, `.log`, and `.pdf` files).
2. In **Render Dashboard**, click **New + → Blueprint** (or **New Web Service → Docker**) and select your repo.
3. Add these Environment Variables in Render:
   - `TELEGRAM_BOT_TOKEN` = your BotFather token
   - `ALLOWED_USER_IDS` = comma-separated numeric IDs
   - `ADMIN_USER_IDS` = comma-separated admin IDs
   - `ALLOW_AUTHORIZED_UPLOADS` = `true`
   - `DELETE_RAW_PDF_AFTER_INGEST` = `true`
   - `KB_ENCRYPTION_KEY` = any strong random passphrase (encrypts stored chunks in Supabase)
   - `LLM_PROVIDER` = `groq` (with `GROQ_API_KEY` & `GROQ_CHAT_MODEL=openai/gpt-oss-120b`) or `gemini` (with `GEMINI_API_KEY`)
   - `SUPABASE_API_URL` = `https://<your-project>.supabase.co/rest/v1/`
   - `SUPABASE_SECRET_KEY` = your Supabase secret key (`sb_secret_...`)
   - `WEBHOOK_URL` = your Render service URL (e.g., `https://bank-internal-audit-bot.onrender.com` — copy it from Render right after the first deploy and trigger a redeploy!)
4. **How Render Free Tier Auto-Wake Works:** Because `WEBHOOK_URL` is set, Telegram automatically wakes your Render service whenever an authorized auditor sends a message or uploads a PDF (first wake after 15 min idle takes ~30–50 seconds).

---

## Running Locally (Optional)

```bash
cd bank_audit_bot
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Fill in .env (leave WEBHOOK_URL empty for local polling)
pytest -v
python run_bot.py
```

---

## Uploading & Managing Confidential PDFs

### Method A: Directly in Telegram (Admins & Authorized Personnel)
1. Open your private chat with the bot and attach any `.pdf` (native or scanned image PDF, up to 20 MB).
2. The bot runs English OCR automatically on scanned pages, indexes the citations into your encrypted Postgres DB, **shreds the raw PDF from server disk immediately**, and deletes the chat attachment where Telegram permissions permit.
3. No command exists to download or view the original PDF file.

### Method B: Bulk Pre-Ingestion from Your PC (For Very Large Scanned PDFs)
If you have many large 100+ page scanned directives, you can pre-index them from your own PC straight into your Neon/Supabase `DATABASE_URL`:
1. Install Tesseract OCR locally, place PDFs in `knowledge_base/`, set `DATABASE_URL` and `KB_ENCRYPTION_KEY` in your local `.env`.
2. Run `python scripts/ingest.py`.
3. Render immediately sees all indexed documents without using Render's 512 MB RAM for bulk OCR!

---

## Auditor Commands

| Command | Access | Description |
| :--- | :--- | :--- |
| *(Send finding text)* | Authorized | Runs 5-section audit analysis + shows `.docx` / `.xlsx` export buttons |
| *(Send `.pdf` file)* | Admin & Authorized Uploaders | Confidentially OCRs, indexes, and purges raw PDF |
| `/export_docx` | Authorized | Exports latest finding as a formatted Word Working Paper (`.docx`) |
| `/export_xlsx` | Authorized | Exports latest finding as a color-coded Excel Issue Tracker (`.xlsx`) |
| `/list_docs` | Authorized | Lists indexed policy titles & page counts (never exposes files) |
| `/search <keywords>` | Authorized | Quick lookup of matching policy citations & page numbers |
| `/delete_doc <file>` | Admin only | Permanently deletes a policy from the knowledge base |
| `/reload` | Admin only | Syncs folder-based PDFs while preserving Telegram-uploaded docs |
