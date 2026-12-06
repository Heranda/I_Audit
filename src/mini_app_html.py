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

    /* Enterprise register: KPI tiles, register tables, workflow state pills */
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(104px, 1fr));
      gap: 8px;
      margin-bottom: 10px;
    }
    .kpi {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 9px 10px;
      min-width: 0;
    }
    .kpi-v { font-size: 17px; font-weight: 800; color: var(--sec-title); line-height: 1.15; overflow-wrap: anywhere; }
    .kpi-l { font-size: 10px; text-transform: uppercase; letter-spacing: 0.45px; color: var(--hint); margin-top: 3px; }
    .reg-tbl { width: 100%; border-collapse: collapse; font-size: 12px; min-width: 560px; }
    .reg-tbl th {
      text-align: left; padding: 7px 8px; background: var(--navy); color: #fff;
      font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.4px; position: sticky; top: 0;
    }
    .reg-tbl td { padding: 7px 8px; border-bottom: 1px solid var(--border); vertical-align: top; }
    .reg-tbl tr:nth-child(even) td { background: var(--surface); }
    .reg-tbl code { font-size: 11px; }
    .state-pill {
      display: inline-block; font-size: 10px; font-weight: 800; padding: 2px 7px;
      border-radius: 999px; text-transform: uppercase; letter-spacing: 0.3px; white-space: nowrap;
    }
    .st-draft { background: var(--surface); color: var(--hint); border: 1px solid var(--border); }
    .st-submitted { background: var(--gold-soft); color: var(--gold-text); }
    .st-returned { background: var(--crimson-bg); color: var(--crimson-text); }
    .st-reviewed { background: var(--amber-bg); color: var(--amber-text); }
    .st-approved { background: var(--emerald-bg); color: var(--emerald-text); }
    .st-locked { background: var(--navy); color: #fff; }
    .st-open { background: var(--amber-bg); color: var(--amber-text); }

    /* ---- web identity sign-in ---- */
    .login-overlay {
      position: fixed; inset: 0; z-index: 900;
      background: radial-gradient(circle at 30% 20%, #12294a 0%, #081426 60%, #050b16 100%);
      display: flex; align-items: center; justify-content: center; padding: 18px;
    }
    .login-card {
      width: min(420px, 100%); background: var(--surface);
      border: 1px solid var(--border); border-radius: 18px; padding: 22px 20px 18px;
      box-shadow: 0 24px 60px rgba(4, 12, 26, 0.55);
    }
    .login-brand { font-size: 12px; letter-spacing: .14em; text-transform: uppercase; color: var(--gold); font-weight: 700; }
    .login-title { font-size: 22px; font-weight: 800; color: var(--text); margin: 4px 0 12px; }
    .login-steps { font-size: 12px; color: var(--hint); margin-bottom: 12px; line-height: 1.5; }
    .login-label { display: block; font-size: 11.5px; font-weight: 700; color: var(--hint); margin: 10px 0 4px; text-transform: uppercase; letter-spacing: .06em; }
    .login-card input { width: 100%; box-sizing: border-box; }
    .login-btn { width: 100%; margin-top: 14px; }
    .login-hint { font-size: 12.5px; color: var(--hint); margin-bottom: 6px; }
    .login-link { background: none; border: none; color: var(--gold-text, var(--gold)); font-size: 12px; font-weight: 600; text-decoration: underline; cursor: pointer; padding: 6px 0; }
    .login-help { font-size: 11.5px; color: var(--hint); line-height: 1.55; margin-top: 8px; }
    .login-msg { font-size: 12.5px; min-height: 18px; margin-top: 10px; color: var(--crimson, #b3261e); }
    .login-msg.ok { color: var(--emerald-text, #1b7a3f); }
    .login-foot { border-top: 1px solid var(--border); margin-top: 14px; padding-top: 10px; font-size: 11.5px; color: var(--hint); display: flex; flex-direction: column; gap: 2px; }
    .totp-secret { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px; background: var(--navy); color: #fff; padding: 8px 10px; border-radius: 8px; letter-spacing: .12em; word-break: break-all; }
    .rec-code-list { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12.5px; line-height: 1.7; columns: 2; }
    .st-active { background: var(--surface); color: var(--hint); border: 1px solid var(--border); }
    .st-verified { background: var(--emerald-bg); color: var(--emerald-text); }
    .st-sealed { background: var(--navy); color: #fff; }
    .st-closed { background: var(--emerald-bg); color: var(--emerald-text); }
    .st-in-progress, .st-ready { background: var(--gold-soft); color: var(--gold-text); }
    .reg-toolbar { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin-bottom: 8px; }
    .reg-toolbar input, .reg-toolbar select { flex: 1 1 130px; min-width: 0; padding: 8px 10px; font-size: 12.5px; }
    .reg-note { font-size: 11.5px; color: var(--hint); line-height: 1.45; }
    .reg-actions { display: flex; gap: 5px; flex-wrap: wrap; }
    .reg-actions button { padding: 5px 9px; font-size: 11px; border-radius: 7px; }
    .scope-banner {
      background: var(--gold-soft); border: 1px solid rgba(180, 131, 44, 0.35);
      color: var(--gold-text); border-radius: 9px; padding: 8px 10px; font-size: 12px;
      font-weight: 700; margin-bottom: 9px; line-height: 1.4;
    }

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
      <button class="nav-btn" data-tab="branches" type="button">
        <span class="nav-ico">🏦</span>
        <span class="nav-lbl">Branches &amp; Engagements</span>
        <span id="branchBadge" class="nav-badge">30</span>
      </button>
      <button class="nav-btn" data-tab="review" type="button">
        <span class="nav-ico">🗂️</span>
        <span class="nav-lbl">Review Queue</span>
        <span id="queueBadge" class="nav-badge">0</span>
      </button>
      <button class="nav-btn" data-tab="followup" type="button">
        <span class="nav-ico">⏰</span>
        <span class="nav-lbl">Follow-Up &amp; MAP</span>
        <span id="ticketBadge" class="nav-badge">0</span>
      </button>
      <button class="nav-btn" data-tab="reports" type="button">
        <span class="nav-ico">📑</span>
        <span class="nav-lbl">Consolidated Reports</span>
      </button>
      <button class="nav-btn" data-tab="boardpack" type="button">
        <span class="nav-ico">📊</span>
        <span class="nav-lbl">Board Pack</span>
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

  <!-- WEB IDENTITY SIGN-IN (management / Board users who do not use Telegram) -->
  <div id="loginOverlay" class="login-overlay hidden">
    <div class="login-card">
      <div class="login-brand">🏦 Bank Internal Audit</div>
      <div class="login-title">Sign in</div>
      <div class="login-steps" id="loginSteps">Loading sign-in…</div>

      <div id="loginStepPassword">
        <label class="login-label" for="loginEmail">Work email</label>
        <input id="loginEmail" type="email" autocomplete="username" placeholder="name@bank.example" />
        <label class="login-label" for="loginPassword">Password</label>
        <input id="loginPassword" type="password" autocomplete="current-password" placeholder="Your password" />
        <button id="btnLoginNext" class="gold login-btn" type="button">Continue</button>
      </div>

      <div id="loginStepTotp" class="hidden">
        <div class="login-hint">Enter the 6-digit code from your authenticator app.</div>
        <input id="loginTotp" type="text" inputmode="numeric" maxlength="7" autocomplete="one-time-code" placeholder="123456" />
        <button id="btnLoginTotp" class="gold login-btn" type="button">Verify &amp; sign in</button>
        <button id="btnUseRecovery" class="login-link" type="button">Use a recovery code instead</button>
      </div>

      <div id="loginStepRecovery" class="hidden">
        <div class="login-hint">Enter one of the 8 single-use emergency codes you saved at enrolment.</div>
        <input id="loginRecovery" type="text" placeholder="ABCDE-FGHIJ" />
        <button id="btnLoginRecovery" class="gold login-btn" type="button">Verify &amp; sign in</button>
      </div>

      <div id="loginMsg" class="login-msg"></div>

      <div class="login-foot">
        <span>Auditor on Telegram? Open @biauditbot → 🏦 Internal Audit.</span>
        <button id="btnShowPasscode" class="login-link" type="button">Use the admin passcode instead</button>
        <div class="login-help">
          No web account yet? One has to be created for you in <b>🛡️ Users &amp; Access → 🔑 Web Identities</b>
          (an administrator can sign in with the passcode to do it). Your first sign-in uses the temporary
          password you were given, then you choose your own and set up the 6-digit authenticator.
        </div>
      </div>
    </div>
  </div>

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



      <!-- PANE: CONSOLIDATED REPORTS, QAIP & IIA CONFORMANCE -->
      <section id="pane-reports" class="hidden">
        <div class="card card-accent">
          <div class="row" style="justify-content:space-between;margin-bottom:8px;">
            <div class="card-title" style="margin:0;">📑 Consolidated Audit Reports</div>
            <button id="btnRefreshReports" class="sm ghost" type="button">Refresh</button>
          </div>
          <div class="muted" style="margin-bottom:8px;">
            One consolidated pack covering the enterprise, a district or a single branch: KPIs against the prior
            period, district and branch league tables, heatmap, four-period trend, systemic and recurring patterns,
            exposures, MAP ageing, NBE summary, evidence custody, QAIP metrics and the IIA Standards conformance map.
            Every figure is computed from the register.
          </div>
          <div class="reg-toolbar">
            <input id="reportPeriod" type="text" placeholder="Period (e.g. 2026-Q4)" />
            <select id="reportScope">
              <option value="enterprise">Scope — Enterprise (all branches in my scope)</option>
              <option value="district">Scope — One district</option>
              <option value="branch">Scope — One branch</option>
            </select>
            <select id="reportDistrict" class="hidden"></select>
            <select id="reportBranch" class="hidden"></select>
            <button id="btnReportPreview" class="sm ghost" type="button">🔍 Preview</button>
            <button id="btnReportDocx" class="sm gold" type="button">⬇ Consolidated .docx</button>
            <button id="btnReportXlsx" class="sm emerald" type="button">⬇ Analyst .xlsx</button>
            <button id="btnQaipDocx" class="sm ghost" type="button">⬇ QAIP report .docx</button>
          </div>
          <div id="reportStatus" class="status-toast hidden"></div>
          <div id="reportKpis" class="kpi-grid"></div>
          <div id="reportBody" class="muted">Choose a period and preview the consolidated position.</div>
        </div>

        <div class="card">
          <div class="row" style="justify-content:space-between;margin-bottom:6px;">
            <div class="card-title" style="margin:0;">✅ QAIP Metrics &amp; IIA Standards Conformance</div>
            <span id="qaipBadge" class="chip info">—</span>
          </div>
          <div id="qaipArea" class="muted">Loading quality metrics…</div>
        </div>
      </section>
      <!-- PANE: BOARD AUDIT COMMITTEE / NBE PACK -->
      <section id="pane-boardpack" class="hidden">
        <div class="card card-accent">
          <div class="row" style="justify-content:space-between;margin-bottom:8px;">
            <div class="card-title" style="margin:0;">📊 Board Audit Committee &amp; NBE Pack</div>
            <button id="btnRefreshPack" class="sm ghost" type="button">Refresh</button>
          </div>
          <div class="muted" style="margin-bottom:8px;">
            Every figure is computed from the audit register — no model writes a number. Locking a period
            freezes the snapshot and its SHA-256 in the immutable trail; re-opening needs the Director or
            the CIAO and a written reason.
          </div>
          <div class="reg-toolbar">
            <input id="packPeriod" type="text" placeholder="Period (e.g. 2026-Q4)" />
            <button id="btnPackPreview" class="sm ghost" type="button">🔍 Preview</button>
            <button id="btnPackDocx" class="sm gold" type="button">⬇ Download .docx</button>
            <button id="btnPackLock" class="sm emerald" type="button">🔒 Lock period</button>
            <button id="btnPackUnlock" class="sm del" type="button">🔓 Re-open</button>
          </div>
          <div id="packStatus" class="status-toast hidden"></div>
          <div id="packBanner" class="scope-banner hidden"></div>
          <div id="packKpis" class="kpi-grid"></div>
          <div id="packBody" class="muted">Choose a period and preview the pack.</div>
        </div>

        <div class="card">
          <div class="card-title">🗄️ Reporting Periods</div>
          <div id="periodArea" class="muted">Loading periods…</div>
        </div>
      </section>
      <!-- PANE: BRANCH DIRECTORY, ENGAGEMENTS & PORTFOLIO DASHBOARD -->
      <section id="pane-branches" class="hidden">
        <div class="card card-accent">
          <div class="row" style="justify-content:space-between;margin-bottom:8px;">
            <div class="card-title" style="margin:0;">🏦 Branch Audit Portfolio (30-Branch Pilot)</div>
            <button id="btnRefreshRegister" class="sm ghost" type="button">Refresh</button>
          </div>
          <div id="scopeBanner" class="scope-banner">Resolving your organisational scope…</div>
          <div id="dashKpis" class="kpi-grid"></div>
          <div id="dashExtra" class="reg-note"></div>
        </div>

        <div class="card">
          <div class="card-title">🔎 Branch Register</div>
          <div class="reg-toolbar">
            <select id="brDistrict"><option value="">All districts in my scope</option></select>
            <input id="brSearch" type="text" placeholder="Search branch name / code / city" />
          </div>
          <div id="branchArea" class="muted">Loading branch register…</div>
        </div>

        <div class="card">
          <div class="card-title">📋 Engagements (Branch Audit Lifecycle)</div>
          <div class="grid-2" style="margin-top:0;">
            <select id="engBranch"></select>
            <input id="engPeriod" type="text" placeholder="Period (e.g. 2026-12)" />
          </div>
          <div class="grid-2" style="margin-top:8px;">
            <input id="engHours" type="number" min="0" step="0.5" placeholder="Planned hours (e.g. 40)" />
            <input id="engScopeNote" type="text" placeholder="Scope note (optional)" />
          </div>
          <div class="row" style="margin-top:9px;justify-content:flex-end;gap:8px;">
            <button id="btnSeedDemo" class="sm ghost" type="button" title="Loads 3 engagements and 4 labelled demo findings — available once">🧪 Load demo dataset</button>
            <button id="btnCreateEngagement" class="gold" type="button">➕ Open Engagement</button>
          </div>
          <div id="engStatus" class="status-toast hidden"></div>
          <div id="engArea" class="muted" style="margin-top:10px;">Loading engagements…</div>
        </div>

        <div class="card">
          <div class="card-title">🧾 Finding Register</div>
          <div class="reg-toolbar">
            <select id="fndStatus">
              <option value="">All states</option>
              <option value="draft">Draft</option>
              <option value="submitted">Submitted</option>
              <option value="returned">Returned</option>
              <option value="reviewed">Reviewed</option>
              <option value="approved">Approved</option>
              <option value="locked">Locked</option>
            </select>
            <select id="fndSeverity">
              <option value="">All severities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
            <input id="fndSearch" type="text" placeholder="Search title / condition / ID" />
          </div>
          <div id="findingArea" class="muted">Loading findings…</div>
        </div>

        <div class="card" id="evidenceCard">
          <div class="row" style="justify-content:space-between;margin-bottom:6px;">
            <div class="card-title" style="margin:0;">📎 Evidence &amp; Chain of Custody</div>
            <span id="evidenceTarget" class="chip info">No finding selected</span>
          </div>
          <div class="muted" style="margin-bottom:8px;">
            Evidence objects are encrypted before they leave the server, stored content-addressed by
            SHA-256, verified by a second officer, and sealed forever when the finding is locked.
            Select a finding with 📎 in the register above.
          </div>
          <div class="reg-toolbar">
            <input id="evidenceFile" type="file" style="flex:1 1 200px;" />
            <select id="evidenceRetention">
              <option value="AUDIT_EVIDENCE_7Y">Retention — 7 years (NBE)</option>
              <option value="AUDIT_EVIDENCE_10Y">Retention — 10 years</option>
              <option value="WORKING_PAPER_5Y">Working paper — 5 years</option>
              <option value="TRANSIENT_90D">Transient — 90 days</option>
            </select>
            <button id="btnUploadEvidence" class="gold" type="button">⬆ Upload</button>
          </div>
          <div id="evidenceArea" class="muted">No evidence loaded.</div>
        </div>
      </section>

      <!-- PANE: REVIEW QUEUE (MAKER-CHECKER) -->
      <section id="pane-review" class="hidden">
        <div class="card card-accent">
          <div class="row" style="justify-content:space-between;margin-bottom:8px;">
            <div class="card-title" style="margin:0;">🗂️ Review, Approval &amp; Lock Queue</div>
            <button id="btnRefreshQueue" class="sm ghost" type="button">Refresh</button>
          </div>
          <div class="muted" style="margin-bottom:8px;">
            Segregation of duties is enforced by the server: you can never approve or lock work you authored,
            and the approver must differ from the reviewer. Every decision is written to an append-only,
            hash-chained audit trail.
          </div>
          <div id="queueKpis" class="kpi-grid"></div>
          <div id="queueArea" class="muted">Loading your queue…</div>
        </div>
      </section>

      <!-- PANE: FOLLOW-UP / MANAGEMENT ACTION PLAN -->
      <section id="pane-followup" class="hidden">
        <div class="card card-accent">
          <div class="row" style="justify-content:space-between;margin-bottom:8px;">
            <div class="card-title" style="margin:0;">⏰ Follow-Up &amp; Management Action Plan</div>
            <button id="btnRefreshTickets" class="sm ghost" type="button">Refresh</button>
          </div>
          <div class="muted" style="margin-bottom:8px;">
            IIA Standard 2500 — monitoring progress. Action owners post progress and evidence; an auditor who
            did not raise the finding verifies and closes it. Ageing is computed against each target date.
          </div>
          <div class="reg-toolbar">
            <select id="tktFilter">
              <option value="">All tickets in my scope</option>
              <option value="overdue">Overdue only</option>
              <option value="Open">Open</option>
              <option value="In-Progress">In progress</option>
              <option value="Ready for Verification">Ready for verification</option>
              <option value="Closed">Closed</option>
            </select>
          </div>
          <div id="ticketKpis" class="kpi-grid"></div>
          <div id="ticketArea" class="muted">Loading follow-up register…</div>
        </div>
      </section>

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
                <option value="audit_manager">Operation Audit Manager (Report Lock)</option>
                <option value="district_manager">Operation Audit District Manager</option>
                <option value="division_manager">Division Manager</option>
                <option value="qa_reviewer">Quality Assurance Reviewer (QAIP)</option>
              </optgroup>
              <optgroup label="Business Owners &amp; Executive">
                <option value="branch_manager">Branch Manager (Action Plan Owner)</option>
                <option value="district_business_director">District Business Director</option>
                <option value="executive_top_mgmt">Chief Executive / Top Management</option>
                <option value="audit_committee_member">Board Audit Committee Member</option>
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
          <div class="grid-2" style="margin-top:8px;">
            <input id="newUserDistricts" type="text" placeholder="District codes (e.g. ADE, ADW)" />
            <input id="newUserBranches" type="text" placeholder="Branch codes (e.g. ADE-002, ADE-005)" />
          </div>
          <div class="muted" style="margin-top:6px;font-size:11.5px;">
            Row-level scope: district codes grant every branch in that district; branch codes grant only
            those branches. Directors, the CIAO, QA, executives and the Board see all 30 pilot branches
            regardless. A user with no assignment sees nothing (fail-closed).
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
          <div class="row" style="justify-content:space-between;margin-bottom:6px;">
            <div class="card-title" style="margin:0;">🔑 Web Identities (Email + Password + TOTP 2FA)</div>
            <div class="row" style="gap:6px;">
              <button id="btnWebUsers" class="sm ghost" type="button">Refresh</button>
              <button id="btnAddWebUser" class="sm gold" type="button">➕ New web user</button>
            </div>
          </div>
          <div class="muted" style="margin-bottom:8px;">
            For Directors, executive management and the Board Audit Committee who do not work in Telegram. Passwords
            are stored only as scrypt digests; a 6-digit authenticator code is required once enrolled; eight single-use
            recovery codes are issued at enrolment.
          </div>
          <div id="webUserForm" class="grid-2 hidden" style="margin-bottom:10px;">
            <input id="webUserEmail" type="email" placeholder="name@bank.example" />
            <input id="webUserFullName" type="text" placeholder="Full name" />
            <select id="webUserRole"></select>
            <input id="webUserUnit" type="text" placeholder="Unit (optional, e.g. Head Office)" />
            <input id="webUserDistricts" type="text" placeholder="Districts (ADE, ADW — comma separated)" />
            <input id="webUserBranches" type="text" placeholder="Branches (ADE-002, ADE-005)" />
            <div class="row" style="gap:8px;grid-column:1 / -1;">
              <button id="btnCreateWebUser" class="gold" type="button">Create identity</button>
              <button id="btnCancelWebUser" class="ghost" type="button">Cancel</button>
            </div>
          </div>
          <div id="credentialPanel" class="hidden" style="margin:10px 0;padding:12px;border:1px solid var(--gold);border-radius:12px;background:var(--gold-soft);">
            <div class="row" style="justify-content:space-between;align-items:flex-start;gap:10px;">
              <div>
                <div style="font-weight:700;color:var(--sec-title);font-size:13px;" id="credTitle">Temporary password</div>
                <div class="reg-note" id="credEmail" style="margin-top:2px;"></div>
              </div>
              <button id="btnDismissCred" class="sm ghost" type="button">Close</button>
            </div>
            <div class="row" style="gap:8px;align-items:center;margin-top:8px;">
              <code id="credPassword" style="flex:1;font-size:14px;letter-spacing:.06em;background:var(--surface);padding:8px 10px;border-radius:8px;border:1px solid var(--border);word-break:break-all;"></code>
              <button id="btnCopyCred" class="sm gold" type="button">Copy</button>
            </div>
            <div class="reg-note" style="margin-top:8px;">
              Hand this over privately. It is stored only as a scrypt digest, so it can never be shown again —
              if it is lost, use <b>🔑 Reset</b> on the row to issue a new one. The officer must choose their own
              password at first sign-in.
            </div>
          </div>
          <div id="webUserArea" class="muted">Loading web identities…</div>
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
    branches: "🏦 Branch Register & Engagements",
    review: "🗂️ Review, Approval & Lock Queue",
    boardpack: "📊 Board Audit Committee & NBE Pack",
    reports: "📑 Consolidated Reports, QAIP & IIA Conformance",
    followup: "⏰ Follow-Up & Management Action Plan",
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
    ["analyzer", "annex", "batch", "branches", "review", "followup", "reports", "boardpack", "logs", "library", "users"].forEach(p => {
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
    if (name === "branches") loadRegister();
    if (name === "review") loadReviewQueue();
    if (name === "followup") loadTickets();
    if (name === "boardpack") loadBoardPack();
    if (name === "reports") loadReports();
    if (name === "users" && typeof loadWebUsers === "function") loadWebUsers();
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

  // ======================================================================
  // DELIVERY — every export reaches the officer on every platform.
  //   * browser / web identity ......... saves the file to the device
  //   * Telegram ....................... sends the file into the chat AND
  //                                     saves it where the client allows
  // ======================================================================
  function tgApp() {
    return (typeof tg !== "undefined" && tg) ? tg : null;
  }
  function inTelegramApp() {
    const t = tgApp();
    return !!tgInitData || !!(t && t.initData);
  }
  function notice(msg) {
    const t = tgApp();
    if (t && typeof t.showAlert === "function") { try { t.showAlert(msg); return; } catch { /* fall through */ } }
    alert(msg);
  }
  function saveBytesResponse(resp, fallbackName) {
    const disp = resp.headers.get("Content-Disposition") || "";
    const m = disp.match(/filename="([^"]+)"/);
    const fname = m ? m[1] : fallbackName;
    return resp.blob().then(blob => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      a.rel = "noopener";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 8000);
      return fname;
    });
  }
  async function tgNativeSave(spec, filename) {
    const t = tgApp();
    if (!t || typeof t.downloadFile !== "function") return false;
    try {
      const resp = await fetch("/api/download-link", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ spec, filename }),
      });
      if (!resp.ok) return false;
      const data = await resp.json();
      const abs = new URL(data.url, window.location.origin).toString();
      t.downloadFile({ url: abs, file_name: data.filename || filename }, accepted => {
        if (accepted === false) notice("Telegram could not start the download — the file is already in this chat.");
      });
      return true;
    } catch {
      return false;
    }
  }
  // GET artifact: chat copy (Telegram) + device copy, always at least one of them.
  async function deliverArtifact(url, opts = {}) {
    const chatWanted = inTelegramApp();
    const sep = url.includes("?") ? "&" : "?";
    const resp = await fetch(chatWanted ? `${url}${sep}deliver=both` : url, { headers: authHeaders() });
    if (!resp.ok) {
      let msg = `Generation failed (${resp.status})`;
      try { const d = await resp.json(); msg = d.error || msg; } catch { /* binary error */ }
      throw new Error(msg);
    }
    const sentToChat = resp.headers.get("X-Sent-To-Chat") === "1";
    const chatError = resp.headers.get("X-Chat-Error") || "";
    let fname = opts.fallbackName || "download.bin";
    try { fname = await saveBytesResponse(resp, fname); } catch { /* WebView blocked the save */ }
    if (chatWanted) await tgNativeSave(url, fname);
    return { filename: fname, sentToChat, chatError, chatWanted };
  }
  function deliveryMessage(result) {
    if (result.chatWanted && result.sentToChat) {
      return `✅ ${result.filename}\n\nSent to this chat and saved on your device.`;
    }
    if (result.chatWanted) {
      return `✅ ${result.filename}\n\nSaved on your device.` +
        (result.chatError ? ` Chat copy not sent: ${result.chatError}` : "");
    }
    return "";
  }
  // POST export (analyzer / batch / xlsx→report): one request, both destinations.
  async function deliverExport(reports, format, chatOnly = false) {
    if (!reports.length) throw new Error("No findings to export.");
    const inTg = inTelegramApp();
    const mode = chatOnly ? "chat" : (inTg ? "both" : false);
    const resp = await fetch("/api/export", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ format, reports, send_to_chat: mode, metadata: getExportMetadata() }),
    });
    if (chatOnly) {
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || data.ok === false) throw new Error(data.error || "Failed to send to chat");
      return { filename: data.filename, sentToChat: true, chatWanted: true, chatOnly: true };
    }
    if (!resp.ok) {
      const data = await resp.json().catch(() => ({}));
      throw new Error(data.error || "Export failed");
    }
    const sentToChat = resp.headers.get("X-Sent-To-Chat") === "1";
    const chatError = resp.headers.get("X-Chat-Error") || "";
    const fallback = `Audit_Export.${format.includes("xlsx") ? "xlsx" : "docx"}`;
    const fname = await saveBytesResponse(resp, fallback);
    return { filename: fname, sentToChat, chatError, chatWanted: inTg };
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
    if (typeof refreshRegisterBadges === "function") refreshRegisterBadges();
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
      // Browser: a web identity session cookie is the preferred channel.
      try {
        const resp = await fetch("/api/me", { headers: authHeaders() });
        if (resp.ok) {
          applySessionUI(await resp.json());
          closeLogin();
          if (typeof loadWebUsers === "function") loadWebUsers();
          return;
        }
        if (passEl.value.trim()) {
          authBadge.textContent = "Locked";
          passcodeCard.classList.remove("hidden");
          return;
        }
      } catch {}
      authBadge.textContent = "Sign in required";
      openLogin();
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
    if (data.is_admin) { loadDocs(); if (typeof loadWebUsers === "function") loadWebUsers(); }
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
    if (!reports || !reports.length) { notice("No findings to export yet — analyse an observation first."); return; }
    const toast = $("batchExportStatus");
    if (toast) {
      toast.textContent = sendToChat ? "⏳ Sending to your chat…" : "⏳ Building the file…";
      toast.classList.remove("hidden");
    }
    try {
      const result = await deliverExport(reports, format, !!sendToChat);
      const message = result.chatOnly
        ? `✅ ${result.filename} sent to this chat.`
        : deliveryMessage(result);
      if (message) notice(message);
      if (toast) toast.textContent = `✅ ${result.filename}`;
    } catch (e) {
      if (toast) toast.textContent = `❌ ${e.message}`;
      notice(`❌ ${e.message}`);
    } finally {
      setTimeout(() => { if (toast) toast.classList.add("hidden"); }, 6000);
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
          send_to_chat: pendingXlsxSendToChat ? "chat" : (inTelegramApp() ? "both" : false),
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
      const sentToChat = resp.headers.get("X-Sent-To-Chat") === "1";
      const chatError = resp.headers.get("X-Chat-Error") || "";
      const fname = await saveBytesResponse(resp, "Formal_Management_Audit_Report.docx");
      status.textContent = sentToChat
        ? `✅ ${fname} sent to your chat and saved.`
        : `✅ Generated & downloaded ${fname}${chatError ? ` (chat copy not sent: ${chatError})` : ""}`;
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
          ${(u.districts || []).length ? `<span class="chip gold">📍 ${escapeHtml((u.districts || []).join(", "))}</span>` : ""}
          ${(u.branches || []).length ? `<span class="chip info">🏦 ${escapeHtml((u.branches || []).join(", "))}</span>` : ""}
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

  async function upsertUser(uid, role, label, unit = "", isAdmin = null, districts = null, branches = null) {
    const st = $("userStatus");
    st.classList.remove("hidden");
    st.textContent = "Saving access permissions...";
    const body = { user_id: uid, role, label, unit };
    if (isAdmin !== null) body.is_admin = isAdmin;
    if (districts !== null) body.districts = districts;
    if (branches !== null) body.branches = branches;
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
      $("newUserAdmin").checked,
      $("newUserDistricts").value.trim(),
      $("newUserBranches").value.trim()
    );
    $("newUserId").value = "";
    $("newUserLabel").value = "";
    $("newUserUnit").value = "";
    $("newUserDistricts").value = "";
    $("newUserBranches").value = "";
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

  // ======================================================================
  // ENTERPRISE REGISTER: branch directory, engagements, maker-checker, MAP
  // ======================================================================
  const REG = { branches: [], districts: [], engagements: [], findings: [], scope: null };

  function regStatus(id, msg, ok = true) {
    const el = $(id);
    if (!el) return;
    el.classList.remove("hidden");
    el.textContent = msg;
    el.style.color = ok ? "var(--emerald-text)" : "var(--crimson-text)";
    if (ok) setTimeout(() => { try { el.classList.add("hidden"); } catch {} }, 4500);
  }

  async function regApi(path, method = "GET", body = null) {
    const opts = { method, headers: authHeaders() };
    if (body !== null) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const resp = await fetch(path, opts);
    let data = {};
    try { data = await resp.json(); } catch {}
    if (!resp.ok || data.ok === false) throw new Error(data.error || `Request failed (${resp.status})`);
    return data;
  }

  function can(perm) {
    return Boolean(session?.permissions?.[perm]) || Boolean(session?.is_admin);
  }

  function statePill(status) {
    const s = String(status || "").toLowerCase();
    const cls = s === "in-progress" ? "st-in-progress"
      : s === "ready for verification" ? "st-ready"
      : s === "closed" ? "st-closed"
      : s === "open" ? "st-open"
      : `st-${s.replace(/\s+/g, "-")}`;
    return `<span class="state-pill ${cls}">${escapeHtml(status)}</span>`;
  }

  function sevChip(sev) {
    const s = String(sev || "").toLowerCase();
    const cls = s === "critical" || s === "high" ? "chip high" : (s === "medium" ? "chip medium" : "chip low");
    return `<span class="${cls}">${escapeHtml(String(sev || "—").toUpperCase())}</span>`;
  }

  function money(n) {
    const v = Number(n || 0);
    return v ? `ETB ${v.toLocaleString()}` : "—";
  }

  // -------- portfolio dashboard + register ------------------------------
  async function loadRegister() {
    if (!session.authenticated) return;
    try {
      const [dir, dash, eng, fnd] = await Promise.all([
        regApi("/api/directory"),
        regApi("/api/dashboard"),
        regApi("/api/engagements"),
        regApi("/api/findings?limit=200"),
      ]);
      REG.branches = dir.branches || [];
      REG.districts = dir.districts || [];
      REG.scope = dir.scope || null;
      REG.engagements = eng.engagements || [];
      REG.findings = fnd.findings || [];
      $("scopeBanner").textContent = `🔐 ${dir.scope_label || "Scope resolved"} · Role: ${dir.role_label || dir.role}`;
      renderDashboard(dash.dashboard);
      renderDistrictFilter();
      renderBranches();
      renderEngagementPicker();
      renderEngagements();
      renderFindingRegister();
      $("branchBadge").textContent = String(REG.branches.length);
    } catch (e) {
      $("branchArea").textContent = `⚠️ ${e.message}`;
      $("scopeBanner").textContent = `⚠️ ${e.message}`;
    }
  }

  function renderDashboard(d) {
    if (!d) return;
    const kpi = (v, l) => `<div class="kpi"><div class="kpi-v">${escapeHtml(String(v))}</div><div class="kpi-l">${escapeHtml(l)}</div></div>`;
    $("dashKpis").innerHTML = [
      kpi(d.branch_count, "Branches in scope"),
      kpi(`${d.coverage?.coverage_percent ?? 0}%`, "Audit coverage"),
      kpi(d.coverage?.overdue_branches ?? 0, "Overdue audits"),
      kpi(d.findings?.total ?? 0, "Findings"),
      kpi(d.findings?.open ?? 0, "Open findings"),
      kpi(money(d.findings?.exposure_etb), "Exposure"),
      kpi(d.tickets?.overdue ?? 0, "Overdue MAPs"),
      kpi(d.review_queue?.to_review ?? 0, "Awaiting review"),
    ].join("");
    const ratings = Object.entries(d.ratings || {}).map(([k, v]) => `${escapeHtml(k)}: <b>${v}</b>`).join(" · ");
    const areas = Object.entries(d.findings?.by_area || {}).slice(0, 3).map(([k, v]) => `${escapeHtml(k)} (${v})`).join(" · ");
    const clusters = (d.recurrence_clusters || []).map(c => `“${escapeHtml(c.title || "")}” across ${c.branch_count} branches`).join(" · ");
    $("dashExtra").innerHTML = [
      ratings ? `Branch ratings — ${ratings}` : "",
      areas ? `Top areas — ${areas}` : "",
      clusters ? `⚠️ Systemic recurrence (k≥3) — ${clusters}` : "",
      d.findings?.mean_days_to_lock ? `Mean days submit→lock: ${d.findings.mean_days_to_lock}` : "",
    ].filter(Boolean).join("<br/>") || "No findings recorded yet in your scope.";
    $("queueBadge").textContent = String(d.review_queue?.to_review ?? 0);
    $("ticketBadge").textContent = String(d.tickets?.overdue ?? 0);
  }

  function renderDistrictFilter() {
    const sel = $("brDistrict");
    const current = sel.value;
    sel.innerHTML = `<option value="">All districts in my scope</option>` +
      REG.districts.map(d => `<option value="${escapeHtml(d.code)}">${escapeHtml(d.code)} · ${escapeHtml(d.name)} (${d.branch_count})</option>`).join("");
    sel.value = current;
  }

  function renderBranches() {
    const dist = $("brDistrict").value;
    const needle = ($("brSearch").value || "").trim().toLowerCase();
    let rows = REG.branches;
    if (dist) rows = rows.filter(b => b.district_code === dist);
    if (needle) rows = rows.filter(b => `${b.code} ${b.name} ${b.city}`.toLowerCase().includes(needle));
    if (!rows.length) {
      $("branchArea").textContent = REG.branches.length
        ? "No branch matches this filter."
        : "No branch assigned to your role yet — ask the administrator to set your district or branch codes in Users & Access.";
      return;
    }
    let html = `<div class="table-scroll"><table class="reg-tbl"><thead><tr>
      <th>Code</th><th>Branch</th><th>District</th><th>Rating</th><th>Findings</th><th>Cycle status</th><th></th>
      </tr></thead><tbody>`;
    for (const b of rows) {
      const st = b.stats || {};
      const cycle = b.cycle || {};
      const overdue = cycle.state === "Overdue";
      html += `<tr>
        <td><code>${escapeHtml(b.code)}</code></td>
        <td>${escapeHtml(b.name)}<div class="reg-note">${escapeHtml(b.city || "")} · risk tier ${b.risk_tier}</div></td>
        <td>${escapeHtml(b.district_code)}</td>
        <td>${escapeHtml(st.rating || "Not rated")}</td>
        <td>${st.findings || 0} <span class="reg-note">(${st.open_findings || 0} open)</span></td>
        <td>${overdue ? `<span class="chip high">${escapeHtml(cycle.state)}</span>` : escapeHtml(cycle.state || "—")}</td>
        <td><button class="sm ghost br-open" data-code="${escapeHtml(b.code)}" type="button">Audit</button></td>
      </tr>`;
    }
    html += `</tbody></table></div>`;
    $("branchArea").innerHTML = html;
    $("branchArea").querySelectorAll(".br-open").forEach(btn => {
      btn.addEventListener("click", () => {
        $("engBranch").value = btn.dataset.code;
        $("engPeriod").value = new Date().toISOString().slice(0, 7);
        $("engBranch").scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });
  }

  function renderEngagementPicker() {
    const sel = $("engBranch");
    const current = sel.value;
    sel.innerHTML = REG.branches.map(b => `<option value="${escapeHtml(b.code)}">${escapeHtml(b.code)} · ${escapeHtml(b.name)}</option>`).join("")
      || `<option value="">No branch in scope</option>`;
    if (current) sel.value = current;
  }

  function engActions(e) {
    const out = [];
    if (e.status === "planned") out.push(["start", "▶ Start fieldwork", "manage_engagements"]);
    if (e.status === "fieldwork") out.push(["submit", "📥 Submit", "submit_findings"]);
    if (e.status === "submitted") out.push(["review", "🔎 Review", "review_findings"]);
    if (e.status === "reviewed") out.push(["approve", "✅ Approve", "approve_reports"]);
    if (e.status === "approved") out.push(["lock", "🔒 Lock report", "lock_reports"]);
    return out;
  }

  function renderEngagements() {
    if (!REG.engagements.length) {
      $("engArea").textContent = can("manage_engagements")
        ? "No engagements yet — open one above to start a branch audit."
        : "No engagements in your scope yet.";
      return;
    }
    let html = `<div class="table-scroll"><table class="reg-tbl"><thead><tr>
      <th>Engagement</th><th>Branch</th><th>Period</th><th>Status</th><th>Findings</th><th>Actions</th>
      </tr></thead><tbody>`;
    for (const e of REG.engagements) {
      const actions = engActions(e).filter(([, , perm]) => can(perm));
      const canFile = can("create_findings") && ["planned", "fieldwork"].includes(e.status);
      html += `<tr>
        <td><code>${escapeHtml(e.engagement_id)}</code><div class="reg-note">${escapeHtml(e.engagement_type || "")}</div></td>
        <td>${escapeHtml(e.branch_code)}<div class="reg-note">${escapeHtml(e.branch_name || "")}</div></td>
        <td>${escapeHtml(e.period || "")}</td>
        <td>${statePill(e.status)}</td>
        <td>${e.finding_count || 0} <span class="reg-note">(${e.open_findings || 0} open)</span></td>
        <td><div class="reg-actions">
          ${actions.map(([a, lbl]) => `<button class="sm ghost eng-act" data-id="${escapeHtml(e.engagement_id)}" data-act="${a}" type="button">${lbl}</button>`).join("")}
          ${canFile ? `<button class="sm gold eng-file" data-id="${escapeHtml(e.engagement_id)}" type="button">➕ File current finding</button>` : ""}
        </div></td>
      </tr>`;
    }
    html += `</tbody></table></div>`;
    $("engArea").innerHTML = html;
    $("engArea").querySelectorAll(".eng-act").forEach(btn => {
      btn.addEventListener("click", () => actEngagement(btn.dataset.id, btn.dataset.act));
    });
    $("engArea").querySelectorAll(".eng-file").forEach(btn => {
      btn.addEventListener("click", () => fileCurrentFinding(btn.dataset.id));
    });
  }

  async function createEngagement() {
    const body = {
      action: "create",
      branch_code: $("engBranch").value.trim(),
      period: $("engPeriod").value.trim(),
      planned_hours: Number($("engHours").value || 0),
      scope_note: $("engScopeNote").value.trim(),
    };
    if (!body.branch_code) { regStatus("engStatus", "Select a branch first.", false); return; }
    try {
      const data = await regApi("/api/engagements", "POST", body);
      regStatus("engStatus", `✅ Engagement ${data.engagement.engagement_id} opened for ${data.engagement.branch_name}.`);
      await loadRegister();
    } catch (e) { regStatus("engStatus", `❌ ${e.message}`, false); }
  }

  async function actEngagement(id, action) {
    let note = "", reason = "";
    if (["review", "approve", "lock", "close"].includes(action)) {
      note = prompt("Decision note (required, recorded in the hash-chained trail):") || "";
      if (!note.trim()) return;
    }
    if (action === "reopen") {
      reason = prompt("Reason for re-opening (required):") || "";
      if (!reason.trim()) return;
    }
    try {
      await regApi("/api/engagements", "POST", { action: "transition", engagement_id: id, transition: action, note, reason });
      await loadRegister();
    } catch (e) { alert(e.message); }
  }

  async function fileCurrentFinding(engagementId) {
    const rep = currentReport;
    if (!rep) {
      alert("Analyse an observation in the Audit Analyzer first, then file it into the register.");
      return;
    }
    const sevRaw = String(rep.risk_severity || "Medium");
    const severity = ["critical", "high", "medium", "low"].find(s => sevRaw.toLowerCase().includes(s)) || "medium";
    const finding = {
      finding_title: rep.finding_title || (rep.condition || "").slice(0, 90),
      audit_area: rep.audit_area || "",
      severity,
      risk_severity: sevRaw,
      criteria: rep.criteria,
      condition: rep.condition,
      root_cause: rep.root_cause,
      consequence: rep.potential_impact,
      recommendation: rep.recommendation,
      verification_evidence: rep.verification_evidence,
      exposure_etb: rep.exposure_etb || 0,
      target_due_date: rep.target_due_date || "",
      action_owner: rep.action_owner || "",
      mgmt_response: rep.mgmt_response || "",
      annex_title: rep.annex_title || "",
      annex_columns: rep.annex_columns || [],
      annex_rows: rep.annex_rows || [],
      ai_model: session.llm_provider || "",
    };
    try {
      const data = await regApi("/api/findings", "POST", { action: "create", engagement_id: engagementId, finding });
      alert(`Filed as ${data.finding.finding_id} (${data.finding.status}). Submit it for review when ready.`);
      await loadRegister();
    } catch (e) { alert(e.message); }
  }

  function findingActions(f) {
    const mine = Number(f.created_by || 0) === Number(session.user_id || 0);
    const out = [];
    if (["draft", "returned"].includes(f.status) && (mine || can("review_findings"))) out.push(["submit", "📤 Submit", "submit_findings"]);
    if (f.status === "submitted" && can("review_findings") && !mine) {
      out.push(["review", "🔎 Accept", "review_findings"]);
      out.push(["return", "↩ Return", "review_findings"]);
    }
    if (f.status === "reviewed" && can("approve_reports") && !mine) out.push(["approve", "✅ Approve", "approve_reports"]);
    if (f.status === "approved" && can("lock_reports")) {
      out.push(["lock", "🔒 Lock", "lock_reports"]);
      if (can("manage_maps")) out.push(["map", "⏰ Raise MAP", "manage_maps"]);
    }
    if (f.status === "locked" && can("reopen_reports")) out.push(["reopen", "🔓 Re-open", "reopen_reports"]);
    return out.filter(([, , perm]) => can(perm));
  }

  function renderFindingRegister() {
    const status = $("fndStatus").value;
    const sev = $("fndSeverity").value;
    const needle = ($("fndSearch").value || "").trim().toLowerCase();
    let rows = REG.findings;
    if (status) rows = rows.filter(f => f.status === status);
    if (sev) rows = rows.filter(f => f.severity === sev);
    if (needle) rows = rows.filter(f => `${f.finding_id} ${f.finding_title} ${f.condition} ${f.branch_name}`.toLowerCase().includes(needle));
    if (!rows.length) {
      $("findingArea").textContent = "No finding matches this filter in your scope.";
      return;
    }
    let html = `<div class="table-scroll"><table class="reg-tbl"><thead><tr>
      <th>ID</th><th>Branch</th><th>Finding</th><th>Severity</th><th>State</th><th>Exposure</th><th>Actions</th>
      </tr></thead><tbody>`;
    for (const f of rows.slice(0, 120)) {
      const acts = findingActions(f);
      html += `<tr>
        <td><code>${escapeHtml(f.finding_id)}</code><div class="reg-note">${escapeHtml(f.engagement_id || "")}</div></td>
        <td>${escapeHtml(f.branch_code)}</td>
        <td>${escapeHtml(f.finding_title || "")}
          <div class="reg-note">${escapeHtml(String(f.audit_area || "").slice(0, 48))}${f.recurrence_count > 1 ? ` · 🔁 repeat ×${f.recurrence_count}` : ""}${f.is_demo ? " · 🧪 DEMO" : ""}</div></td>
        <td>${sevChip(f.severity)}</td>
        <td>${statePill(f.status)}</td>
        <td>${money(f.exposure_etb)}</td>
        <td><div class="reg-actions">
          <button class="sm ghost fnd-view" data-id="${escapeHtml(f.finding_id)}" type="button">👁 Trail</button>
          <button class="sm ghost fnd-ev" data-id="${escapeHtml(f.finding_id)}" data-branch="${escapeHtml(f.branch_code)}" type="button">📎</button>
          ${acts.map(([a, lbl]) => `<button class="sm ghost fnd-act" data-id="${escapeHtml(f.finding_id)}" data-act="${a}" type="button">${lbl}</button>`).join("")}
        </div></td>
      </tr>`;
    }
    html += `</tbody></table></div>`;
    $("findingArea").innerHTML = html;
    $("findingArea").querySelectorAll(".fnd-act").forEach(btn => {
      btn.addEventListener("click", () => actFinding(btn.dataset.id, btn.dataset.act));
    });
    $("findingArea").querySelectorAll(".fnd-view").forEach(btn => {
      btn.addEventListener("click", () => showLineage(btn.dataset.id));
    });
    $("findingArea").querySelectorAll(".fnd-ev").forEach(btn => {
      btn.addEventListener("click", () => openEvidence(btn.dataset.id, btn.dataset.branch));
    });
  }

  async function actFinding(id, action) {
    if (action === "map") return raiseMap(id);
    let note = "", reason = "";
    if (["review", "approve", "lock"].includes(action)) {
      note = prompt("Decision note (required):") || "";
      if (!note.trim()) return;
    }
    if (action === "return") {
      reason = prompt("Reason for returning to the auditor (required):") || "";
      if (!reason.trim()) return;
    }
    if (action === "reopen") {
      reason = prompt("Reason for re-opening this locked finding (required):") || "";
      if (!reason.trim()) return;
    }
    try {
      await regApi("/api/findings", "POST", { action, finding_id: id, note, reason });
      await loadRegister();
    } catch (e) { alert(e.message); }
  }

  async function raiseMap(findingId) {
    const actionPlan = prompt("Agreed management action (leave blank to use the audit recommendation):") ?? "";
    if (actionPlan === null) return;
    const owner = prompt("Action owner name (e.g. Branch Manager) and linked user id, comma separated:", "Branch Manager") || "";
    const target = prompt("Target completion date (YYYY-MM-DD):", new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10)) || "";
    const [ownerName, ownerId] = owner.split(",").map(x => (x || "").trim());
    try {
      const data = await regApi("/api/tickets", "POST", {
        action: "create",
        finding_id: findingId,
        action_plan: actionPlan,
        owner_name: ownerName,
        owner_user_id: Number(ownerId || 0),
        target_date: target,
      });
      alert(`Follow-up ticket ${data.ticket.ticket_id} raised (target ${data.ticket.target_date || "n/a"}).`);
      await loadRegister();
    } catch (e) { alert(e.message); }
  }

  async function showLineage(findingId) {
    try {
      const data = await regApi(`/api/lineage?entity_type=finding&entity_id=${encodeURIComponent(findingId)}&verify=1`);
      const lines = (data.versions || []).map(v =>
        `#${v.seq} ${v.action} → ${v.state} · ${v.actor_username} (${v.actor_role}) · ${v.recorded_at}` +
        (v.note ? `\n    note: ${v.note}` : "") + (v.reason ? `\n    reason: ${v.reason}` : "")
      );
      const verdict = data.integrity?.intact ? "✅ Hash chain intact" : `❌ TAMPER DETECTED at version ${data.integrity?.broken_at_seq}`;
      alert(`${verdict}\n\n${lines.join("\n")}\n\nhead: ${data.integrity?.head_hash || "—"}`);
    } catch (e) { alert(e.message); }
  }

  // -------- review queue -----------------------------------------------
  async function loadReviewQueue() {
    if (!session.authenticated) return;
    try {
      const data = await regApi("/api/review-queue");
      const q = data.queue || {};
      const kpi = (v, l) => `<div class="kpi"><div class="kpi-v">${v}</div><div class="kpi-l">${escapeHtml(l)}</div></div>`;
      $("queueKpis").innerHTML = [
        kpi(q.to_review_count || 0, "To review"),
        kpi(q.to_approve_count || 0, "To approve"),
        kpi(q.to_lock_count || 0, "To lock"),
        kpi(q.returned_to_me_count || 0, "Returned to me"),
      ].join("");
      const groups = [
        ["to_review", "🔎 Awaiting my review", "review"],
        ["to_approve", "✅ Awaiting my approval", "approve"],
        ["to_lock", "🔒 Awaiting lock", "lock"],
        ["returned_to_me", "↩ Returned to me", "submit"],
      ];
      let html = `<div class="reg-note" style="margin-bottom:8px;">Scope: ${escapeHtml(q.scope || "")}</div>`;
      if (q.self_authored_note) {
        html += `<div class="scope-banner" style="background:var(--crimson-bg);border-color:rgba(185,28,28,.3);color:var(--crimson-text);">⚖️ ${escapeHtml(q.self_authored_note)}</div>`;
      }
      for (const [key, label] of groups) {
        const items = q[key] || [];
        html += `<div class="sec-block"><div class="sec-title">${label} (${items.length})</div>`;
        if (!items.length) {
          html += `<div class="muted">Nothing pending.</div>`;
        } else {
          html += `<div class="table-scroll"><table class="reg-tbl"><thead><tr><th>ID</th><th>Branch</th><th>Finding</th><th>Severity</th><th>State</th><th></th></tr></thead><tbody>`;
          for (const f of items.slice(0, 40)) {
            html += `<tr>
              <td><code>${escapeHtml(f.finding_id)}</code></td>
              <td>${escapeHtml(f.branch_code)}</td>
              <td>${escapeHtml(f.finding_title || "")}</td>
              <td>${sevChip(f.severity)}</td>
              <td>${statePill(f.status)}</td>
              <td><div class="reg-actions">
                ${key === "to_review" ? `<button class="sm ghost q-act" data-id="${escapeHtml(f.finding_id)}" data-act="review">🔎 Accept</button>
                  <button class="sm del q-act" data-id="${escapeHtml(f.finding_id)}" data-act="return">↩ Return</button>` : ""}
                ${key === "to_approve" ? `<button class="sm emerald q-act" data-id="${escapeHtml(f.finding_id)}" data-act="approve">✅ Approve</button>` : ""}
                ${key === "to_lock" ? `<button class="sm gold q-act" data-id="${escapeHtml(f.finding_id)}" data-act="lock">🔒 Lock</button>` : ""}
                ${key === "returned_to_me" ? `<button class="sm q-act" data-id="${escapeHtml(f.finding_id)}" data-act="submit">📤 Resubmit</button>` : ""}
              </div></td>
            </tr>`;
          }
          html += `</tbody></table></div>`;
        }
        html += `</div>`;
      }
      $("queueArea").innerHTML = html;
      $("queueArea").querySelectorAll(".q-act").forEach(btn => {
        btn.addEventListener("click", async () => {
          await actFinding(btn.dataset.id, btn.dataset.act);
          await loadReviewQueue();
        });
      });
    } catch (e) {
      $("queueArea").textContent = `⚠️ ${e.message}`;
    }
  }

  // -------- follow-up / MAP --------------------------------------------
  async function loadTickets() {
    if (!session.authenticated) return;
    try {
      const filter = $("tktFilter").value;
      const qs = filter === "overdue" ? "?overdue=1" : (filter ? `?state=${encodeURIComponent(filter)}` : "");
      const data = await regApi(`/api/tickets${qs}`);
      const tickets = data.tickets || [];
      const open = tickets.filter(t => t.state !== "Closed");
      const overdue = tickets.filter(t => (t.ageing?.days || 0) > 0 && t.state !== "Closed");
      const kpi = (v, l) => `<div class="kpi"><div class="kpi-v">${v}</div><div class="kpi-l">${escapeHtml(l)}</div></div>`;
      $("ticketKpis").innerHTML = [
        kpi(tickets.length, "Tickets"),
        kpi(open.length, "Open"),
        kpi(overdue.length, "Overdue"),
        kpi(tickets.length - open.length, "Closed"),
      ].join("");
      if (!tickets.length) {
        $("ticketArea").textContent = "No follow-up tickets in your scope yet. Approved findings can be converted into a MAP item from the Finding Register.";
        return;
      }
      let html = `<div class="table-scroll"><table class="reg-tbl"><thead><tr>
        <th>Ticket</th><th>Branch</th><th>Finding</th><th>Owner</th><th>Target</th><th>Ageing</th><th>State</th><th>Actions</th>
        </tr></thead><tbody>`;
      for (const t of tickets.slice(0, 120)) {
        const days = t.ageing?.days || 0;
        const ageTxt = t.state === "Closed" ? "closed" : (days > 0 ? `<span class="chip high">${days}d overdue</span>` : `due in ${Math.abs(days)}d`);
        html += `<tr>
          <td><code>${escapeHtml(t.ticket_id)}</code></td>
          <td>${escapeHtml(t.branch_code)}</td>
          <td>${escapeHtml(String(t.finding_title || "").slice(0, 60))}</td>
          <td>${escapeHtml(t.owner_name || "—")}</td>
          <td>${escapeHtml(t.target_date || "—")}</td>
          <td>${ageTxt}</td>
          <td>${statePill(t.state)}</td>
          <td><div class="reg-actions">
            ${t.state !== "Closed" ? `<button class="sm ghost tkt-up" data-id="${escapeHtml(t.ticket_id)}" type="button">📝 Progress</button>` : ""}
            ${t.state === "Ready for Verification" && can("verify_remediation") ? `<button class="sm emerald tkt-verify" data-id="${escapeHtml(t.ticket_id)}" type="button">✅ Verify &amp; close</button>` : ""}
          </div></td>
        </tr>`;
      }
      html += `</tbody></table></div>`;
      $("ticketArea").innerHTML = html;
      $("ticketArea").querySelectorAll(".tkt-up").forEach(btn => {
        btn.addEventListener("click", () => updateTicket(btn.dataset.id));
      });
      $("ticketArea").querySelectorAll(".tkt-verify").forEach(btn => {
        btn.addEventListener("click", () => verifyTicket(btn.dataset.id));
      });
    } catch (e) {
      $("ticketArea").textContent = `⚠️ ${e.message}`;
    }
  }

  async function updateTicket(id) {
    const note = prompt("Progress note (recorded with your name & timestamp):") || "";
    if (!note.trim()) return;
    const state = prompt("New state — Open / In-Progress / Overdue / Ready for Verification", "In-Progress") || "";
    const evidence = prompt("Evidence reference (optional):", "") || "";
    try {
      await regApi("/api/tickets", "POST", { action: "update", ticket_id: id, progress_note: note, state, evidence });
      await loadTickets();
    } catch (e) { alert(e.message); }
  }

  async function verifyTicket(id) {
    const evidence = prompt("Reference the remediation evidence you inspected (required):") || "";
    if (!evidence.trim()) return;
    const note = prompt("Verification note (optional):", "") || "";
    try {
      const data = await regApi("/api/tickets", "POST", { action: "verify", ticket_id: id, evidence, note });
      alert(`Ticket ${data.ticket.ticket_id} closed and the finding marked Rectified.`);
      await loadTickets();
    } catch (e) { alert(e.message); }
  }

  async function refreshRegisterBadges() {
    try {
      const data = await regApi("/api/dashboard");
      const d = data.dashboard || {};
      $("queueBadge").textContent = String(d.review_queue?.to_review ?? 0);
      $("ticketBadge").textContent = String(d.tickets?.overdue ?? 0);
      $("branchBadge").textContent = String(d.branch_count ?? 0);
    } catch { /* unauthenticated or offline — badges stay at their defaults */ }
  }

  // -------- wiring ------------------------------------------------------
  $("btnRefreshRegister").addEventListener("click", loadRegister);
  $("btnRefreshQueue").addEventListener("click", loadReviewQueue);
  $("btnRefreshTickets").addEventListener("click", loadTickets);
  $("btnCreateEngagement").addEventListener("click", createEngagement);
  $("btnSeedDemo").addEventListener("click", async () => {
    if (!confirm("Load the demonstration dataset? It creates 3 engagements and 4 findings labelled DEMO so every screen and report has data to show. It can only be loaded once.")) return;
    const box = $("engStatus");
    box.className = "status-toast";
    box.textContent = "Seeding demonstration data…";
    try {
      const data = await regApi("/api/seed-demo", "POST", {});
      box.textContent = `✅ Demo loaded: ${data.created.engagements} engagements, ${data.created.findings} findings.`;
      await loadRegister();
    } catch (e) {
      box.textContent = `⚠️ ${e.message}`;
    }
  });
  $("brDistrict").addEventListener("change", renderBranches);
  $("brSearch").addEventListener("input", renderBranches);
  $("fndStatus").addEventListener("change", renderFindingRegister);
  $("fndSeverity").addEventListener("change", renderFindingRegister);
  $("fndSearch").addEventListener("input", renderFindingRegister);
  $("tktFilter").addEventListener("change", loadTickets);


  // ======================================================================
  // EVIDENCE CUSTODY + BOARD / NBE PACK
  // ======================================================================
  let evidenceTarget = null;

  function defaultPeriod() {
    const now = new Date();
    return `${now.getFullYear()}-Q${Math.floor(now.getMonth() / 3) + 1}`;
  }

  async function openEvidence(findingId, branchCode) {
    evidenceTarget = { findingId, branchCode };
    $("evidenceTarget").textContent = `${findingId} · ${branchCode}`;
    await loadEvidence();
    $("evidenceCard").scrollIntoView({ behavior: "smooth", block: "center" });
  }

  async function loadEvidence() {
    if (!evidenceTarget) {
      $("evidenceArea").textContent = "Select a finding with 📎 in the register above.";
      return;
    }
    try {
      const data = await regApi(`/api/evidence?entity_type=finding&entity_id=${encodeURIComponent(evidenceTarget.findingId)}`);
      const items = data.evidence || [];
      if (!items.length) {
        $("evidenceArea").textContent = "No evidence attached to this finding yet.";
        return;
      }
      let html = `<div class="table-scroll"><table class="reg-tbl"><thead><tr>
        <th>ID</th><th>File</th><th>SHA-256</th><th>Retention</th><th>State</th><th>Actions</th>
        </tr></thead><tbody>`;
      for (const e of items) {
        html += `<tr>
          <td><code>${escapeHtml(e.evidence_id)}</code></td>
          <td>${escapeHtml(e.filename)}<div class="reg-note">${(e.size_bytes / 1024).toFixed(1)} KB · ${escapeHtml(e.content_type || "")}</div></td>
          <td><code title="${escapeHtml(e.sha256)}">${escapeHtml(String(e.sha256).slice(0, 16))}…</code></td>
          <td>${escapeHtml(String(e.retention_class || "").replace("AUDIT_EVIDENCE_", ""))}</td>
          <td>${statePill(e.status)}</td>
          <td><div class="reg-actions">
            <button class="sm ghost ev-dl" data-id="${escapeHtml(e.evidence_id)}" data-name="${escapeHtml(e.filename)}" type="button">⬇</button>
            ${!e.sealed && e.uploaded_by !== Number(session.user_id) && can("verify_remediation")
              ? `<button class="sm emerald ev-verify" data-id="${escapeHtml(e.evidence_id)}" type="button">✅ Verify</button>` : ""}
            <button class="sm ghost ev-trail" data-id="${escapeHtml(e.evidence_id)}" type="button">🧾 Custody</button>
          </div></td>
        </tr>`;
      }
      html += `</tbody></table></div>`;
      $("evidenceArea").innerHTML = html;
      $("evidenceArea").querySelectorAll(".ev-dl").forEach(b => b.addEventListener("click", () => downloadEvidence(b.dataset.id, b.dataset.name)));
      $("evidenceArea").querySelectorAll(".ev-verify").forEach(b => b.addEventListener("click", () => verifyEvidence(b.dataset.id)));
      $("evidenceArea").querySelectorAll(".ev-trail").forEach(b => b.addEventListener("click", () => showCustody(b.dataset.id)));
    } catch (e) {
      $("evidenceArea").textContent = `⚠️ ${e.message}`;
    }
  }

  async function uploadEvidence() {
    if (!evidenceTarget) { alert("Open a finding first (📎 in the register)."); return; }
    const input = $("evidenceFile");
    const file = input.files && input.files[0];
    if (!file) { alert("Choose a file to upload."); return; }
    if (file.size > 6 * 1024 * 1024) { alert("The limit is 6 MB per evidence object."); return; }
    const buffer = await file.arrayBuffer();
    let binary = "";
    const bytes = new Uint8Array(buffer);
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    try {
      const data = await regApi("/api/evidence", "POST", {
        action: "upload",
        entity_type: "finding",
        entity_id: evidenceTarget.findingId,
        filename: file.name,
        content_type: file.type || "application/octet-stream",
        data_base64: btoa(binary),
        retention_class: $("evidenceRetention").value,
      });
      input.value = "";
      alert(`Stored ${data.evidence.evidence_id}\nSHA-256: ${data.evidence.sha256}`);
      await loadEvidence();
    } catch (e) { alert(e.message); }
  }

  async function downloadEvidence(id, filename) {
    const spec = `/api/evidence?id=${encodeURIComponent(id)}&download=1`;
    try {
      const result = await deliverArtifact(spec, { fallbackName: filename || "evidence.bin" });
      const message = deliveryMessage(result);
      if (message) notice(message);
    } catch (e) { notice(`❌ ${e.message}`); }
  }

  async function verifyEvidence(id) {
    const note = prompt("Verification note (what you compared it against):", "Compared against the branch register") || "";
    try {
      await regApi("/api/evidence", "POST", { action: "verify", evidence_id: id, note });
      await loadEvidence();
    } catch (e) { alert(e.message); }
  }

  async function showCustody(id) {
    try {
      const data = await regApi(`/api/evidence?id=${encodeURIComponent(id)}`);
      const e = data.evidence;
      const lines = (e.custody || []).map(c => `${c.ts} · ${c.action} · ${c.username} · ${c.detail}${c.note ? " — " + c.note : ""}`);
      alert(`${e.evidence_id} · ${e.filename}\nSHA-256: ${e.sha256}\nRetention: ${e.retention_label} (until ${e.retention_until})\n\nCUSTODY\n${lines.join("\n")}`);
    } catch (err) { alert(err.message); }
  }

  // -------- board pack --------------------------------------------------
  async function loadBoardPack() {
    if (!session.authenticated) return;
    const period = ($("packPeriod").value || "").trim() || defaultPeriod();
    $("packPeriod").value = period;
    try {
      const [data, periods] = await Promise.all([
        regApi(`/api/board-pack?period=${encodeURIComponent(period)}`),
        regApi("/api/board-pack?periods=1"),
      ]);
      renderPack(data.pack);
      renderPeriods(periods.periods || []);
    } catch (e) {
      $("packBody").textContent = `⚠️ ${e.message}`;
    }
  }

  function renderPack(pack) {
    const cur = pack.current || {};
    const kpi = (v, l) => `<div class="kpi"><div class="kpi-v">${v}</div><div class="kpi-l">${escapeHtml(l)}</div></div>`;
    $("packKpis").innerHTML = [
      kpi(cur.findings_total || 0, "Findings in period"),
      kpi(cur.open_findings || 0, "Still open"),
      kpi(money(cur.exposure_etb), "Exposure"),
      kpi((pack.systemic_clusters || []).length, "Systemic patterns"),
      kpi((pack.follow_up || {}).overdue || 0, "Overdue MAPs"),
      kpi(cur.branches_audited || 0, "Branches with findings"),
    ].join("");
    const banner = $("packBanner");
    if (pack.locked) {
      banner.classList.remove("hidden");
      banner.textContent = `🔒 Period ${pack.period} is LOCKED by ${pack.locked_by || "—"} on ${pack.locked_at || ""}. This is the frozen snapshot (hash ${String(pack.pack_hash || "").slice(0, 16)}…).`;
    } else {
      banner.classList.add("hidden");
    }
    const prev = pack.previous || {};
    const areaRows = Object.entries(cur.by_area || {}).map(([a, n]) => `<tr><td>${escapeHtml(a)}</td><td>${n}</td></tr>`).join("");
    const clusterRows = (pack.systemic_clusters || []).map(c =>
      `<tr><td>${escapeHtml(c.title || "")}</td><td>${escapeHtml(c.area || "")}</td><td>${escapeHtml(String(c.severity || ""))}</td><td>${c.branch_count}</td></tr>`
    ).join("");
    const overdueRows = ((pack.follow_up || {}).overdue_items || []).map(t =>
      `<tr><td><code>${escapeHtml(t.ticket_id)}</code></td><td>${escapeHtml(t.branch_code)}</td><td>${escapeHtml(String(t.title || "").slice(0, 50))}</td><td>${escapeHtml(t.owner || "—")}</td><td>${escapeHtml(t.target_date || "—")}</td></tr>`
    ).join("");
    const pn = pack.narrative || {};
    const packMessages = (pn.key_messages || []).map((m, i) => `
      <div class="sec-block" style="margin-bottom:8px;">
        <div class="sec-title">${i + 1}. ${escapeHtml(m.headline || "")}</div>
        <div class="sec-body">${escapeHtml(m.body || "")}</div>
        ${m.ask ? `<div class="reg-note"><b>Implication:</b> <i>${escapeHtml(m.ask)}</i></div>` : ""}
      </div>`).join("");
    const packAsks = (pn.asks || []).map(a => `<li>${escapeHtml(a)}</li>`).join("");
    const packNote = key => (pn.reading || {})[key]
      ? `<div class="reg-note" style="margin:6px 0 10px;">${escapeHtml(pn.reading[key])}</div>` : "";

    $("packBody").innerHTML = `
      <div class="sec-block">
        <div class="sec-title">Executive summary — ${escapeHtml(pack.period_label || "")}</div>
        <div class="sec-body">${cur.findings_total || 0} finding(s) across ${cur.branches_audited || 0} branch(es);
        ETB ${Number(cur.exposure_etb || 0).toLocaleString()} quantified exposure;
        ${cur.open_findings || 0} still open.
        Prior period (${escapeHtml(prev.period || "—")}): ${prev.findings_total || 0} finding(s),
        ETB ${Number(prev.exposure_etb || 0).toLocaleString()}.
        ${cur.nbe_related || 0} finding(s) cite NBE directives or approved procedures.</div>
      </div>
      ${packNote("severity")}
      ${packMessages ? `<div class="sec-block"><div class="sec-title">Key messages</div>${packMessages}</div>` : ""}
      ${packAsks ? `<div class="sec-block"><div class="sec-title">What the Committee is asked to note and approve</div><ol style="margin:4px 0 0 18px;font-size:12.5px;line-height:1.55;">${packAsks}</ol></div>` : ""}
      <div class="sec-block">
        <div class="sec-title">Findings by audit area</div>
        <div class="table-scroll"><table class="reg-tbl"><thead><tr><th>Audit area</th><th>Findings</th></tr></thead><tbody>
        ${areaRows || `<tr><td colspan="2">No findings in this period.</td></tr>`}</tbody></table></div>
      </div>
      <div class="sec-block">
        <div class="sec-title">Systemic control patterns (≥3 branches)</div>
        <div class="table-scroll"><table class="reg-tbl"><thead><tr><th>Pattern</th><th>Area</th><th>Severity</th><th>Branches</th></tr></thead><tbody>
        ${clusterRows || `<tr><td colspan="4">No cross-branch pattern in this period.</td></tr>`}</tbody></table></div>
        ${packNote("systemic")}
      </div>
      <div class="sec-block">
        <div class="sec-title">Overdue management action plans</div>
        <div class="table-scroll"><table class="reg-tbl"><thead><tr><th>Ticket</th><th>Branch</th><th>Finding</th><th>Owner</th><th>Target</th></tr></thead><tbody>
        ${overdueRows || `<tr><td colspan="5">No overdue follow-up items.</td></tr>`}</tbody></table></div>
        ${packNote("ageing")}
      </div>
      <div class="reg-note">Pack reference (SHA-256): <code>${escapeHtml(String(pack.pack_hash || ""))}</code></div>`;
  }

  function renderPeriods(periods) {
    if (!periods.length) {
      $("periodArea").textContent = "No period has been locked yet.";
      return;
    }
    let html = `<div class="table-scroll"><table class="reg-tbl"><thead><tr>
      <th>Period</th><th>Status</th><th>Locked by</th><th>Locked at</th><th>Pack hash</th><th></th>
      </tr></thead><tbody>`;
    for (const p of periods) {
      html += `<tr>
        <td><b>${escapeHtml(p.period)}</b></td>
        <td>${statePill(p.status === "locked" ? "Locked" : "Open")}</td>
        <td>${escapeHtml(p.locked_by_username || "—")}</td>
        <td>${escapeHtml(p.locked_at || "—")}</td>
        <td><code title="${escapeHtml(p.pack_hash || "")}">${escapeHtml(String(p.pack_hash || "").slice(0, 14))}…</code></td>
        <td><button class="sm ghost pv-open" type="button" data-period="${escapeHtml(p.period)}">Open</button></td>
      </tr>`;
    }
    html += `</tbody></table></div>`;
    $("periodArea").innerHTML = html;
    $("periodArea").querySelectorAll(".pv-open").forEach(b => b.addEventListener("click", () => {
      $("packPeriod").value = b.dataset.period;
      loadBoardPack();
    }));
  }

  async function downloadPack() {
    const period = ($("packPeriod").value || "").trim() || defaultPeriod();
    try {
      regStatus("packStatus", "⏳ Rendering the pack…");
      const result = await deliverArtifact(`/api/board-pack?period=${encodeURIComponent(period)}&format=docx`, {
        fallbackName: `Board_Audit_Committee_Report_${period}.docx`,
      });
      regStatus("packStatus", `✅ ${result.filename}${result.sentToChat ? " — sent to your chat too." : ""}`);
    } catch (e) { regStatus("packStatus", `❌ ${e.message}`, false); }
  }

  async function lockPeriod() {
    const period = ($("packPeriod").value || "").trim() || defaultPeriod();
    const note = prompt(`Basis of preparation for locking ${period} (recorded permanently):`, "Presented to the Board Audit Committee");
    if (!note || !note.trim()) return;
    try {
      const data = await regApi("/api/board-pack", "POST", { action: "lock", period, note });
      regStatus("packStatus", `🔒 ${data.period.period} locked — hash ${String(data.period.pack_hash).slice(0, 16)}…`);
      await loadBoardPack();
    } catch (e) { regStatus("packStatus", `❌ ${e.message}`, false); }
  }

  async function unlockPeriod() {
    const period = ($("packPeriod").value || "").trim() || defaultPeriod();
    const reason = prompt(`Reason for re-opening ${period} (Director/CIAO only, recorded permanently):`, "");
    if (!reason || !reason.trim()) return;
    try {
      await regApi("/api/board-pack", "POST", { action: "unlock", period, reason });
      regStatus("packStatus", `🔓 ${period} re-opened. The unlock is recorded in the audit trail.`);
      await loadBoardPack();
    } catch (e) { regStatus("packStatus", `❌ ${e.message}`, false); }
  }

  $("btnUploadEvidence").addEventListener("click", uploadEvidence);
  $("btnPackPreview").addEventListener("click", loadBoardPack);
  $("btnRefreshPack").addEventListener("click", loadBoardPack);
  $("btnPackDocx").addEventListener("click", downloadPack);
  $("btnPackLock").addEventListener("click", lockPeriod);
  $("btnPackUnlock").addEventListener("click", unlockPeriod);



  // ======================================================================
  // WEB IDENTITY: sign-in, TOTP, and administration
  // ======================================================================
  let loginChallenge = "";
  let loginEmail = "";

  function loginMsg(text, ok = false) {
    const box = $("loginMsg");
    box.textContent = text || "";
    box.classList.toggle("ok", Boolean(ok));
  }

  function showLoginStep(step) {
    $("loginStepPassword").classList.toggle("hidden", step !== "password");
    $("loginStepTotp").classList.toggle("hidden", step !== "totp");
    $("loginStepRecovery").classList.toggle("hidden", step !== "recovery");
    $("loginSteps").textContent = step === "password"
      ? "Step 1 of 2 — email and password"
      : "Step 2 of 2 — second factor";
  }

  function openLogin() {
    $("loginOverlay").classList.remove("hidden");
    showLoginStep("password");
    loginMsg("");

    // Preset from the URL when an administrator sends an invite link
    try {
      const params = new URLSearchParams(window.location.search);
      const email = params.get("email");
      if (email) $("loginEmail").value = email;
    } catch {}
  }

  function closeLogin() {
    $("loginOverlay").classList.add("hidden");
    $("loginPassword").value = "";
    $("loginTotp").value = "";
    $("loginRecovery").value = "";
  }

  async function loginSubmit(payload) {
    const resp = await fetch("/api/auth", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    let data = {};
    try { data = await resp.json(); } catch {}
    if (!resp.ok || data.ok === false) throw new Error(data.error || `Sign-in failed (${resp.status})`);
    return data;
  }

  async function loginNext() {
    const email = $("loginEmail").value.trim();
    const password = $("loginPassword").value;
    if (!email || !password) { loginMsg("Enter your email and password."); return; }
    loginMsg("");
    $("btnLoginNext").disabled = true;
    try {
      const data = await loginSubmit({ action: "login", email, password });
      if (data.status === "totp_required") {
        loginChallenge = data.challenge;
        loginEmail = email;
        showLoginStep("totp");
        $("loginTotp").focus();
        return;
      }
      await afterLogin(data);
    } catch (e) {
      loginMsg(e.message);
    } finally {
      $("btnLoginNext").disabled = false;
    }
  }

  async function loginWithSecondFactor(code) {
    if (!loginChallenge) { showLoginStep("password"); loginMsg("Start again with your password."); return; }
    loginMsg("");
    try {
      const data = await loginSubmit({ action: "totp", challenge: loginChallenge, code });
      await afterLogin(data);
    } catch (e) {
      loginMsg(e.message);
    }
  }

  async function afterLogin(data) {
    closeLogin();
    await initAuth();
    if (data && data.must_change_password) {
      setTimeout(showChangePassword, 400);
    }
  }

  function showChangePassword() {
    const current = prompt("Set a new password.\n\nCurrent password:", "");
    if (!current) return;
    const next = prompt("New password (12+ characters, 3 of: lower, upper, digit, symbol):", "");
    if (!next) return;
    fetch("/api/auth", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "change_password", current_password: current, new_password: next }),
    })
      .then(async resp => ({ ok: resp.ok, data: await resp.json().catch(() => ({})) }))
      .then(result => {
        alert(result.ok ? "Password changed. Please sign in again with the new password." : (result.data.error || "Change failed."));
        if (result.ok) { session.authenticated = false; openLogin(); }
      });
  }

  async function signOut() {
    try { await fetch("/api/auth", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "logout" }) }); } catch {}
    session = { authenticated: false, mode: "", user_id: 0, username: "", is_admin: false, can_upload: false };
    authBadge.textContent = "Signed out";
    authBadge.classList.remove("ok");
    openLogin();
  }

  async function loadWebUsers() {
    if (!session.authenticated) return;
    try {
      const data = await regApi("/api/auth?users=1");
      renderWebUsers(data.users || []);
    } catch (e) {
      $("webUserArea").innerHTML = `<span class="muted">⚠️ ${escapeHtml(e.message)}</span>`;
    }
  }

  function renderWebUsers(users) {
    if (!users.length) {
      $("webUserArea").innerHTML = `<span class="muted">No web identities yet. Use <b>➕ New web user</b> to create the first one (for example the Chief Audit Officer or the Board Audit Committee chair).</span>`;
      return;
    }
    let html = `<div class="table-scroll"><table class="reg-tbl"><thead><tr>
      <th>User</th><th>Role &amp; scope</th><th>2FA</th><th>State</th><th>Last sign-in</th><th>Actions</th>
      </tr></thead><tbody>`;
    for (const u of users) {
      const scope = [u.unit, ...(u.districts || []), ...(u.branches || [])].filter(Boolean).join(" · ") || "All branches";
      html += `<tr>
        <td><b>${escapeHtml(u.full_name || u.email)}</b>
          <div class="reg-note">${escapeHtml(u.email)} · ${escapeHtml(u.user_id)}</div></td>
        <td>${escapeHtml(u.role_label)}<div class="reg-note">${escapeHtml(scope)}</div></td>
        <td>${u.totp_enabled
            ? `<span class="chip ok">TOTP on</span><div class="reg-note">${u.recovery_codes_left} recovery code(s)</div>`
            : `<span class="chip warn">No 2FA</span>`}</td>
        <td>${u.is_active ? statePill("Active") : statePill("Closed")}
          ${u.locked_until ? `<div class="reg-note">locked until ${escapeHtml(u.locked_until)}</div>` : ""}
          ${u.must_change_password ? `<div class="reg-note">must change password</div>` : ""}</td>
        <td>${escapeHtml(u.last_login_at || "—")}</td>
        <td><div class="reg-actions">
          <button class="sm emerald wu-enrol" data-id="${escapeHtml(u.user_id)}" type="button"
            title="${u.totp_enabled ? "Re-enrol authenticator" : "Set up authenticator"}">🔑 TOTP</button>
          <button class="sm ghost wu-reset" data-id="${escapeHtml(u.user_id)}" type="button">↺ Reset</button>
          <button class="sm ghost wu-unlock" data-id="${escapeHtml(u.user_id)}" type="button">🔓</button>
          <button class="sm ghost wu-revoke" data-id="${escapeHtml(u.user_id)}" type="button">⏏ Sessions</button>
          <button class="sm del wu-disable" data-id="${escapeHtml(u.user_id)}" type="button">${u.is_active ? "Disable" : "Disabled"}</button>
        </div></td>
      </tr>`;
    }
    html += `</tbody></table></div>
      <div id="enrolPanel" class="card hidden" style="margin-top:10px;background:var(--surface-2,#f7f9fc);"></div>`;
    $("webUserArea").innerHTML = html;
    $("webUserArea").querySelectorAll(".wu-enrol").forEach(b => b.addEventListener("click", () => beginWebEnrolment(b.dataset.id)));
    $("webUserArea").querySelectorAll(".wu-reset").forEach(b => b.addEventListener("click", () => resetWebPassword(b.dataset.id)));
    $("webUserArea").querySelectorAll(".wu-unlock").forEach(b => b.addEventListener("click", () => webUserAction("unlock", b.dataset.id)));
    $("webUserArea").querySelectorAll(".wu-revoke").forEach(b => b.addEventListener("click", () => webUserAction("revoke_sessions", b.dataset.id)));
    $("webUserArea").querySelectorAll(".wu-disable").forEach(b => b.addEventListener("click", () => {
      if (!confirm("Disable this web identity and revoke every session?")) return;
      webUserAction("disable_user", b.dataset.id);
    }));
  }

  function showCredentials(email, password, title = "Temporary password") {
    $("credTitle").textContent = title;
    $("credEmail").textContent = email;
    $("credPassword").textContent = password;
    $("credentialPanel").classList.remove("hidden");
    $("credentialPanel").scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function toggleWebUserForm(show) {
    $("webUserForm").classList.toggle("hidden", !show);
    if (show) {
      if (!$("webUserRole").options.length) {
        $("webUserRole").innerHTML = $("newUserRole").innerHTML;
        $("webUserRole").value = "audit_director";
      }
      $("webUserEmail").focus();
    }
  }

  async function createWebUser() {
    const body = {
      action: "create_user",
      email: $("webUserEmail").value.trim(),
      full_name: $("webUserFullName").value.trim(),
      role: $("webUserRole").value,
      unit: $("webUserUnit").value.trim(),
      districts: $("webUserDistricts").value.split(",").map(v => v.trim().toUpperCase()).filter(Boolean),
      branches: $("webUserBranches").value.split(",").map(v => v.trim().toUpperCase()).filter(Boolean),
    };
    try {
      const data = await regApi("/api/auth", "POST", body);
      const temp = data.user.temporary_password;
      showCredentials(data.user.email, temp, `Temporary password — ${data.user.user_id}`);
      toggleWebUserForm(false);
      $("webUserEmail").value = ""; $("webUserFullName").value = "";
      $("webUserDistricts").value = ""; $("webUserBranches").value = ""; $("webUserUnit").value = "";
      await loadWebUsers();
    } catch (e) { alert(e.message); }
  }

  async function beginWebEnrolment(userId) {
    try {
      const data = await regApi(`/api/auth?enrol=${encodeURIComponent(userId)}`);
      const e = data.enrolment;
      const panel = $("enrolPanel");
      panel.classList.remove("hidden");
      panel.innerHTML = `
        <div class="card-title" style="margin-bottom:6px;">🔑 Authenticator enrolment — ${escapeHtml(e.email)}</div>
        <div class="muted" style="margin-bottom:8px;">
          In Google Authenticator, Microsoft Authenticator, 1Password or Authy choose
          <b>Add account → Enter a setup key</b>, then type this key (30-second, 6-digit codes):
        </div>
        <div class="totp-secret">${escapeHtml(e.secret)}</div>
        <div class="reg-note" style="margin:8px 0;">Advanced: <code>${escapeHtml(e.otpauth_uri)}</code></div>
        <div class="row" style="gap:8px;">
          <input id="enrolCode" type="text" inputmode="numeric" maxlength="7" placeholder="Enter the 6-digit code shown" style="flex:1;" />
          <button id="btnEnrolConfirm" class="gold" type="button">Confirm enrolment</button>
        </div>
        <div id="enrolMsg" class="login-msg"></div>`;
      $("btnEnrolConfirm").addEventListener("click", () => confirmWebEnrolment(userId));
      $("enrolCode").focus();
    } catch (err) { alert(err.message); }
  }

  async function confirmWebEnrolment(userId) {
    const code = $("enrolCode").value.trim();
    if (!code) return;
    try {
      const data = await regApi("/api/auth", "POST", { action: "enrol_confirm", user_id: userId, code });
      const codes = data.enrolment.recovery_codes || [];
      alert(`Authenticator enrolled for ${data.enrolment.email}.\n\nSAVE THESE 8 SINGLE-USE RECOVERY CODES NOW — they are shown only once:\n\n${codes.join("\n")}`);
      await loadWebUsers();
    } catch (e) {
      $("enrolMsg").textContent = e.message;
    }
  }

  async function resetWebPassword(userId) {
    if (!confirm("Reset this user's password? Every session is revoked and 2FA stays as it is.")) return;
    try {
      const data = await regApi("/api/auth", "POST", { action: "reset_password", user_id: userId });
      showCredentials(data.user.email, data.user.temporary_password, "New temporary password (all sessions revoked)");
      await loadWebUsers();
    } catch (e) { alert(e.message); }
  }

  async function webUserAction(action, userId) {
    try {
      const data = await regApi("/api/auth", "POST", { action, user_id: userId });
      if (data.revoked !== undefined) alert(`${data.revoked} session(s) revoked.`);
      await loadWebUsers();
    } catch (e) { alert(e.message); }
  }

  // ======================================================================
  // CONSOLIDATED REPORTS + QAIP
  // ======================================================================
  function reportScopeValue() {
    const mode = $("reportScope").value;
    if (mode === "district") return { scope: "district", target: $("reportDistrict").value };
    if (mode === "branch") return { scope: "branch", target: $("reportBranch").value };
    return { scope: "enterprise", target: "" };
  }

  async function loadReports() {
    if (!session.authenticated) return;
    if (!$("reportPeriod").value) $("reportPeriod").value = defaultPeriod();
    await fillReportScope();
    await Promise.all([previewReports(), loadQaip()]);
  }

  async function fillReportScope() {
    if ($("reportDistrict").options.length) return;
    try {
      const data = await regApi("/api/directory");
      $("reportDistrict").innerHTML = (data.districts || [])
        .map(d => `<option value="${escapeHtml(d.code)}">${escapeHtml(d.code)} — ${escapeHtml(d.name || "")}</option>`).join("");
      $("reportBranch").innerHTML = (data.branches || [])
        .map(b => `<option value="${escapeHtml(b.code)}">${escapeHtml(b.code)} — ${escapeHtml(b.name || "")}</option>`).join("");
    } catch {}
  }

  async function previewReports() {
    const period = $("reportPeriod").value.trim() || defaultPeriod();
    const { scope, target } = reportScopeValue();
    try {
      const qs = `period=${encodeURIComponent(period)}&scope=${scope}${target ? `&target=${encodeURIComponent(target)}` : ""}`;
      const data = await regApi(`/api/consolidated?${qs}`);
      renderConsolidated(data.report);
    } catch (e) {
      $("reportBody").innerHTML = `<span class="muted">⚠️ ${escapeHtml(e.message)}</span>`;
    }
  }

  function renderConsolidated(report) {
    const k = report.kpis || {};
    const kpi = (v, l) => `<div class="kpi"><div class="kpi-v">${v}</div><div class="kpi-l">${escapeHtml(l)}</div></div>`;
    $("reportKpis").innerHTML = [
      kpi(k.findings_period ?? 0, "Findings in period"),
      kpi((k.change_findings > 0 ? "▲ " : k.change_findings < 0 ? "▼ " : "") + Math.abs(k.change_findings ?? 0), "vs prior period"),
      kpi(money(k.exposure_period), "Exposure ETB"),
      kpi((k.tickets_overdue ?? 0), "Overdue MAPs"),
      kpi(`${k.branches_audited ?? 0}/${k.branches_in_scope ?? 0}`, "Branches audited"),
      kpi(`${report.qaip?.overall_score ?? "—"}%`, "QAIP score"),
    ].join("");

    const districtRows = (report.districts || []).map(d => `<tr>
      <td><b>${escapeHtml(d.district_code)}</b></td>
      <td>${d.branches}</td><td>${d.audited}</td><td>${d.coverage_percent}%</td>
      <td>${d.findings}</td><td>${d.critical_high}</td>
      <td>${money(d.exposure_etb)}</td><td>${d.tickets_open}/${d.tickets_overdue}</td>
      <td>${d.avg_score ?? "—"}</td></tr>`).join("");

    const branchRows = (report.branches || []).map(b => `<tr>
      <td><b>${escapeHtml(b.branch_code)}</b></td>
      <td>${statePill(b.rating)}</td>
      <td>${b.score}</td>
      <td>${b.findings_period}</td>
      <td>${money(b.exposure_etb)}</td>
      <td>${b.tickets_overdue}</td>
      <td>${escapeHtml(b.next_audit_due || "—")}</td></tr>`).join("");

    const trendRows = (report.trend || []).map(t => `<tr>
      <td>${escapeHtml(t.period)}</td><td>${t.findings}</td><td>${t.critical_high}</td>
      <td>${money(t.exposure_etb)}</td><td>${t.open_findings}</td>
      <td>${t.branches_audited}</td><td>${t.avg_branch_score ?? "—"}</td></tr>`).join("");

    const systemicRows = (report.systemic_clusters || []).map(c => `<tr>
      <td>${escapeHtml(c.title || "")}</td><td>${escapeHtml(c.area || "")}</td>
      <td>${escapeHtml(String(c.severity || ""))}</td><td>${c.branch_count}</td></tr>`).join("");

    const overdueRows = ((report.ageing || {}).items || []).filter(t => t.days > 0).slice(0, 12).map(t => `<tr>
      <td><code>${escapeHtml(t.ticket_id)}</code></td><td>${escapeHtml(t.branch_code)}</td>
      <td>${escapeHtml(String(t.title || "").slice(0, 46))}</td><td>${escapeHtml(t.owner || "—")}</td>
      <td>${escapeHtml(t.target_date || "—")}</td><td>${t.days}</td></tr>`).join("");

    const narrative = report.narrative || {};
    const messagesHtml = (narrative.key_messages || []).map((m, i) => `
      <div class="sec-block" style="margin-bottom:8px;">
        <div class="sec-title">${i + 1}. ${escapeHtml(m.headline || "")}</div>
        <div class="sec-body">${escapeHtml(m.body || "")}</div>
        ${m.ask ? `<div class="reg-note"><b>Implication:</b> <i>${escapeHtml(m.ask)}</i></div>` : ""}
      </div>`).join("");
    const asksHtml = (narrative.asks || []).map(a => `<li>${escapeHtml(a)}</li>`).join("");
    const actionsHtml = (narrative.management_actions || []).map(a => `<li>${escapeHtml(a)}</li>`).join("");
    const note = key => (narrative.commentary || {})[key]
      ? `<div class="reg-note" style="margin:6px 0 10px;">${escapeHtml(narrative.commentary[key])}</div>` : "";

    $("reportBody").innerHTML = `
      <div class="sec-block">
        <div class="sec-title">Scope — ${escapeHtml(report.scope?.label || "")} · ${escapeHtml(report.period_label || "")}</div>
        <div class="sec-body">
          ${k.findings_period ?? 0} finding(s) in the period (${k.change_findings > 0 ? "+" : ""}${k.change_findings ?? 0} vs ${escapeHtml(report.prior_period || "")}),
          ETB ${money(k.exposure_period)} quantified exposure, ${k.findings_open ?? 0} still open,
          ${k.tickets_open ?? 0} open action(s) of which ${k.tickets_overdue ?? 0} are overdue (${k.overdue_rate ?? 0}%),
          ${(report.systemic_clusters || []).length} systemic pattern(s), ${(report.recurring_patterns || []).length} recurring pattern(s).
        </div>
      </div>
      ${messagesHtml ? `<div class="sec-block"><div class="sec-title">Key messages</div>${messagesHtml}</div>` : ""}
      ${asksHtml ? `<div class="sec-block"><div class="sec-title">What the Board Audit Committee is asked to note and approve</div><ol style="margin:4px 0 0 18px;font-size:12.5px;line-height:1.55;">${asksHtml}</ol></div>` : ""}
      <div class="sec-block">
        <div class="sec-title">Consolidated by district</div>
        <div class="table-scroll"><table class="reg-tbl"><thead><tr>
          <th>District</th><th>Branches</th><th>Audited</th><th>Coverage</th><th>Findings</th><th>C/H</th>
          <th>Exposure</th><th>MAP open/overdue</th><th>Avg score</th></tr></thead><tbody>
          ${districtRows || `<tr><td colspan="9">No district activity.</td></tr>`}</tbody></table></div>
        ${note("districts")}
      </div>
      <div class="sec-block">
        <div class="sec-title">Consolidated by branch</div>
        <div class="table-scroll"><table class="reg-tbl"><thead><tr>
          <th>Branch</th><th>Rating</th><th>Score</th><th>Findings</th><th>Exposure</th><th>Overdue</th><th>Next audit</th>
          </tr></thead><tbody>${branchRows || `<tr><td colspan="7">No branches in scope.</td></tr>`}</tbody></table></div>
        ${note("branches")}
      </div>
      <div class="sec-block">
        <div class="sec-title">Four-period trend</div>
        <div class="table-scroll"><table class="reg-tbl"><thead><tr>
          <th>Period</th><th>Findings</th><th>C/H</th><th>Exposure</th><th>Open</th><th>Branches</th><th>Avg score</th>
          </tr></thead><tbody>${trendRows}</tbody></table></div>
        ${note("trend")}
      </div>
      <div class="sec-block">
        <div class="sec-title">Systemic patterns (≥3 branches)</div>
        <div class="table-scroll"><table class="reg-tbl"><thead><tr>
          <th>Pattern</th><th>Area</th><th>Severity</th><th>Branches</th></tr></thead><tbody>
          ${systemicRows || `<tr><td colspan="4">None in this scope.</td></tr>`}</tbody></table></div>
        ${note("systemic")}
      </div>
      <div class="sec-block">
        <div class="sec-title">Overdue management actions</div>
        <div class="table-scroll"><table class="reg-tbl"><thead><tr>
          <th>Ticket</th><th>Branch</th><th>Finding</th><th>Owner</th><th>Target</th><th>Days</th></tr></thead><tbody>
          ${overdueRows || `<tr><td colspan="6">No overdue actions.</td></tr>`}</tbody></table></div>
        ${note("ageing")}
      </div>
      ${actionsHtml ? `<div class="sec-block"><div class="sec-title">17. Management actions requested</div><ol style="margin:4px 0 0 18px;font-size:12.5px;line-height:1.55;">${actionsHtml}</ol></div>` : ""}
      ${narrative.commentary?.qaip ? `<div class="sec-block"><div class="sec-title">Quality assurance</div><div class="sec-body">${escapeHtml(narrative.commentary.qaip)}</div></div>` : ""}
      <div class="reg-note">Report hash (SHA-256): <code>${escapeHtml(report.consolidated_hash || "")}</code></div>`;
  }

  async function downloadReport(fmt) {
    const period = ($("reportPeriod").value.trim() || defaultPeriod());
    const { scope, target } = reportScopeValue();
    const qs = `period=${encodeURIComponent(period)}&scope=${scope}${target ? `&target=${encodeURIComponent(target)}` : ""}&format=${fmt}`;
    const suffix = target ? `_${target}` : "";
    try {
      regStatus("reportStatus", "⏳ Rendering the consolidated report…");
      const result = await deliverArtifact(`/api/consolidated?${qs}`, {
        fallbackName: `Consolidated_Audit_Report_${period}${suffix}.${fmt}`,
      });
      regStatus("reportStatus", `✅ ${result.filename}${result.sentToChat ? " — sent to your chat too." : ""}`);
    } catch (e) { regStatus("reportStatus", `❌ ${e.message}`, false); }
  }

  async function downloadQaip() {
    const period = ($("reportPeriod").value.trim() || defaultPeriod());
    try {
      regStatus("reportStatus", "⏳ Rendering the QAIP report…");
      const result = await deliverArtifact(`/api/qaip?period=${encodeURIComponent(period)}&format=docx`, {
        fallbackName: `QAIP_Report_${period}.docx`,
      });
      regStatus("reportStatus", `✅ ${result.filename}${result.sentToChat ? " — sent to your chat too." : ""}`);
    } catch (e) { regStatus("reportStatus", `❌ ${e.message}`, false); }
  }

  async function loadQaip() {
    if (!session.authenticated) return;
    const period = ($("reportPeriod").value.trim() || defaultPeriod());
    try {
      const data = await regApi(`/api/qaip?period=${encodeURIComponent(period)}`);
      renderQaip(data.qaip);
    } catch (e) {
      $("qaipArea").innerHTML = `<span class="muted">${can("view_qaip") ? "⚠️ " + escapeHtml(e.message) : "Your role cannot view the QAIP metrics. Quality metrics are available to supervisors, the QA reviewer, the Director, the CAO and the Board Audit Committee."}</span>`;
      $("qaipBadge").textContent = "Restricted";
    }
  }

  function renderQaip(qaip) {
    if (!qaip) return;
    $("qaipBadge").textContent = `${qaip.overall_score}% · ${qaip.overall_status}`;
    $("qaipBadge").className = `chip ${qaip.overall_score >= 90 ? "ok" : qaip.overall_score >= 70 ? "warn" : "del"}`;
    const metrics = (qaip.metrics || []).map(m => {
      const cls = m.status === "Green" ? "st-closed" : m.status === "Amber" ? "st-open" : m.status === "Red" ? "st-returned" : "st-active";
      return `<tr>
        <td>${escapeHtml(m.label)}<div class="reg-note">${escapeHtml(m.basis)}</div></td>
        <td>${m.value === null ? "—" : m.value + (m.unit === "%" ? "%" : " " + m.unit)}</td>
        <td>${m.target}${m.unit === "%" ? "%" : " " + m.unit}</td>
        <td><span class="pill ${cls}">${escapeHtml(m.status)}</span></td>
        <td class="reg-note">${escapeHtml((m.standards || []).join(", "))}</td></tr>`;
    }).join("");
    const std = qaip.standards || {};
    const counts = std.counts || {};
    $("qaipArea").innerHTML = `
      <div class="table-scroll"><table class="reg-tbl"><thead><tr>
        <th>Metric</th><th>Result</th><th>Target</th><th>Rating</th><th>IIA</th></tr></thead><tbody>${metrics}</tbody></table></div>
      <div class="sec-block" style="margin-top:10px;">
        <div class="sec-title">IIA Global Internal Audit Standards (2024) — ${std.total_standards || 0} standards mapped</div>
        <div class="sec-body">
          ${counts.automated || 0} evidenced automatically · ${counts.supported || 0} supported by the platform ·
          ${counts.manual || 0} maintained as manual documents · <b>${std.covered_pct || 0}% covered</b>.
        </div>
      </div>`;
  }

  $("btnLoginNext").addEventListener("click", loginNext);
  $("loginPassword").addEventListener("keydown", e => { if (e.key === "Enter") loginNext(); });
  $("btnLoginTotp").addEventListener("click", () => loginWithSecondFactor($("loginTotp").value.trim()));
  $("loginTotp").addEventListener("keydown", e => { if (e.key === "Enter") loginWithSecondFactor($("loginTotp").value.trim()); });
  $("btnUseRecovery").addEventListener("click", () => { showLoginStep("recovery"); $("loginRecovery").focus(); });
  $("btnLoginRecovery").addEventListener("click", () => loginWithSecondFactor($("loginRecovery").value.trim()));
  $("btnShowPasscode").addEventListener("click", () => {
    closeLogin();
    passcodeCard.classList.remove("hidden");
    passEl.focus();
  });

  $("btnCopyCred").addEventListener("click", async () => {
    const text = $("credPassword").textContent;
    try {
      await navigator.clipboard.writeText(text);
      $("btnCopyCred").textContent = "Copied ✓";
      setTimeout(() => { $("btnCopyCred").textContent = "Copy"; }, 1800);
    } catch {
      const range = document.createRange();
      range.selectNodeContents($("credPassword"));
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      notice("Selected — press Ctrl/Cmd+C to copy.");
    }
  });
  $("btnDismissCred").addEventListener("click", () => {
    $("credentialPanel").classList.add("hidden");
    $("credPassword").textContent = "";
  });
  $("btnAddWebUser").addEventListener("click", () => toggleWebUserForm($("webUserForm").classList.contains("hidden")));
  $("btnCancelWebUser").addEventListener("click", () => toggleWebUserForm(false));
  $("btnCreateWebUser").addEventListener("click", createWebUser);
  $("btnWebUsers").addEventListener("click", loadWebUsers);
  $("btnRefreshReports").addEventListener("click", loadReports);
  $("btnReportPreview").addEventListener("click", previewReports);
  $("btnReportDocx").addEventListener("click", () => downloadReport("docx"));
  $("btnReportXlsx").addEventListener("click", () => downloadReport("xlsx"));
  $("btnQaipDocx").addEventListener("click", downloadQaip);
  $("reportScope").addEventListener("change", () => {
    const mode = $("reportScope").value;
    $("reportDistrict").classList.toggle("hidden", mode !== "district");
    $("reportBranch").classList.toggle("hidden", mode !== "branch");
  });
  $("reportPeriod").addEventListener("change", () => { previewReports(); loadQaip(); });

  initAuth();
</script>
</body>
</html>
"""
