"""Modern Finance, Accounting & Internal Audit Mini App UI (Oxford Navy, Gold & Compliance Emerald)."""

ADMIN_UPLOAD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover" />
  <title>Bank Internal Audit — Fiduciary Studio &amp; Mini App</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <style>
    :root, :root[data-theme="light"] {
      --navy: #0b1f3a;
      --navy-mid: #143258;
      --gold: #b4832c;
      --gold-soft: rgba(180, 131, 44, 0.13);
      --gold-text: #8c5d12;
      --emerald: #0f766e;
      --emerald-bg: rgba(15, 118, 110, 0.12);
      --emerald-text: #0f766e;
      --amber: #b45309;
      --amber-bg: rgba(217, 119, 6, 0.13);
      --amber-text: #92400e;
      --crimson: #991b1b;
      --crimson-bg: rgba(185, 28, 28, 0.12);
      --crimson-text: #991b1b;

      --bg: #f1f5f9;
      --card: #ffffff;
      --surface: #f8fafc;
      --text: #0f172a;
      --hint: #475569;
      --border: rgba(100, 116, 139, 0.24);
      --shadow: 0 6px 20px rgba(11, 31, 58, 0.06);
      --sec-title: #143258;
      --sec-border: #143258;
      --summary-text: #143258;
      --annex-heading: #0b1f3a;
      --btn-primary: #0b1f3a;
      --sidebar-w: 248px;
    }
    :root[data-theme="dark"] {
      --navy: #0b1f3a;
      --navy-mid: #1e3a5f;
      --gold: #d4a145;
      --gold-soft: rgba(212, 161, 69, 0.16);
      --gold-text: #f3c669;
      --emerald: #0f766e;
      --emerald-bg: rgba(20, 184, 166, 0.18);
      --emerald-text: #5eead4;
      --amber: #f59e0b;
      --amber-bg: rgba(245, 158, 11, 0.18);
      --amber-text: #fcd34d;
      --crimson: #ef4444;
      --crimson-bg: rgba(239, 68, 68, 0.18);
      --crimson-text: #fca5a5;

      --bg: #0b1320;
      --card: #121d2f;
      --surface: #18263c;
      --text: #f1f5f9;
      --hint: #94a3b8;
      --border: rgba(148, 163, 184, 0.25);
      --shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
      --sec-title: #f3c669;
      --sec-border: #38bdf8;
      --summary-text: #f3c669;
      --annex-heading: #f3c669;
      --btn-primary: #1d4ed8;
    }
    *, *::before, *::after {
      box-sizing: border-box;
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
    }
    html, body {
      margin: 0;
      padding: 0;
      max-width: 100%;
      overflow-x: hidden;
      background: var(--bg);
      color: var(--text);
      font-size: 14px;
      -webkit-font-smoothing: antialiased;
    }

    /* App Shell with Collapsible Sidebar */
    .app-shell {
      display: flex;
      min-height: 100vh;
      width: 100%;
      max-width: 100%;
    }
    .sidebar {
      width: var(--sidebar-w);
      flex-shrink: 0;
      background: linear-gradient(180deg, #09182e 0%, #102a43 100%);
      color: #f8fafc;
      display: flex;
      flex-direction: column;
      border-right: 2px solid rgba(180, 131, 44, 0.45);
      transition: width 0.22s ease, transform 0.22s ease;
      z-index: 40;
    }
    .sb-head {
      padding: 16px 14px 12px;
      border-bottom: 1px solid rgba(255, 255, 255, 0.10);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .sb-logo {
      display: flex;
      align-items: center;
      gap: 9px;
      min-width: 0;
    }
    .sb-mark {
      width: 34px;
      height: 34px;
      border-radius: 9px;
      background: linear-gradient(135deg, #c99738, #9c6d1e);
      color: #ffffff;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 900;
      font-size: 16px;
      flex-shrink: 0;
      box-shadow: 0 3px 10px rgba(180, 131, 44, 0.35);
    }
    .sb-title {
      font-weight: 800;
      font-size: 14px;
      letter-spacing: -0.2px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .sb-sub {
      font-size: 10.5px;
      color: #cbd5e1;
      opacity: 0.85;
      white-space: nowrap;
    }
    .sb-collapse-btn {
      background: rgba(255, 255, 255, 0.08);
      color: #e2e8f0;
      border: 1px solid rgba(255, 255, 255, 0.14);
      border-radius: 8px;
      width: 30px;
      height: 30px;
      padding: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      flex-shrink: 0;
    }
    .sb-nav {
      padding: 12px 10px;
      display: flex;
      flex-direction: column;
      gap: 5px;
      flex: 1;
    }
    .nav-btn {
      width: 100%;
      display: flex;
      align-items: center;
      gap: 10px;
      padding: 10px 12px;
      border-radius: 10px;
      border: 1px solid transparent;
      background: transparent;
      color: #cbd5e1;
      font-size: 13px;
      font-weight: 600;
      text-align: left;
      cursor: pointer;
      transition: all 0.15s ease;
    }
    .nav-btn:hover {
      background: rgba(255, 255, 255, 0.08);
      color: #ffffff;
    }
    .nav-btn.active {
      background: linear-gradient(90deg, rgba(180, 131, 44, 0.28), rgba(180, 131, 44, 0.10));
      color: #ffffff;
      border-color: rgba(212, 161, 62, 0.55);
      box-shadow: inset 3px 0 0 #d4a13e;
    }
    .nav-ico { font-size: 16px; flex-shrink: 0; width: 22px; text-align: center; }
    .nav-lbl { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; flex: 1; }
    .nav-badge {
      font-size: 11px;
      font-weight: 800;
      padding: 2px 7px;
      border-radius: 999px;
      background: rgba(212, 161, 62, 0.25);
      color: #fde68a;
    }
    .sb-foot {
      padding: 12px 14px;
      border-top: 1px solid rgba(255, 255, 255, 0.10);
      font-size: 11px;
      color: #94a3b8;
      line-height: 1.45;
    }
    .sb-pledge {
      background: rgba(15, 118, 110, 0.20);
      border: 1px solid rgba(45, 212, 191, 0.30);
      color: #ccfbf1;
      border-radius: 9px;
      padding: 8px 10px;
      font-size: 11px;
      font-weight: 600;
    }

    /* Desktop collapsed icon rail */
    body.sb-collapsed .sidebar { width: 68px; }
    body.sb-collapsed .sb-text,
    body.sb-collapsed .nav-lbl,
    body.sb-collapsed .nav-badge,
    body.sb-collapsed .sb-foot { display: none; }
    body.sb-collapsed .sb-head { justify-content: center; flex-direction: column; gap: 8px; }
    body.sb-collapsed .nav-btn { justify-content: center; padding: 11px 6px; }

    /* Mobile drawer overlay */
    .backdrop {
      display: none;
      position: fixed;
      inset: 0;
      background: rgba(9, 24, 46, 0.55);
      backdrop-filter: blur(2px);
      z-index: 35;
    }
    .backdrop.open { display: block; }

    @media (max-width: 767px) {
      .sidebar {
        position: fixed;
        top: 0;
        left: 0;
        bottom: 0;
        transform: translateX(-100%);
        width: 262px;
      }
      .sidebar.mobile-open { transform: translateX(0); }
      body.sb-collapsed .sidebar { width: 262px; }
      body.sb-collapsed .sb-text,
      body.sb-collapsed .nav-lbl,
      body.sb-collapsed .nav-badge,
      body.sb-collapsed .sb-foot { display: block; }
      .sb-collapse-btn.desktop-only { display: none; }
    }

    /* Main Workspace */
    .main-col {
      flex: 1;
      min-width: 0;
      max-width: 100%;
      display: flex;
      flex-direction: column;
    }
    .topbar {
      position: sticky;
      top: 0;
      z-index: 20;
      background: linear-gradient(135deg, #0b1f3a 0%, #143258 100%);
      color: #ffffff;
      padding: 11px 14px;
      border-bottom: 2px solid var(--gold);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }
    .top-left {
      display: flex;
      align-items: center;
      gap: 10px;
      min-width: 0;
    }
    .menu-toggle {
      background: rgba(255, 255, 255, 0.12);
      color: #ffffff;
      border: 1px solid rgba(255, 255, 255, 0.22);
      border-radius: 9px;
      width: 36px;
      height: 36px;
      padding: 0;
      font-size: 18px;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      flex-shrink: 0;
    }
    .top-title {
      font-weight: 800;
      font-size: 15px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .top-sub {
      font-size: 11px;
      color: #e2e8f0;
      opacity: 0.85;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .pill {
      font-size: 11px;
      padding: 4px 10px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.12);
      color: #ffffff;
      border: 1px solid rgba(255, 255, 255, 0.24);
      font-weight: 700;
      white-space: nowrap;
      max-width: 46vw;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .pill.ok {
      background: rgba(15, 118, 110, 0.38);
      border-color: rgba(94, 234, 212, 0.55);
    }

    .content {
      width: 100%;
      max-width: 920px;
      margin: 0 auto;
      padding: 13px 12px calc(36px + env(safe-area-inset-bottom));
    }

    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 15px;
      margin-bottom: 12px;
      box-shadow: var(--shadow);
      max-width: 100%;
      overflow: hidden;
    }
    .card-accent {
      border-top: 3px solid var(--gold);
    }
    .card-title {
      font-weight: 800;
      font-size: 14.5px;
      color: var(--text);
      margin-bottom: 4px;
      display: flex;
      align-items: center;
      gap: 7px;
    }
    .muted {
      font-size: 12.5px;
      color: var(--hint);
      line-height: 1.48;
      overflow-wrap: anywhere;
    }
    .row {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      align-items: center;
      max-width: 100%;
    }
    .grid-2 {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 8px;
      margin-top: 10px;
    }
    input[type="password"], input[type="text"], input[type="number"], select, textarea {
      width: 100%;
      max-width: 100%;
      padding: 11px 12px;
      border: 1px solid var(--border);
      border-radius: 10px;
      font-size: 14px;
      background: var(--surface);
      color: var(--text);
      outline: none;
    }
    input:focus, select:focus, textarea:focus {
      border-color: var(--gold);
      box-shadow: 0 0 0 3px rgba(180, 131, 44, 0.16);
    }
    textarea { min-height: 104px; resize: vertical; line-height: 1.5; }

    button {
      background: var(--btn-primary);
      color: #ffffff;
      border: none;
      border-radius: 10px;
      padding: 10px 14px;
      font-size: 13px;
      font-weight: 700;
      cursor: pointer;
      max-width: 100%;
      transition: transform 0.08s ease, opacity 0.15s ease;
    }
    button:active { transform: scale(0.98); }
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    button.gold { background: linear-gradient(135deg, #b4832c, #996b1f); color: #ffffff; }
    button.emerald { background: var(--emerald); color: #ffffff; }
    button.ghost { background: var(--surface); color: var(--text); border: 1px solid var(--border); }
    button.del { background: var(--crimson-bg); color: var(--crimson-text); border: 1px solid rgba(239, 68, 68, 0.30); padding: 6px 11px; font-size: 12px; }
    button.sm { padding: 8px 11px; font-size: 12px; border-radius: 8px; }
    .theme-btn {
      background: rgba(255, 255, 255, 0.12);
      color: #ffffff;
      border: 1px solid rgba(255, 255, 255, 0.24);
      border-radius: 999px;
      padding: 5px 10px;
      font-size: 12px;
      font-weight: 700;
      display: inline-flex;
      align-items: center;
      gap: 4px;
      flex-shrink: 0;
    }
    .hidden { display: none !important; }

    .badge-row { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 11px; }
    .chip {
      font-size: 11.5px;
      font-weight: 700;
      padding: 4px 10px;
      border-radius: 999px;
      max-width: 100%;
      overflow-wrap: anywhere;
    }
    .chip.high { background: var(--crimson-bg); color: var(--crimson-text); }
    .chip.medium { background: var(--amber-bg); color: var(--amber-text); }
    .chip.low { background: var(--emerald-bg); color: var(--emerald-text); }
    .chip.gold { background: var(--gold-soft); color: var(--gold-text); }
    .chip.info { background: var(--surface); color: var(--text); border: 1px solid var(--border); }

    .sec-block {
      background: var(--surface);
      border-left: 3px solid var(--sec-border);
      border-radius: 8px;
      padding: 10px 12px;
      margin-bottom: 9px;
      max-width: 100%;
    }
    .sec-block.criteria-block { border-left-color: var(--gold); }
    .sec-title {
      font-weight: 800;
      font-size: 12px;
      color: var(--sec-title);
      margin-bottom: 5px;
      text-transform: uppercase;
      letter-spacing: 0.45px;
    }
    .sec-body {
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      word-break: break-word;
      line-height: 1.55;
      font-size: 13.5px;
    }

    /* Annex Schedule horizontal scroll container (never overflows phone viewport) */
    .annex-wrap {
      margin-top: 12px;
      border: 1px solid rgba(180, 131, 44, 0.35);
      border-radius: 11px;
      padding: 11px;
      background: var(--gold-soft);
      max-width: 100%;
    }
    .table-scroll {
      width: 100%;
      max-width: 100%;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
      margin-top: 7px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--card);
    }
    .annex-tbl {
      width: 100%;
      border-collapse: collapse;
      font-size: 12px;
      min-width: 460px;
    }
    .annex-tbl th {
      background: var(--navy);
      color: #ffffff;
      font-weight: 700;
      padding: 8px 9px;
      text-align: left;
      white-space: nowrap;
    }
    .annex-tbl td {
      padding: 7px 9px;
      border-bottom: 1px solid var(--border);
      vertical-align: top;
      color: var(--text);
    }
    .annex-tbl tr:nth-child(even) td { background: var(--surface); }

    .clarify-box {
      border: 1px solid rgba(180, 131, 44, 0.45);
      background: var(--amber-bg);
      border-radius: 14px;
      padding: 14px;
      margin-bottom: 12px;
    }
    .choice-btn {
      display: block;
      width: 100%;
      text-align: left;
      margin-top: 8px;
      background: var(--card);
      color: var(--text);
      border: 1px solid var(--border);
      white-space: normal;
      overflow-wrap: anywhere;
    }

    .drop {
      border: 2px dashed rgba(180, 131, 44, 0.55);
      border-radius: 12px;
      padding: 20px 14px;
      text-align: center;
      background: var(--surface);
      cursor: pointer;
      margin-top: 10px;
    }
    .drop.drag { border-color: var(--navy); background: rgba(11, 31, 58, 0.08); }
    .bar-bg {
      width: 100%;
      height: 8px;
      background: rgba(148, 163, 184, 0.25);
      border-radius: 99px;
      overflow: hidden;
      margin: 9px 0 6px;
    }
    .bar {
      height: 100%;
      width: 0%;
      background: linear-gradient(90deg, var(--navy), var(--gold), var(--emerald));
      border-radius: 99px;
      transition: width 0.25s ease;
    }
    .log {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11.5px;
      background: #09182e;
      color: #e2e8f0;
      padding: 10px;
      border-radius: 9px;
      max-height: 180px;
      overflow-y: auto;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      word-break: break-word;
    }
    .doc-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-left: 3px solid var(--emerald);
      border-radius: 11px;
      padding: 11px 12px;
      margin-top: 9px;
      max-width: 100%;
    }
    .doc-title { font-weight: 800; font-size: 13.5px; line-height: 1.35; overflow-wrap: anywhere; word-break: break-word; }
    .doc-fn { font-size: 11.5px; color: var(--hint); margin-top: 3px; overflow-wrap: anywhere; word-break: break-word; }
    .doc-meta { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 8px; }
    details { margin-top: 10px; max-width: 100%; }
    summary { cursor: pointer; font-weight: 700; color: var(--summary-text); font-size: 12.5px; }
    .cite-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 11px;
      margin-top: 8px;
      font-size: 12.5px;
      max-width: 100%;
      overflow-wrap: anywhere;
      word-break: break-word;
    }
    .status-toast {
      font-size: 12.5px;
      font-weight: 600;
      margin-top: 9px;
      padding: 9px 11px;
      border-radius: 9px;
      background: var(--gold-soft);
      border: 1px solid rgba(180, 131, 44, 0.30);
      overflow-wrap: anywhere;
    }
    .hint-chips { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px; }
    .sample-chip {
      font-size: 11.5px;
      padding: 5px 9px;
      border-radius: 999px;
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      cursor: pointer;
      font-weight: 600;
    }
  </style>
</head>
<body>
<div id="backdrop" class="backdrop"></div>
<div class="app-shell">
  <!-- Collapsible Navigation Sidebar -->
  <aside id="sidebar" class="sidebar">
    <div class="sb-head">
      <div class="sb-logo">
        <div class="sb-mark">IA</div>
        <div class="sb-text">
          <div class="sb-title">Audit Studio</div>
          <div class="sb-sub">Governance &amp; Assurance</div>
        </div>
      </div>
      <button id="btnCollapseDesktop" class="sb-collapse-btn desktop-only" type="button" title="Collapse sidebar">◀</button>
    </div>

    <nav class="sb-nav">
      <button class="nav-btn active" data-tab="analyzer" type="button">
        <span class="nav-ico">🔍</span>
        <span class="nav-lbl">Audit Analyzer</span>
      </button>
      <button class="nav-btn" data-tab="annex" type="button">
        <span class="nav-ico">📑</span>
        <span class="nav-lbl">Annex Schedules</span>
        <span id="annexCount" class="nav-badge">0</span>
      </button>
      <button class="nav-btn" data-tab="batch" type="button">
        <span class="nav-ico">📦</span>
        <span class="nav-lbl">Batch Tracker</span>
        <span id="batchCount" class="nav-badge">0</span>
      </button>
      <button class="nav-btn" data-tab="logs" type="button">
        <span class="nav-ico">📜</span>
        <span class="nav-lbl">Activity &amp; Logs</span>
      </button>
      <button class="nav-btn admin-only hidden" data-tab="library" type="button">
        <span class="nav-ico">📚</span>
        <span class="nav-lbl">Upload &amp; Library</span>
      </button>
      <button class="nav-btn admin-only hidden" data-tab="users" type="button">
        <span class="nav-ico">🛡️</span>
        <span class="nav-lbl">Users &amp; Access</span>
      </button>
    </nav>

    <div class="sb-foot">
      <div class="sb-pledge">
        ⚖️ <b>Fiduciary Standard</b><br/>
        Book-Grounded Criteria · Zero Fabrication · Confidential OCR
      </div>
    </div>
  </aside>

  <!-- Main Workspace -->
  <div class="main-col">
    <header class="topbar">
      <div class="top-left">
        <button id="btnMenuToggle" class="menu-toggle" type="button" aria-label="Toggle navigation">☰</button>
        <div style="min-width:0;">
          <div id="pageHeading" class="top-title">🔍 Audit Finding Analyzer</div>
          <div class="top-sub">Internal Audit · Compliance · Accountability</div>
        </div>
      </div>
      <div class="row" style="gap:6px;flex-wrap:nowrap;">
        <button id="btnThemeToggle" class="theme-btn" type="button" title="Switch Light / Dark Mode">🌙</button>
        <span id="authBadge" class="pill">Connecting...</span>
      </div>
    </header>

    <main class="content">
      <!-- Desktop browser passcode fallback (hidden automatically inside Telegram Mini App) -->
      <div id="passcodeCard" class="card card-accent hidden">
        <div class="card-title">🔐 Confidential Portal Unlock</div>
        <div class="row" style="margin-top:8px;">
          <input id="passcode" type="password" style="flex:1;min-width:180px;" placeholder="Enter Admin Upload Passcode" autocomplete="off" />
          <button id="btnUnlock" class="gold" type="button">Unlock</button>
        </div>
      </div>

      <!-- PANE 1: AUDIT ANALYZER -->
      <section id="pane-analyzer">
        <div class="card card-accent">
          <div class="card-title">Submit Audit Observation / Exception</div>
          <div class="muted" style="margin-bottom:8px;">
            Include Dr/Cr accounts, suspense serial numbers, branches, GL types, amounts, dates, aging, or approved cash limits to auto-extract an <b>Annex Schedule</b> alongside the 9-section report.
          </div>
          <textarea id="findingInput" placeholder="Example: Suspense GL 1045201 at Piassa Branch, Serial #8841, Dr ETB 125,000 dated 2026-10-20 aged 45 days (Open); Bole Branch #8890 Cr ETB 42,000 aged 18 days (Open)..."></textarea>
          <div class="hint-chips">
            <button type="button" class="sample-chip" data-sample="suspense">Preset: Suspense Aging</button>
            <button type="button" class="sample-chip" data-sample="cash">Preset: Excess Cash Annex</button>
            <button type="button" class="sample-chip" data-sample="drcr">Preset: Dr/Cr Exception</button>
          </div>
          <div class="row" style="margin-top:11px;justify-content:space-between;">
            <label style="font-size:12.5px;color:var(--hint);display:flex;align-items:center;gap:6px;cursor:pointer;">
              <input id="chkDeepDive" type="checkbox" /> 🔎 Deep-Dive All Books
            </label>
            <button id="btnAnalyze" class="gold" type="button">Analyze &amp; Extract Annex</button>
          </div>
          <div id="analyzeStatus" class="status-toast hidden"></div>
        </div>

        <div id="clarifyBox" class="clarify-box hidden">
          <div class="card-title">🤔 Quick Clarification Needed</div>
          <div id="clarifyQuestion" class="muted" style="color:var(--text);margin-bottom:6px;"></div>
          <div id="clarifyChoices"></div>
        </div>

        <div id="reportCard" class="card hidden">
          <div class="row" style="justify-content:space-between;margin-bottom:8px;">
            <div class="card-title" style="margin:0;">📋 Grounded Audit Assessment</div>
            <div class="row">
              <button id="btnSaveBatch" class="sm emerald" type="button">➕ Save Batch</button>
              <button id="btnDraftMemo" class="sm ghost" type="button">✉️ Memo</button>
            </div>
          </div>
          <div id="reportBadges" class="badge-row"></div>
          <div id="reportSections"></div>
          <div id="inlineAnnexContainer" class="hidden"></div>
          <div class="grid-2">
            <button id="btnSingleDocx" class="sm" type="button">📄 Working Paper (.docx)</button>
            <button id="btnSingleXlsx" class="sm gold" type="button">📊 Master Workbook (.xlsx)</button>
            <button id="btnSingleMgmtDocx" class="sm emerald" type="button">📑 Mgmt Report (.docx)</button>
            <button id="btnSendSingleXlsx" class="sm ghost tg-only hidden" type="button">📲 Send .xlsx to Chat</button>
            <button id="btnSendSingleDocx" class="sm ghost tg-only hidden" type="button">📲 Send WP to Chat</button>
            <button id="btnSendSingleMgmtDocx" class="sm ghost tg-only hidden" type="button">📲 Send Report to Chat</button>
          </div>
          <details id="sourcesDetails" class="hidden">
            <summary>📚 Verified Book Citations (<span id="sourcesCount">0</span>)</summary>
            <div id="sourcesList"></div>
          </details>
        </div>

        <div id="memoCard" class="card hidden">
          <div class="row" style="justify-content:space-between;margin-bottom:8px;">
            <div class="card-title" style="margin:0;">✉️ Management Audit Observation Memo</div>
            <button id="btnCopyMemo" class="sm ghost" type="button">Copy</button>
          </div>
          <div id="memoBody" class="sec-body"></div>
        </div>
      </section>

      <!-- PANE 2: ANNEX SCHEDULES -->
      <section id="pane-annex" class="hidden">
        <div class="card card-accent">
          <div class="card-title">📑 Extracted Audit Annex Schedules</div>
          <div class="muted">
            Automatically extracted schedules (Dr/Cr accounts, Suspense GL aging, Cash Management excess limits, Follow-up status). Save findings to your Batch to export all schedules together in the <b>Annex Schedules</b> Excel tab &amp; Word Working Paper.
          </div>
          <div id="annexEmpty" class="muted" style="margin-top:12px;">No annex schedules extracted yet. Submit a finding with Dr/Cr, Suspense, or Cash Limit details in the Analyzer.</div>
          <div id="annexSchedulesList"></div>
        </div>
      </section>

      <!-- PANE 3: BATCH TRACKER -->
      <section id="pane-batch" class="hidden">
        <div class="card card-accent">
          <div class="row" style="justify-content:space-between;margin-bottom:6px;">
            <div class="card-title" style="margin:0;">📦 Multi-Finding Audit Batch &amp; Deliverables</div>
            <button id="btnClearBatch" class="del" type="button">Clear All</button>
          </div>
          <div class="muted" style="margin-bottom:8px;">
            Generate all three automated deliverables from your saved findings: <b>Working Paper (.docx)</b>, <b>14-Sheet Master Workbook (.xlsx)</b>, and <b>Formal Management Audit Report (.docx)</b>.
          </div>
          <div class="grid-2" style="margin-top:6px;">
            <input id="metaEntityName" type="text" placeholder="Audited Entity / Branch (e.g. Bole Main Branch)" />
            <input id="metaAuditPeriod" type="text" placeholder="Audit Period (e.g. Q4 2026 / Oct–Dec 2026)" />
          </div>
          <input id="metaBankName" type="text" style="margin-top:7px;" placeholder="Bank / Department Header (optional, default: Commercial Bank — Internal Audit)" />
          <div class="grid-2">
            <button id="btnBatchDocx" class="sm" type="button">📦 Working Paper (.docx)</button>
            <button id="btnBatchXlsx" class="sm gold" type="button">📊 14-Sheet Master (.xlsx)</button>
            <button id="btnBatchMgmtDocx" class="sm emerald" type="button">📑 Formal Mgmt Report (.docx)</button>
            <button id="btnSendBatchXlsx" class="sm ghost tg-only hidden" type="button">📲 Send .xlsx to Chat</button>
            <button id="btnSendBatchDocx" class="sm ghost tg-only hidden" type="button">📲 Send WP to Chat</button>
            <button id="btnSendBatchMgmtDocx" class="sm ghost tg-only hidden" type="button">📲 Send Report to Chat</button>
          </div>
          <div id="batchExportStatus" class="status-toast hidden"></div>
          <div id="batchList" class="muted" style="margin-top:12px;">No findings saved yet. Analyze a finding and tap "➕ Save Batch".</div>
        </div>

        <div class="card">
          <div class="card-title">📊 → 📑 Convert Edited Master Excel (.xlsx) to Formal Word Report</div>
          <div class="muted" style="margin-bottom:9px;">
            Edited the 14-sheet Master Audit Workbook (e.g. updated management responses, owners, due dates, or rectification status)? Upload it here to regenerate the <b>Formal Consolidated Management Audit Report (.docx)</b>.
          </div>
          <input id="xlsxToReportInput" type="file" accept=".xlsx,.xlsm" style="display:none" />
          <div class="grid-2" style="margin-top:4px;">
            <button id="btnPickXlsxForReport" class="sm emerald" type="button">📤 Upload Master .xlsx → .docx Report</button>
            <button id="btnSendXlsxReportToChat" class="sm ghost tg-only hidden" type="button">📲 Upload &amp; Send Report to Chat</button>
          </div>
          <div id="xlsxToReportStatus" class="status-toast hidden"></div>
        </div>
      </section>

      <!-- PANE 4: ACTIVITY & PERSISTENT LOGS -->
      <section id="pane-logs" class="hidden">
        <div class="card card-accent">
          <div class="row" style="justify-content:space-between;margin-bottom:6px;">
            <div class="card-title" style="margin:0;">🕒 Recent Findings History (Cloud-Persisted)</div>
            <button id="btnRefreshLogs" class="sm ghost" type="button">Refresh</button>
          </div>
          <div class="muted" style="margin-bottom:8px;">
            All analyzed findings and batch items are saved securely in Supabase so nothing is lost if the server restarts.
          </div>
          <div id="historyArea" class="muted">Loading history...</div>
        </div>

        <div class="card">
          <div class="row" style="justify-content:space-between;margin-bottom:6px;">
            <div class="card-title" style="margin:0;">📜 Persistent Audit Activity Logs</div>
            <span id="logScopeBadge" class="chip info">Cloud Sync</span>
          </div>
          <div id="persistentLogsArea" class="muted">Loading persistent logs...</div>
        </div>
      </section>

      <!-- PANE 5: UPLOAD & LIBRARY (ADMIN ONLY) -->
      <section id="pane-library" class="admin-only hidden">
        <div id="uploaderCard" class="card card-accent">
          <div class="card-title">🔒 Confidential Browser-Side OCR &amp; Document Uploader</div>
          <div class="muted" style="margin-bottom:10px;">
            Upload individual files or an <b>entire folder with nested subfolders</b> (Policies, Procedures, Directives, Chart of Accounts).
            Supports <b>PDF</b> (with OCR), <b>Word</b> (<code>.docx</code>), <b>Excel</b> (<code>.xlsx/.xls</code>), <b>CSV</b> (<code>.csv</code>), and <b>Text</b> (<code>.txt/.md</code>). Raw files stay in your browser.
          </div>
          <input id="customTitle" type="text" placeholder="Official Procedure / Chart of Accounts Name (for single-file upload)" />
          <div class="grid-2" style="margin-top:9px;">
            <button id="btnPickFiles" class="sm" type="button">📄 Select File(s)</button>
            <button id="btnPickFolder" class="sm gold" type="button">📁 Upload Folder (Subfolders)</button>
          </div>
          <input id="fileInput" type="file" accept=".pdf,.docx,.xlsx,.xls,.xlsm,.csv,.txt,.md,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv,text/plain" multiple style="display:none" />
          <input id="folderInput" type="file" webkitdirectory directory multiple accept=".pdf,.docx,.xlsx,.xls,.xlsm,.csv,.txt,.md" style="display:none" />
          <div id="dropZone" class="drop">
            <div style="font-weight:700;">📂 Or drag &amp; drop a whole folder or PDF / Word / Excel / CSV files here</div>
            <div class="muted" style="font-size:11.5px;margin-top:4px;">Tip: For large multi-folder uploads, Telegram Desktop or a PC browser (Chrome/Edge) works fastest.</div>
          </div>
          <div class="row" style="margin-top:9px;gap:12px;">
            <label style="font-size:12px;color:var(--hint);display:flex;align-items:center;gap:5px;cursor:pointer;">
              <input id="chkFolderTag" type="checkbox" checked /> Tag title with subfolder (e.g. [Procedures])
            </label>
            <label style="font-size:12px;color:var(--hint);display:flex;align-items:center;gap:5px;cursor:pointer;">
              <input id="chkSkipIndexed" type="checkbox" checked /> Skip unchanged files (SHA-256)
            </label>
          </div>
          <div id="queueRow" class="row hidden" style="justify-content:space-between;margin-top:9px;">
            <div id="queueText" class="muted" style="font-weight:700;color:var(--sec-title);">Queue: 0 / 0</div>
            <button id="btnStopUploadQueue" class="del" type="button">⏹ Stop Queue</button>
          </div>
          <div class="bar-bg"><div id="progBar" class="bar"></div></div>
          <div id="progText" class="muted">Ready to upload files or an entire folder.</div>
          <details>
            <summary>Activity Log</summary>
            <div id="logBox" class="log" style="margin-top:7px;">Ready.</div>
          </details>
        </div>

        <div id="vectorCard" class="card admin-only hidden">
          <div class="card-title">⚡ AI Semantic Search Readiness</div>
          <div id="vectorText" class="muted">Checking...</div>
          <div class="muted" style="font-size:11.5px;margin-top:3px;">
            Manuals are split into searchable passages ("chunks"). Semantic vectors match audit meaning; keyword search stays active for remaining chunks.
          </div>
          <div class="bar-bg"><div id="vecBar" class="bar"></div></div>
          <div class="grid-2">
            <button id="btnBackfillStep" class="sm ghost" type="button">Index 80 Chunks</button>
            <button id="btnBackfillAuto" class="sm emerald" type="button">▶ Auto-Index All</button>
          </div>
        </div>

        <div class="card">
          <div class="row" style="justify-content:space-between;margin-bottom:4px;">
            <div class="card-title" style="margin:0;">📚 Indexed Confidential Library</div>
            <button id="btnRefreshDocs" class="sm ghost" type="button">Refresh</button>
          </div>
          <div id="docsArea" class="muted">Loading documents...</div>
        </div>
      </section>

      <!-- PANE 5: USERS & ACCESS CONTROL (ADMIN ONLY) -->
      <section id="pane-users" class="admin-only hidden">
        <div class="card card-accent">
          <div class="card-title">🛡️ Add Audit User, Role &amp; Unit Scope</div>
          <div class="muted" style="margin-bottom:10px;">
            Assign an organizational audit role and optional Branch / District / Head Office unit. Changes save permanently to Supabase and take effect immediately in @biauditbot &amp; this Mini App.
          </div>
          <div class="grid-2" style="margin-top:0;">
            <input id="newUserId" type="number" inputmode="numeric" placeholder="Telegram User ID (e.g. 512345678)" />
            <select id="newUserRole">
              <optgroup label="Branch &amp; District Audit">
                <option value="branch_auditor">Branch Operation Auditor</option>
                <option value="district_auditor">District Auditor</option>
              </optgroup>
              <optgroup label="Head Office Operation Auditors">
                <option value="ho_corporate_auditor">HO Corporate Operation Auditor</option>
                <option value="ho_kyc_auditor">HO KYC / AML Operation Auditor</option>
                <option value="ho_finance_auditor">HO Finance / GL Operation Auditor</option>
                <option value="ho_credit_auditor">HO Credit Operation Auditor</option>
                <option value="ho_trade_finance_auditor">HO Trade Finance Auditor</option>
                <option value="ho_it_digital_auditor">HO IT &amp; Digital Banking Auditor</option>
                <option value="ho_operation_auditor">HO General Operation Auditor</option>
              </optgroup>
              <optgroup label="Audit Leadership &amp; Management">
                <option value="audit_team_leader">Operation Audit Team Leader</option>
                <option value="district_manager">Operation Audit District Manager</option>
                <option value="division_manager">Division Manager</option>
              </optgroup>
              <optgroup label="Executive &amp; System Admin">
                <option value="audit_director">Internal Audit Department Director</option>
                <option value="chief_audit_officer">Chief Internal Audit Officer</option>
                <option value="admin">System Admin</option>
              </optgroup>
            </select>
          </div>
          <div class="grid-2" style="margin-top:8px;">
            <input id="newUserLabel" type="text" placeholder="Full Name (e.g. Abebe Kebede)" />
            <input id="newUserUnit" type="text" placeholder="Assigned Branch / District / HO Unit" />
          </div>
          <div class="row" style="margin-top:9px;justify-content:space-between;">
            <label style="font-size:12.5px;color:var(--hint);display:flex;align-items:center;gap:6px;cursor:pointer;">
              <input id="newUserAdmin" type="checkbox" /> 👑 Grant System Admin Access (KB Upload &amp; User Mgmt)
            </label>
            <button id="btnSaveUser" class="gold" type="button">➕ Grant / Update Access</button>
          </div>
          <div id="userStatus" class="status-toast hidden"></div>
        </div>

        <div class="card">
          <div class="row" style="justify-content:space-between;margin-bottom:6px;">
            <div class="card-title" style="margin:0;">👥 Authorized Audit Team &amp; Roles</div>
            <button id="btnRefreshUsers" class="sm ghost" type="button">Refresh</button>
          </div>
          <div id="usersArea" class="muted">Loading authorized users...</div>
        </div>

        <div class="card">
          <div class="card-title">⚖️ Role-Based Permission Matrix (Configurable)</div>
          <div class="muted" style="margin-bottom:8px;">
            Default permissions per audit role are saved in Supabase and can be customized anytime.
          </div>
          <div id="roleMatrixArea" class="muted">Loading role permissions...</div>
        </div>
      </section>
    </main>
  </div>
</div>

<script src="https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/mammoth@1.8.0/mammoth.browser.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/xlsx@0.18.5/dist/xlsx.full.min.js"></script>
<script type="module">
  import * as pdfjsLib from "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.8.69/build/pdf.min.mjs";
  pdfjsLib.GlobalWorkerOptions.workerSrc = "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.8.69/build/pdf.worker.min.mjs";

  const tg = window.Telegram?.WebApp || null;
  if (tg) {
    tg.ready();
    tg.expand();
  }
  const tgInitData = tg?.initData || "";

  function applyTheme(theme, persist = false) {
    const t = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", t);
    const btn = document.getElementById("btnThemeToggle");
    if (btn) {
      btn.textContent = t === "dark" ? "☀️" : "🌙";
      btn.title = t === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode";
    }
    if (persist) {
      try { localStorage.setItem("bank_audit_theme", t); } catch {}
    }
  }
  (function initTheme() {
    let saved = "";
    try { saved = localStorage.getItem("bank_audit_theme") || ""; } catch {}
    if (saved === "dark" || saved === "light") {
      applyTheme(saved, false);
    } else if (tg?.colorScheme === "dark" || window.matchMedia?.("(prefers-color-scheme: dark)")?.matches) {
      applyTheme("dark", false);
    } else {
      applyTheme("light", false);
    }
  })();
  document.getElementById("btnThemeToggle").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    applyTheme(cur === "dark" ? "light" : "dark", true);
  });

  let session = { authenticated: false, mode: "", user_id: 0, username: "", is_admin: false, can_upload: false };
  let currentReport = null;
  let currentSources = [];
  let ocrWorker = null;
  let autoBackfillStop = false;
  let uploadQueueStop = false;
  let indexedHashes = new Set();

  const $ = id => document.getElementById(id);
  const authBadge = $("authBadge");
  const passcodeCard = $("passcodeCard");
  const passEl = $("passcode");
  const sidebar = $("sidebar");
  const backdrop = $("backdrop");

  const TAB_TITLES = {
    analyzer: "🔍 Audit Finding Analyzer",
    annex: "📑 Extracted Annex Schedules",
    batch: "📦 Multi-Finding Batch Tracker",
    logs: "📜 Persistent Activity & History Logs",
    library: "📚 Confidential Policy Library",
    users: "🛡️ Users, Roles & Access Control",
  };

  function closeMobileDrawer() {
    sidebar.classList.remove("mobile-open");
    backdrop.classList.remove("open");
  }

  $("btnMenuToggle").addEventListener("click", () => {
    if (window.innerWidth < 768) {
      sidebar.classList.toggle("mobile-open");
      backdrop.classList.toggle("open");
    } else {
      document.body.classList.toggle("sb-collapsed");
      $("btnCollapseDesktop").textContent = document.body.classList.contains("sb-collapsed") ? "▶" : "◀";
    }
  });
  $("btnCollapseDesktop").addEventListener("click", () => {
    document.body.classList.toggle("sb-collapsed");
    $("btnCollapseDesktop").textContent = document.body.classList.contains("sb-collapsed") ? "▶" : "◀";
  });
  backdrop.addEventListener("click", closeMobileDrawer);

  function switchTab(name) {
    if ((name === "library" || name === "users") && !session.is_admin) {
      name = "analyzer";
    }
    document.querySelectorAll(".nav-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
    ["analyzer", "annex", "batch", "logs", "library", "users"].forEach(p => {
      const el = $(`pane-${p}`);
      if (p === "library" || p === "users") {
        el.classList.toggle("hidden", p !== name || !session.is_admin);
      } else {
        el.classList.toggle("hidden", p !== name);
      }
    });
    $("pageHeading").textContent = TAB_TITLES[name] || "Audit Studio";
    closeMobileDrawer();
    if (name === "library" && session.authenticated && session.is_admin) loadDocs();
    if (name === "users" && session.authenticated && session.is_admin) loadUsers();
    if (name === "logs" && session.authenticated) loadPersistentLogs();
    if (name === "batch") renderBatch();
    if (name === "annex") renderAnnexTab();
  }
  document.querySelectorAll(".nav-btn").forEach(btn => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // Preset sample triggers for Annex testing
  const PRESETS = {
    suspense: "Suspense Account Review: GL Type System Suspense 1045201, Serial #8841 at Piassa Branch has Dr ETB 125,000 dated 2026-10-20 aged 45 days (Open); Serial #8890 at Bole Branch has Cr ETB 42,000 dated 2026-11-16 aged 18 days (Open).",
    cash: "Branch Cash Management Audit: Bole Branch held actual cash ETB 850,000 against approved limit ETB 500,000 on 2026-11-20 (Open); Merkato Branch held ETB 620,000 against approved limit ETB 400,000 on 2026-11-22 (Closed).",
    drcr: "Unauthorized Fund Transfer: Ref #TRF-902 at Head Office Branch debited Customer A/C 10023456 (Dr) and credited Suspense GL 200100 (Cr) for ETB 75,000 on 2026-11-10 without customer signature verification (Follow-up: Open).",
  };
  document.querySelectorAll(".sample-chip").forEach(ch => {
    ch.addEventListener("click", () => {
      $("findingInput").value = PRESETS[ch.dataset.sample] || "";
    });
  });

  function authHeaders(extra = {}) {
    const h = { ...extra };
    if (tgInitData) h["X-Telegram-Init-Data"] = tgInitData;
    else if (passEl.value.trim()) h["X-Admin-Passcode"] = passEl.value.trim();
    return h;
  }

  let cloudBatch = [];
  function batchKey() {
    return `bank_audit_batch_v1_${session.user_id || "desktop"}`;
  }
  function loadBatch() {
    if (cloudBatch.length) return cloudBatch;
    try { return JSON.parse(localStorage.getItem(batchKey()) || "[]"); } catch { return []; }
  }
  function saveBatch(arr, syncCloud = true) {
    cloudBatch = Array.isArray(arr) ? arr : [];
    try { localStorage.setItem(batchKey(), JSON.stringify(cloudBatch)); } catch {}
    updateCounts();
    renderBatch();
    renderAnnexTab();
    if (syncCloud && session.authenticated) {
      fetch("/api/batch", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ batch: cloudBatch }),
      }).catch(() => {});
    }
  }
  async function syncBatchFromServer() {
    if (!session.authenticated) return;
    try {
      const resp = await fetch("/api/batch", { headers: authHeaders() });
      const data = await resp.json();
      if (resp.ok && Array.isArray(data.batch)) {
        const localArr = (() => { try { return JSON.parse(localStorage.getItem(batchKey()) || "[]"); } catch { return []; } })();
        if (data.batch.length > 0) {
          saveBatch(data.batch, false);
        } else if (localArr.length > 0) {
          saveBatch(localArr, true);
        } else {
          saveBatch([], false);
        }
      }
    } catch {}
  }
  function updateCounts() {
    const arr = loadBatch();
    $("batchCount").textContent = String(arr.length);
    const allWithAnnex = getAllAnnexReports();
    $("annexCount").textContent = String(allWithAnnex.length);
  }
  function getAllAnnexReports() {
    const arr = loadBatch();
    const list = [...arr];
    if (currentReport && currentReport.annex_columns?.length && currentReport.annex_rows?.length) {
      if (!list.some(r => r.condition === currentReport.condition && r.annex_title === currentReport.annex_title)) {
        list.unshift(currentReport);
      }
    }
    return list.filter(r => r.annex_columns?.length && r.annex_rows?.length);
  }

  function applySessionUI(data) {
    session = { ...data, authenticated: true };
    const roleLabel = data.role_label || (data.is_admin ? "Admin" : "Auditor");
    authBadge.textContent = data.mode === "telegram" ? `@${data.username} · ${roleLabel}` : `Desktop · ${roleLabel}`;
    authBadge.classList.add("ok");
    passcodeCard.classList.add("hidden");

    document.querySelectorAll(".admin-only").forEach(el => {
      if (el.id === "pane-library" || el.id === "pane-users") {
        if (!data.is_admin) el.classList.add("hidden");
      } else {
        el.classList.toggle("hidden", !data.is_admin);
      }
    });
    document.querySelectorAll(".tg-only").forEach(el => el.classList.toggle("hidden", data.mode !== "telegram"));
    if (data.is_admin) {
      updateVectorStats(data.vector_stats);
    }
    updateCounts();
    syncBatchFromServer();
  }

  function updateVectorStats(vs) {
    if (!vs) return;
    const total = vs.total_chunks || 0;
    const vec = vs.vectorized_chunks || 0;
    const pct = total ? Math.round((vec / total) * 100) : 0;
    const rem = Math.max(0, total - vec);
    $("vectorText").textContent = rem === 0 && total > 0
      ? `All ${total} passages indexed (100% AI Semantic Search ready)`
      : `${vec} / ${total} passages indexed (${pct}%) · ${rem} remaining`;
    $("vecBar").style.width = `${pct}%`;
  }

  async function initAuth() {
    if (!tgInitData) {
      authBadge.textContent = "Locked";
      passcodeCard.classList.remove("hidden");
      return;
    }
    try {
      const resp = await fetch("/api/me", { headers: authHeaders() });
      const data = await resp.json();
      if (!resp.ok) {
        authBadge.textContent = data.error || "Access Denied";
        return;
      }
      applySessionUI(data);
      if (data.is_admin) loadDocs();
    } catch (e) {
      authBadge.textContent = "Connection Error";
    }
  }

  $("btnUnlock").addEventListener("click", async () => {
    if (!passEl.value.trim()) return;
    const resp = await fetch("/api/me", { headers: authHeaders() });
    const data = await resp.json();
    if (!resp.ok) { alert(data.error || "Invalid Passcode"); return; }
    applySessionUI(data);
    if (data.is_admin) loadDocs();
  });

  // -------- TAB 1: ANALYZER --------
  const SECTION_LABELS = [
    ["condition", "1. Condition"],
    ["criteria", "2. Criteria (Strictly Grounded)"],
    ["root_cause", "3. Root Cause"],
    ["risk_type", "4. Risk Type"],
    ["risk_severity", "5. Risk / Severity Level"],
    ["control_gap", "6. Control Gap Classification"],
    ["potential_impact", "7. Potential Impact / Exposure"],
    ["recommendation", "8. Recommendation & Action Plan"],
    ["verification_evidence", "9. Verification Evidence for Closure"],
  ];

  function buildAnnexTableHtml(rep) {
    if (!rep?.annex_columns?.length || !rep?.annex_rows?.length) return "";
    let h = `<div class="annex-wrap"><div class="row" style="justify-content:space-between;"><b style="color:var(--annex-heading);">📑 ${escapeHtml(rep.annex_title || "Annex Schedule")}</b><span class="chip gold">${rep.annex_rows.length} row(s)</span></div>`;
    h += `<div class="table-scroll"><table class="annex-tbl"><thead><tr>`;
    rep.annex_columns.forEach(c => { h += `<th>${escapeHtml(c)}</th>`; });
    h += `</tr></thead><tbody>`;
    rep.annex_rows.forEach(row => {
      h += `<tr>`;
      rep.annex_columns.forEach((_, idx) => { h += `<td>${escapeHtml(row[idx] ?? "")}</td>`; });
      h += `</tr>`;
    });
    h += `</tbody></table></div></div>`;
    return h;
  }

  async function runAnalysis(findingText, allowClarification = true) {
    const txt = (findingText || "").trim();
    if (!txt) return;
    if (!session.authenticated) { alert("Unlock the portal first."); return; }

    const status = $("analyzeStatus");
    status.textContent = "🔎 Searching bank manuals & generating grounded analysis...";
    status.classList.remove("hidden");
    $("btnAnalyze").disabled = true;
    $("clarifyBox").classList.add("hidden");
    $("memoCard").classList.add("hidden");

    try {
      const resp = await fetch("/api/analyze", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          finding: txt,
          allow_clarification: allowClarification,
          deep_dive: $("chkDeepDive").checked,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        status.textContent = "❌ " + (data.error || resp.status);
        return;
      }
      status.classList.add("hidden");

      if (data.type === "clarification") {
        $("clarifyQuestion").textContent = data.question;
        const box = $("clarifyChoices");
        box.innerHTML = "";
        data.choices.forEach(c => {
          const b = document.createElement("button");
          b.className = "choice-btn";
          b.textContent = `▸ ${c}`;
          b.addEventListener("click", () => runAnalysis(`${data.original_finding} (Context: ${c})`, false));
          box.appendChild(b);
        });
        const allBtn = document.createElement("button");
        allBtn.className = "choice-btn";
        allBtn.textContent = "🔍 Analyze All / General";
        allBtn.addEventListener("click", () => runAnalysis(data.original_finding, false));
        box.appendChild(allBtn);
        $("clarifyBox").classList.remove("hidden");
        return;
      }

      currentReport = data.report;
      currentSources = data.sources || [];
      renderReport(currentReport, currentSources);
      updateCounts();
    } catch (e) {
      status.textContent = "❌ Error: " + e.message;
    } finally {
      $("btnAnalyze").disabled = false;
    }
  }

  function renderReport(rep, sources) {
    const sevRaw = (rep.risk_severity || "").split("—")[0].trim();
    const sevLow = sevRaw.toLowerCase();
    const sevClass = sevLow.includes("high") ? "high" : (sevLow.includes("low") ? "low" : "medium");
    const badges = $("reportBadges");
    badges.innerHTML = "";
    const addChip = (txt, cls) => {
      if (!txt) return;
      const sp = document.createElement("span");
      sp.className = `chip ${cls}`;
      sp.textContent = txt;
      badges.appendChild(sp);
    };
    addChip(`Risk: ${sevRaw || "Medium"}`, sevClass);
    if (rep.audit_area) addChip(`🏛️ ${rep.audit_area}`, "info");
    if (Number(rep.exposure_etb) > 0) addChip(`ETB ${Number(rep.exposure_etb).toLocaleString()}`, "gold");
    addChip((rep.risk_type || "").split("\n")[0].slice(0, 40), "gold");
    if (rep.annex_rows?.length) addChip(`📑 Annex: ${rep.annex_rows.length} row(s)`, "info");

    const container = $("reportSections");
    container.innerHTML = "";
    SECTION_LABELS.forEach(([key, label]) => {
      const blk = document.createElement("div");
      blk.className = "sec-block" + (key === "criteria" ? " criteria-block" : "");
      const t = document.createElement("div");
      t.className = "sec-title";
      t.textContent = label;
      const b = document.createElement("div");
      b.className = "sec-body";
      b.textContent = rep[key] || "";
      blk.appendChild(t);
      blk.appendChild(b);
      container.appendChild(blk);
    });

    const annexHtml = buildAnnexTableHtml(rep);
    $("inlineAnnexContainer").innerHTML = annexHtml;
    $("inlineAnnexContainer").classList.toggle("hidden", !annexHtml);

    $("sourcesCount").textContent = String(sources.length);
    const sList = $("sourcesList");
    sList.innerHTML = "";
    sources.forEach(s => {
      const d = document.createElement("div");
      d.className = "cite-card";
      d.innerHTML = `<b>${escapeHtml(s.doc_title)}</b> · p.${s.page_number}<div class="muted" style="font-size:11.5px;margin-top:2px;">${escapeHtml(s.section_heading)} (score ${s.score})</div><div style="margin-top:5px;white-space:pre-wrap;">${escapeHtml(s.excerpt)}</div>`;
      sList.appendChild(d);
    });
    $("sourcesDetails").classList.toggle("hidden", sources.length === 0);
    $("reportCard").classList.remove("hidden");
  }

  function renderAnnexTab() {
    const list = getAllAnnexReports();
    $("annexEmpty").classList.toggle("hidden", list.length > 0);
    const box = $("annexSchedulesList");
    box.innerHTML = "";
    list.forEach((rep, idx) => {
      const wrap = document.createElement("div");
      wrap.style.marginTop = "12px";
      wrap.innerHTML = buildAnnexTableHtml(rep) + `<div class="grid-2" style="margin-top:7px;"><button class="sm gold ax-xlsx" data-i="${idx}">📊 Export Annex (.xlsx)</button><button class="sm ax-docx" data-i="${idx}">📄 Working Paper (.docx)</button></div>`;
      wrap.querySelector(".ax-xlsx").addEventListener("click", () => doExport([rep], "master_xlsx", false));
      wrap.querySelector(".ax-docx").addEventListener("click", () => doExport([rep], "docx", false));
      box.appendChild(wrap);
    });
  }

  $("btnAnalyze").addEventListener("click", () => runAnalysis($("findingInput").value, true));

  $("btnSaveBatch").addEventListener("click", () => {
    if (!currentReport) return;
    const arr = loadBatch();
    if (!arr.some(r => r.condition === currentReport.condition && r.criteria === currentReport.criteria)) {
      arr.push(currentReport);
      saveBatch(arr);
      $("btnSaveBatch").textContent = `✅ Saved (${arr.length})`;
      setTimeout(() => { $("btnSaveBatch").textContent = "➕ Save Batch"; }, 1400);
    }
  });

  $("btnDraftMemo").addEventListener("click", async () => {
    if (!currentReport) return;
    $("btnDraftMemo").disabled = true;
    try {
      const resp = await fetch("/api/memo", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ report: currentReport }),
      });
      const data = await resp.json();
      if (resp.ok) {
        $("memoBody").textContent = data.memo;
        $("memoCard").classList.remove("hidden");
      } else {
        alert(data.error || "Memo failed");
      }
    } finally {
      $("btnDraftMemo").disabled = false;
    }
  });

  $("btnCopyMemo").addEventListener("click", () => {
    navigator.clipboard?.writeText($("memoBody").textContent);
    $("btnCopyMemo").textContent = "Copied!";
    setTimeout(() => { $("btnCopyMemo").textContent = "Copy"; }, 1200);
  });

  function getExportMetadata() {
    const meta = {};
    const ent = ($("metaEntityName")?.value || "").trim();
    const per = ($("metaAuditPeriod")?.value || "").trim();
    const bnk = ($("metaBankName")?.value || "").trim();
    if (ent) meta.entity_name = ent;
    if (per) meta.audit_period = per;
    if (bnk) meta.bank_name = bnk;
    return meta;
  }

  async function doExport(reports, format, sendToChat) {
    if (!reports.length) { alert("No findings to export."); return; }
    const toast = $("batchExportStatus");
    if (format === "mgmt_docx" && toast && !$("pane-batch").classList.contains("hidden")) {
      toast.textContent = "⏳ Building Formal Management Audit Report (.docx)...";
      toast.classList.remove("hidden");
    }
    try {
      const resp = await fetch("/api/export", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          format,
          reports,
          send_to_chat: sendToChat,
          metadata: getExportMetadata(),
        }),
      });
      if (sendToChat) {
        const data = await resp.json();
        if (!resp.ok) alert(data.error || "Failed to send to chat");
        else if (tg?.showAlert) tg.showAlert(`Sent ${data.filename} to your Telegram chat!`);
        else alert(`Sent ${data.filename} to your Telegram chat!`);
        return;
      }
      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        alert(data.error || "Export failed");
        return;
      }
      const blob = await resp.blob();
      const disp = resp.headers.get("Content-Disposition") || "";
      const m = disp.match(/filename="([^"]+)"/);
      const extFallback = format.includes("xlsx") ? "xlsx" : "docx";
      const fname = m ? m[1] : `Audit_Export.${extFallback}`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } finally {
      if (toast) toast.classList.add("hidden");
    }
  }

  $("btnSingleDocx").addEventListener("click", () => currentReport && doExport([currentReport], "docx", false));
  $("btnSingleXlsx").addEventListener("click", () => currentReport && doExport([currentReport], "master_xlsx", false));
  $("btnSingleMgmtDocx").addEventListener("click", () => currentReport && doExport([currentReport], "mgmt_docx", false));
  $("btnSendSingleDocx").addEventListener("click", () => currentReport && doExport([currentReport], "docx", true));
  $("btnSendSingleXlsx").addEventListener("click", () => currentReport && doExport([currentReport], "master_xlsx", true));
  $("btnSendSingleMgmtDocx").addEventListener("click", () => currentReport && doExport([currentReport], "mgmt_docx", true));

  // -------- TAB 3: BATCH TRACKER --------
  function renderBatch() {
    const arr = loadBatch();
    const box = $("batchList");
    if (!arr.length) {
      box.innerHTML = 'No findings saved yet. Analyze a finding and tap "➕ Save Batch".';
      return;
    }
    box.innerHTML = "";
    arr.forEach((r, idx) => {
      const sev = (r.risk_severity || "").split("—")[0].trim() || "Medium";
      const sevCls = sev.toLowerCase().includes("high") ? "high" : (sev.toLowerCase().includes("low") ? "low" : "medium");
      const axBadge = r.annex_rows?.length ? `<span class="chip gold">📑 ${r.annex_rows.length} annex row(s)</span>` : "";
      const item = document.createElement("div");
      item.className = "cite-card";
      item.innerHTML = `
        <div class="row" style="justify-content:space-between;">
          <div class="row"><span class="chip ${sevCls}">#${idx + 1} · ${escapeHtml(sev)}</span>${axBadge}</div>
          <button class="del" data-idx="${idx}">Remove</button>
        </div>
        <div style="margin-top:6px;"><b>Condition:</b> ${escapeHtml((r.condition || "").slice(0, 220))}</div>
        <div class="muted" style="margin-top:4px;"><b>Criteria:</b> ${escapeHtml((r.criteria || "").slice(0, 180))}</div>
      `;
      item.querySelector("button.del").addEventListener("click", () => {
        const next = loadBatch();
        next.splice(idx, 1);
        saveBatch(next);
      });
      box.appendChild(item);
    });
  }

  $("btnClearBatch").addEventListener("click", () => saveBatch([]));
  $("btnBatchDocx").addEventListener("click", () => doExport(loadBatch(), "docx", false));
  $("btnBatchXlsx").addEventListener("click", () => doExport(loadBatch(), "master_xlsx", false));
  $("btnBatchMgmtDocx").addEventListener("click", () => doExport(loadBatch(), "mgmt_docx", false));
  $("btnSendBatchDocx").addEventListener("click", () => doExport(loadBatch(), "docx", true));
  $("btnSendBatchXlsx").addEventListener("click", () => doExport(loadBatch(), "master_xlsx", true));
  $("btnSendBatchMgmtDocx").addEventListener("click", () => doExport(loadBatch(), "mgmt_docx", true));

  let pendingXlsxSendToChat = false;
  $("btnPickXlsxForReport").addEventListener("click", () => {
    pendingXlsxSendToChat = false;
    $("xlsxToReportInput").value = "";
    $("xlsxToReportInput").click();
  });
  $("btnSendXlsxReportToChat").addEventListener("click", () => {
    pendingXlsxSendToChat = true;
    $("xlsxToReportInput").value = "";
    $("xlsxToReportInput").click();
  });
  $("xlsxToReportInput").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const status = $("xlsxToReportStatus");
    status.textContent = `⏳ Parsing ${file.name} and generating Formal Management Report (.docx)...`;
    status.classList.remove("hidden");
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let bin = "";
      for (let i = 0; i < bytes.length; i += 8192) {
        bin += String.fromCharCode(...bytes.subarray(i, i + 8192));
      }
      const b64 = btoa(bin);
      const resp = await fetch("/api/xlsx-to-report", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          filename: file.name,
          content_base64: b64,
          metadata: getExportMetadata(),
          send_to_chat: pendingXlsxSendToChat,
        }),
      });
      if (pendingXlsxSendToChat) {
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.error || "Conversion failed");
        status.textContent = `✅ Sent ${data.filename} (${data.finding_count} findings) to Telegram chat!`;
        return;
      }
      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        throw new Error(data.error || "Conversion failed");
      }
      const blob = await resp.blob();
      const disp = resp.headers.get("Content-Disposition") || "";
      const m = disp.match(/filename="([^"]+)"/);
      const fname = m ? m[1] : "Formal_Management_Audit_Report.docx";
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      status.textContent = `✅ Generated & downloaded ${fname}`;
    } catch (err) {
      status.textContent = `❌ ${err.message}`;
    }
  });

  // -------- TAB 4: BROWSER OCR UPLOADER & LIBRARY --------
  function log(msg) {
    const box = $("logBox");
    box.textContent += `\n${msg}`;
    box.scrollTop = box.scrollHeight;
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
  }

  async function ensureOcrWorker() {
    if (!ocrWorker) {
      log("Loading English OCR engine (one-time ~10 MB)...");
      ocrWorker = await Tesseract.createWorker("eng");
    }
    return ocrWorker;
  }

  async function sha256Hex(buf) {
    const hashBuf = await crypto.subtle.digest("SHA-256", buf);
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

  const SUPPORTED_EXTS = [".pdf", ".docx", ".xlsx", ".xls", ".xlsm", ".csv", ".txt", ".md"];
  function isSupportedDocName(name) {
    const lower = String(name || "").toLowerCase();
    return SUPPORTED_EXTS.some(ext => lower.endsWith(ext));
  }

  function paginateBlocks(blocks, maxChars = 2400) {
    const pages = [];
    let buf = [];
    let curLen = 0;
    for (const raw of blocks) {
      const b = String(raw || "").trim();
      if (!b) continue;
      if (buf.length && curLen + b.length + 2 > maxChars) {
        pages.push(buf.join("\n\n"));
        buf = [b];
        curLen = b.length;
      } else {
        buf.push(b);
        curLen += b.length + 2;
      }
    }
    if (buf.length) pages.push(buf.join("\n\n"));
    return pages.length ? pages : [""];
  }

  async function extractDocxPages(buf) {
    if (!window.mammoth) throw new Error("Word (.docx) parser still loading — please retry in 2 seconds.");
    const res = await window.mammoth.convertToHtml({ arrayBuffer: buf });
    const parser = new DOMParser();
    const doc = parser.parseFromString(res.value || "", "text/html");
    const blocks = [];
    for (const el of Array.from(doc.body.children)) {
      const tag = el.tagName.toLowerCase();
      if (tag === "table") {
        const rows = [];
        for (const tr of Array.from(el.querySelectorAll("tr"))) {
          const cells = Array.from(tr.querySelectorAll("th,td")).map(td => td.textContent.replace(/\s+/g, " ").trim());
          if (cells.some(Boolean)) rows.push(cells.join(" | "));
        }
        if (rows.length) blocks.push(rows.join("\n"));
      } else if (tag === "ul" || tag === "ol") {
        const items = Array.from(el.querySelectorAll("li")).map(li => "• " + li.textContent.replace(/\s+/g, " ").trim());
        if (items.length) blocks.push(items.join("\n"));
      } else {
        const txt = el.textContent.replace(/\s+/g, " ").trim();
        if (txt) blocks.push(txt);
      }
    }
    return paginateBlocks(blocks);
  }

  function extractSpreadsheetPages(buf, fileName) {
    if (!window.XLSX) throw new Error("Excel/CSV parser still loading — please retry in 2 seconds.");
    const wb = window.XLSX.read(new Uint8Array(buf), { type: "array" });
    const allPages = [];
    const rowsPerPage = 35;
    for (const sheetName of wb.SheetNames) {
      const ws = wb.Sheets[sheetName];
      const rawRows = window.XLSX.utils.sheet_to_json(ws, { header: 1, defval: "" });
      const nonEmpty = rawRows
        .map(r => (Array.isArray(r) ? r.map(c => String(c ?? "").replace(/\s+/g, " ").trim()) : []))
        .filter(r => r.some(Boolean));
      if (!nonEmpty.length) continue;

      const headerLine = nonEmpty[0].filter(Boolean).join(" | ") || nonEmpty[0].join(" | ");
      const dataRows = nonEmpty.slice(1);
      if (!dataRows.length) {
        allPages.push(`Sheet: ${sheetName}\nColumns: ${headerLine}`);
        continue;
      }
      for (let i = 0; i < dataRows.length; i += rowsPerPage) {
        const batch = dataRows.slice(i, i + rowsPerPage);
        const lines = [`Sheet: ${sheetName}`, `Columns: ${headerLine}`];
        for (const r of batch) {
          const trimmed = [...r];
          while (trimmed.length && !trimmed[trimmed.length - 1]) trimmed.pop();
          if (trimmed.length) lines.push(trimmed.join(" | "));
        }
        allPages.push(lines.join("\n"));
      }
    }
    return allPages.length ? allPages : [""];
  }

  function extractTextPages(buf) {
    const txt = new TextDecoder("utf-8", { fatal: false }).decode(new Uint8Array(buf));
    const blocks = txt.split(/\n\s*\n/).map(b => b.trim()).filter(Boolean);
    return paginateBlocks(blocks);
  }

  async function processSingleDocument(entry, batchMode = false, idx = 1, queueTotal = 1) {
    if (!session.authenticated || !session.can_upload) {
      alert("Upload permission required.");
      return "error";
    }
    const file = entry.file || entry;
    const relPath = entry.relativePath || file.webkitRelativePath || file.name;
    const displayName = relPath || file.name;
    const lowerName = file.name.toLowerCase();

    if (tg?.enableClosingConfirmation) tg.enableClosingConfirmation();
    try {
      const buf = await file.arrayBuffer();
      const fileHash = await sha256Hex(buf);
      if ($("chkSkipIndexed").checked && indexedHashes.has(fileHash)) {
        log(`⏭ Skipped unchanged: ${displayName}`);
        $("progText").textContent = `[${idx}/${queueTotal}] Skipped unchanged: ${displayName}`;
        return "skipped";
      }

      let pages = [];
      let metaTitle = "";
      let ocrUsedCount = 0;

      if (lowerName.endsWith(".pdf")) {
        const pdf = await pdfjsLib.getDocument({ data: new Uint8Array(buf) }).promise;
        const meta = await pdf.getMetadata().catch(() => ({}));
        metaTitle = (meta?.info?.Title || "").trim();
        const total = pdf.numPages;
        if (total > 50 && window.innerWidth < 650) {
          log(`⚠️ Large PDF (${total}p) on mobile: keep screen awake until done.`);
        }
        log(`Opened PDF ${displayName} (${total} pages)`);
        for (let i = 1; i <= total; i++) {
          if (uploadQueueStop) return "stopped";
          $("progBar").style.width = `${Math.round((i / total) * 100)}%`;
          $("progText").textContent = `[${idx}/${queueTotal}] ${displayName}: Page ${i} / ${total}...`;
          const page = await pdf.getPage(i);
          const textContent = await page.getTextContent();
          let text = extractLinesFromTextContent(textContent);

          if (text.replace(/\s+/g, "").length < 40) {
            const viewport = page.getViewport({ scale: 1.8 });
            const canvas = document.createElement("canvas");
            canvas.width = viewport.width;
            canvas.height = viewport.height;
            const ctx = canvas.getContext("2d");
            await page.render({ canvasContext: ctx, viewport }).promise;
            const worker = await ensureOcrWorker();
            const res = await worker.recognize(canvas);
            text = (res.data?.text || "").trim();
            ocrUsedCount++;
            canvas.width = 0; canvas.height = 0;
          }
          pages.push(text);
        }
      } else if (lowerName.endsWith(".docx")) {
        $("progBar").style.width = "60%";
        $("progText").textContent = `[${idx}/${queueTotal}] Extracting Word document: ${displayName}...`;
        pages = await extractDocxPages(buf);
        log(`Extracted Word ${displayName} (${pages.length} sections)`);
      } else if (lowerName.endsWith(".xlsx") || lowerName.endsWith(".xls") || lowerName.endsWith(".xlsm") || lowerName.endsWith(".csv")) {
        $("progBar").style.width = "60%";
        $("progText").textContent = `[${idx}/${queueTotal}] Extracting Spreadsheet/CSV: ${displayName}...`;
        pages = extractSpreadsheetPages(buf, file.name);
        log(`Extracted Spreadsheet ${displayName} (${pages.length} data blocks)`);
      } else if (lowerName.endsWith(".txt") || lowerName.endsWith(".md")) {
        $("progBar").style.width = "60%";
        pages = extractTextPages(buf);
        log(`Extracted Text ${displayName} (${pages.length} sections)`);
      } else {
        log(`⚠️ Skipped unsupported format: ${displayName}`);
        return "skipped";
      }

      $("progBar").style.width = "92%";
      $("progText").textContent = `[${idx}/${queueTotal}] ${displayName}: Uploading encrypted chunks...`;
      const resp = await fetch("/api/ingest-pages", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          filename: file.name,
          relative_path: relPath,
          include_folder_in_title: $("chkFolderTag").checked,
          custom_title: batchMode ? "" : $("customTitle").value.trim(),
          meta_title: metaTitle,
          file_hash: fileHash,
          pages,
          ocr_pages: ocrUsedCount > 0 ? Array.from({ length: pages.length }, (_, k) => k + 1) : [],
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
      indexedHashes.add(fileHash);
      $("progBar").style.width = "100%";
      log(`✅ Indexed ${data.doc_title} (${data.total_pages} section/p, ${data.chunk_count} chunks)`);
      $("progText").textContent = `Done: ${data.doc_title}`;
      return "indexed";
    } finally {
      if (tg?.disableClosingConfirmation) tg.disableClosingConfirmation();
    }
  }

  async function handleFiles(fileOrEntryList) {
    const entries = Array.from(fileOrEntryList || [])
      .map(item => (item && item.file ? item : { file: item, relativePath: item?.webkitRelativePath || item?.name || "" }))
      .filter(e => e.file && isSupportedDocName(e.file.name))
      .sort((a, b) => a.relativePath.localeCompare(b.relativePath));

    if (!entries.length) {
      log("ℹ️ No supported files (.pdf, .docx, .xlsx, .xls, .csv, .txt, .md) found.");
      return;
    }

    if ($("chkSkipIndexed").checked && session.is_admin) {
      try { await loadDocs(); } catch {}
    }

    uploadQueueStop = false;
    const isBatch = entries.length > 1;
    $("queueRow").classList.toggle("hidden", !isBatch);
    let indexed = 0, skipped = 0, failed = 0;

    for (let i = 0; i < entries.length; i++) {
      if (uploadQueueStop) {
        log(`⏹ Upload queue stopped (${i}/${entries.length} processed).`);
        break;
      }
      const cur = entries[i];
      $("queueText").textContent = `Queue: ${i + 1} / ${entries.length} · ${cur.relativePath}`;
      try {
        const res = await processSingleDocument(cur, isBatch, i + 1, entries.length);
        if (res === "indexed") indexed++;
        else if (res === "skipped") skipped++;
        else if (res === "stopped") break;
      } catch (err) {
        failed++;
        log(`❌ Error on ${cur.relativePath}: ${err.message}`);
      }
    }
    await loadDocs();
    $("queueText").textContent = `Finished: ${indexed} indexed · ${skipped} skipped · ${failed} failed`;
    if (isBatch) {
      $("progText").textContent = `Folder complete: ${indexed} indexed, ${skipped} skipped, ${failed} error(s).`;
    }
  }

  async function collectDroppedDocEntries(dataTransfer) {
    const items = Array.from(dataTransfer?.items || []);
    const hasEntries = items.some(it => typeof it.webkitGetAsEntry === "function");
    if (!hasEntries) {
      return Array.from(dataTransfer?.files || []).map(f => ({ file: f, relativePath: f.name }));
    }

    const collected = [];
    async function walkEntry(entry, prefix = "") {
      if (!entry) return;
      if (entry.isFile) {
        const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
        if (file && isSupportedDocName(file.name)) {
          collected.push({ file, relativePath: prefix ? `${prefix}/${file.name}` : file.name });
        }
      } else if (entry.isDirectory) {
        const reader = entry.createReader();
        const readAll = async () => {
          const all = [];
          while (true) {
            const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
            if (!batch || !batch.length) break;
            all.push(...batch);
          }
          return all;
        };
        const children = await readAll();
        const nextPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
        for (const ch of children) {
          await walkEntry(ch, nextPrefix);
        }
      }
    }

    for (const it of items) {
      const entry = it.webkitGetAsEntry();
      if (entry) await walkEntry(entry, "");
    }
    return collected;
  }

  async function loadDocs() {
    const resp = await fetch("/api/docs", { headers: authHeaders() });
    const data = await resp.json();
    if (!resp.ok) { $("docsArea").textContent = data.error || "Failed to load docs."; return; }
    updateVectorStats(data.vector_stats);
    const docs = data.documents || [];
    indexedHashes = new Set(docs.map(d => d.file_hash).filter(Boolean));
    if (!docs.length) { $("docsArea").textContent = "No documents indexed yet."; return; }

    let html = "";
    for (const d of docs) {
      html += `<div class="doc-card">
        <div class="doc-title">${escapeHtml(d.doc_title)}</div>
        <div class="doc-fn">${escapeHtml(d.filename)}</div>
        <div class="doc-meta">
          <span class="chip info">${d.total_pages} pages · ${d.chunk_count} chunks</span>
          ${session.is_admin ? `<div class="row">
            <button class="sm ghost ren" data-fn="${encodeURIComponent(d.filename)}" data-title="${encodeURIComponent(d.doc_title)}">Rename</button>
            <button class="del" data-fn="${encodeURIComponent(d.filename)}">Delete</button>
          </div>` : ""}
        </div>
      </div>`;
    }
    $("docsArea").innerHTML = html;

    if (session.is_admin) {
      $("docsArea").querySelectorAll("button.ren").forEach(btn => {
        btn.addEventListener("click", async () => {
          const fn = decodeURIComponent(btn.dataset.fn);
          const cur = decodeURIComponent(btn.dataset.title);
          const next = prompt(`Official Procedure / Directive Name for ${fn}:`, cur);
          if (!next || !next.trim()) return;
          await fetch("/api/docs", {
            method: "PATCH",
            headers: authHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({ filename: fn, doc_title: next.trim() }),
          });
          await loadDocs();
        });
      });
      $("docsArea").querySelectorAll("button.del").forEach(btn => {
        btn.addEventListener("click", async () => {
          const fn = decodeURIComponent(btn.dataset.fn);
          if (!confirm(`Delete ${fn}?`)) return;
          await fetch(`/api/docs?filename=${encodeURIComponent(fn)}`, { method: "DELETE", headers: authHeaders() });
          await loadDocs();
        });
      });
    }
  }

  async function runBackfillStep() {
    const resp = await fetch("/api/backfill-vectors", { method: "POST", headers: authHeaders() });
    const data = await resp.json();
    if (data.vector_stats) updateVectorStats(data.vector_stats);
    log(`⚡ Vector index: updated=${data.updated || 0}, remaining=${data.remaining ?? "?"}, status=${data.status}${data.error ? " | " + data.error : ""}`);
    return data;
  }

  $("btnBackfillStep").addEventListener("click", async () => {
    $("btnBackfillStep").disabled = true;
    try { await runBackfillStep(); } finally { $("btnBackfillStep").disabled = false; }
  });

  $("btnBackfillAuto").addEventListener("click", async () => {
    if ($("btnBackfillAuto").dataset.running === "1") {
      autoBackfillStop = true;
      return;
    }
    autoBackfillStop = false;
    $("btnBackfillAuto").dataset.running = "1";
    $("btnBackfillAuto").textContent = "⏹ Stop Indexing";
    try {
      while (!autoBackfillStop) {
        const res = await runBackfillStep();
        if (!res.remaining || res.status === "complete" || res.status === "error") break;
        const waitMs = res.status === "quota_paused" ? 63000 : 52000;
        log(`Waiting ${Math.round(waitMs / 1000)}s for Gemini free-tier window...`);
        await new Promise(r => setTimeout(r, waitMs));
      }
    } finally {
      $("btnBackfillAuto").dataset.running = "0";
      $("btnBackfillAuto").textContent = "▶ Auto-Index All";
    }
  });

  $("btnRefreshDocs").addEventListener("click", loadDocs);

  // -------- TAB 4: PERSISTENT LOGS & HISTORY --------
  async function loadPersistentLogs() {
    if (!session.authenticated) return;
    const resp = await fetch("/api/logs", { headers: authHeaders() });
    const data = await resp.json();
    if (!resp.ok) {
      $("persistentLogsArea").textContent = data.error || "Failed to load logs.";
      return;
    }
    $("logScopeBadge").textContent = data.scope === "all" ? "Department-Wide" : "My Activity";

    const hist = data.history || [];
    if (!hist.length) {
      $("historyArea").textContent = "No findings analyzed yet.";
    } else {
      const hBox = $("historyArea");
      hBox.innerHTML = "";
      hist.slice(0, 15).forEach((h, idx) => {
        const div = document.createElement("div");
        div.className = "cite-card";
        const sev = (h.risk_severity || "").split("—")[0].trim() || "Medium";
        const sevCls = sev.toLowerCase().includes("high") ? "high" : (sev.toLowerCase().includes("low") ? "low" : "medium");
        div.innerHTML = `
          <div class="row" style="justify-content:space-between;">
            <div class="row"><span class="chip ${sevCls}">${escapeHtml(sev)}</span><span class="chip info">${escapeHtml(h.audit_area || "General")}</span></div>
            <span class="muted" style="font-size:11px;">${escapeHtml(h.saved_at || "")}</span>
          </div>
          <div style="margin-top:5px;font-weight:700;">${escapeHtml(h.finding_title || (h.condition || "").slice(0, 90))}</div>
          <div class="muted" style="margin-top:3px;">${escapeHtml((h.condition || "").slice(0, 180))}</div>
          <div class="row" style="margin-top:7px;">
            <button class="sm ghost h-open" data-i="${idx}">🔍 Open</button>
            <button class="sm emerald h-batch" data-i="${idx}">➕ Add to Batch</button>
          </div>
        `;
        div.querySelector(".h-open").addEventListener("click", () => {
          currentReport = h;
          currentSources = [];
          renderReport(h, []);
          switchTab("analyzer");
        });
        div.querySelector(".h-batch").addEventListener("click", () => {
          const arr = loadBatch();
          if (!arr.some(r => r.condition === h.condition && r.criteria === h.criteria)) {
            arr.push(h);
            saveBatch(arr);
          }
        });
        hBox.appendChild(div);
      });
    }

    const logs = data.logs || [];
    if (!logs.length) {
      $("persistentLogsArea").textContent = "No activity logs recorded yet.";
    } else {
      $("persistentLogsArea").innerHTML = logs.slice(0, 80).map(l => `
        <div class="cite-card" style="padding:7px 9px;">
          <div class="row" style="justify-content:space-between;">
            <b>${escapeHtml(l.action || "")}</b>
            <span class="muted" style="font-size:11px;">${escapeHtml(l.ts || "")}</span>
          </div>
          <div class="muted" style="font-size:11.5px;">@${escapeHtml(l.username || "")} (${escapeHtml(l.role || "")}) · ${escapeHtml(l.status || "OK")}</div>
          ${l.detail ? `<div style="font-size:12px;margin-top:2px;">${escapeHtml(l.detail)}</div>` : ""}
        </div>
      `).join("");
    }
  }
  $("btnRefreshLogs").addEventListener("click", loadPersistentLogs);

  // -------- TAB 5: USERS & ACCESS (ADMIN ONLY) --------
  function renderRoleMatrix(roles, permKeys) {
    const box = $("roleMatrixArea");
    if (!roles || !roles.length || !permKeys) {
      box.textContent = "No roles loaded.";
      return;
    }
    let html = `<div class="table-scroll"><table class="annex-tbl"><thead><tr><th>Audit Role</th>`;
    permKeys.forEach(pk => { html += `<th>${escapeHtml(pk.label)}</th>`; });
    html += `</tr></thead><tbody>`;
    roles.forEach(r => {
      html += `<tr><td><b>${escapeHtml(r.label)}</b><div class="muted" style="font-size:10.5px;">${escapeHtml(r.tier)}</div></td>`;
      permKeys.forEach(pk => {
        const checked = r.permissions?.[pk.key] ? "checked" : "";
        const disabled = (r.code === "admin" || r.code === "chief_audit_officer" || r.code === "audit_director") ? "disabled" : "";
        html += `<td style="text-align:center;"><input type="checkbox" class="rm-chk" data-role="${escapeHtml(r.code)}" data-perm="${escapeHtml(pk.key)}" ${checked} ${disabled} /></td>`;
      });
      html += `</tr>`;
    });
    html += `</tbody></table></div>`;
    box.innerHTML = html;

    box.querySelectorAll("input.rm-chk").forEach(chk => {
      chk.addEventListener("change", async () => {
        const roleCode = chk.dataset.role;
        const roleObj = roles.find(x => x.code === roleCode);
        if (!roleObj) return;
        const nextPerms = { ...(roleObj.permissions || {}), [chk.dataset.perm]: chk.checked };
        const resp = await fetch("/api/roles", {
          method: "POST",
          headers: authHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ role: roleCode, permissions: nextPerms }),
        });
        const res = await resp.json();
        if (resp.ok) {
          roleObj.permissions = nextPerms;
          const st = $("userStatus");
          st.classList.remove("hidden");
          st.textContent = `✅ Updated permission matrix for ${roleObj.label}.`;
        }
      });
    });
  }

  function renderUsers(users) {
    if (!users || !users.length) {
      $("usersArea").textContent = "No authorized users configured.";
      return;
    }
    let html = "";
    for (const u of users) {
      const isAdm = Boolean(u.is_admin);
      const badgeCls = isAdm ? "chip gold" : "chip low";
      const roleLbl = u.role_label || u.role || "Auditor";
      const badgeTxt = isAdm ? `👑 ${roleLbl}` : `👤 ${roleLbl}`;
      const srcTxt = u.source === "env" ? "Env Config" : (u.source === "env+db" ? "Env + DB" : "Added by Admin");
      const canEdit = !(u.source === "env" && isAdm);
      const toggleAdmin = !isAdm;
      const toggleLbl = isAdm ? "Remove Admin" : "Grant Admin";
      html += `<div class="doc-card">
        <div class="row" style="justify-content:space-between;">
          <div class="doc-title" style="margin:0;">${escapeHtml(u.label || `User ${u.user_id}`)}</div>
          <span class="${badgeCls}">${escapeHtml(badgeTxt)}</span>
        </div>
        <div class="doc-fn">Telegram ID: <code>${u.user_id}</code>${u.unit ? " · Unit: <b>" + escapeHtml(u.unit) + "</b>" : ""} · ${escapeHtml(srcTxt)}${u.added_at ? " · " + escapeHtml(u.added_at) : ""}</div>
        <div class="doc-meta">
          <span class="chip info">${escapeHtml(u.tier || "Audit Team")}</span>
          <div class="row">
            ${canEdit ? `<button class="sm ghost u-adm" data-uid="${u.user_id}" data-role="${escapeHtml(u.role)}" data-adm="${toggleAdmin}" data-lbl="${encodeURIComponent(u.label || "")}" data-unit="${encodeURIComponent(u.unit || "")}">${toggleLbl}</button>` : ""}
            ${u.removable ? `<button class="del u-del" data-uid="${u.user_id}">Revoke</button>` : ""}
          </div>
        </div>
      </div>`;
    }
    $("usersArea").innerHTML = html;

    $("usersArea").querySelectorAll("button.u-adm").forEach(btn => {
      btn.addEventListener("click", async () => {
        await upsertUser(
          Number(btn.dataset.uid),
          btn.dataset.role,
          decodeURIComponent(btn.dataset.lbl || ""),
          decodeURIComponent(btn.dataset.unit || ""),
          btn.dataset.adm === "true"
        );
      });
    });
    $("usersArea").querySelectorAll("button.u-del").forEach(btn => {
      btn.addEventListener("click", async () => {
        const uid = Number(btn.dataset.uid);
        if (!confirm(`Revoke access for Telegram ID ${uid}?`)) return;
        const resp = await fetch(`/api/users?user_id=${uid}`, { method: "DELETE", headers: authHeaders() });
        const data = await resp.json();
        const st = $("userStatus");
        st.classList.remove("hidden");
        if (!resp.ok) { st.textContent = data.error || "Could not revoke user."; return; }
        st.textContent = `🗑️ Revoked access for Telegram ID ${uid}.`;
        renderUsers(data.users || []);
      });
    });
  }

  async function loadUsers() {
    if (!session.is_admin) return;
    const resp = await fetch("/api/users", { headers: authHeaders() });
    const data = await resp.json();
    if (!resp.ok) { $("usersArea").textContent = data.error || "Failed to load users."; return; }
    renderUsers(data.users || []);
    renderRoleMatrix(data.roles || [], data.permission_keys || []);
  }

  async function upsertUser(uid, role, label, unit = "", isAdmin = null) {
    const st = $("userStatus");
    st.classList.remove("hidden");
    st.textContent = "Saving access permissions...";
    const body = { user_id: uid, role, label, unit };
    if (isAdmin !== null) body.is_admin = isAdmin;
    const resp = await fetch("/api/users", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(body),
    });
    const data = await resp.json();
    if (!resp.ok) { st.textContent = `❌ ${data.error || "Failed to save user."}`; return; }
    st.textContent = `✅ Saved Telegram ID ${uid} as ${data.user?.role || role}${unit ? " (" + unit + ")" : ""}.`;
    renderUsers(data.users || []);
  }

  $("newUserRole").addEventListener("change", () => {
    const r = $("newUserRole").value;
    $("newUserAdmin").checked = ["audit_director", "chief_audit_officer", "admin"].includes(r);
  });

  $("btnSaveUser").addEventListener("click", async () => {
    const uid = Number($("newUserId").value.trim());
    if (!uid || uid <= 0) {
      $("userStatus").classList.remove("hidden");
      $("userStatus").textContent = "Please enter a valid numeric Telegram User ID.";
      return;
    }
    await upsertUser(
      uid,
      $("newUserRole").value,
      $("newUserLabel").value.trim(),
      $("newUserUnit").value.trim(),
      $("newUserAdmin").checked
    );
    $("newUserId").value = "";
    $("newUserLabel").value = "";
    $("newUserUnit").value = "";
  });
  $("btnRefreshUsers").addEventListener("click", loadUsers);

  $("btnPickFiles").addEventListener("click", () => $("fileInput").click());
  $("btnPickFolder").addEventListener("click", () => $("folderInput").click());
  $("btnStopUploadQueue").addEventListener("click", () => { uploadQueueStop = true; });
  $("dropZone").addEventListener("click", () => $("fileInput").click());
  $("fileInput").addEventListener("change", () => { handleFiles($("fileInput").files); $("fileInput").value = ""; });
  $("folderInput").addEventListener("change", () => { handleFiles($("folderInput").files); $("folderInput").value = ""; });
  $("dropZone").addEventListener("dragover", e => { e.preventDefault(); $("dropZone").classList.add("drag"); });
  $("dropZone").addEventListener("dragleave", () => $("dropZone").classList.remove("drag"));
  $("dropZone").addEventListener("drop", async e => {
    e.preventDefault();
    $("dropZone").classList.remove("drag");
    const entries = await collectDroppedDocEntries(e.dataTransfer);
    handleFiles(entries);
  });

  initAuth();
</script>
</body>
</html>
"""
