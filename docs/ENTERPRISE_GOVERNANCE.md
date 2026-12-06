# Enterprise Audit Governance Layer — 30-Branch Pilot

This document describes the governance layer added on top of `@biauditbot` and the
Telegram Mini App: the branch register, engagement lifecycle, maker-checker
workflow, hash-chained evidence trail, follow-up (Management Action Plan)
register, deterministic branch ratings, row-level access scope, and the
confidentiality guardrail that keeps customer PII inside the bank.

**Pilot scope: 30 branches in 3 districts** (Addis East `ADE`, Addis West `ADW`,
Adama `ADM`). The data model is unchanged for 500+ branches — the register is
data, not code.

---

## 1. What changed, in one page

| Capability | Before | Now |
|---|---|---|
| Branch / district register | none | 30 seeded branches, 3 districts, risk tier, audit cycle dates, coverage tracking |
| Engagement lifecycle | none | `planned → fieldwork → submitted → reviewed → approved → locked → closed` |
| Finding lifecycle | one-shot draft | `draft → submitted → returned → reviewed → approved → locked` (+ Director re-open) |
| Segregation of duties | declarative permissions only | **enforced**: no self-approval, approver ≠ reviewer, distinct verifier for remediation |
| Evidence trail | activity log entries | append-only **hash chain** per finding/engagement + daily anchor |
| Follow-up / MAP | manual | ticket register with owner, target date, ageing buckets, verification-and-close |
| Branch rating | none | deterministic 5-band score from severity weights and open/rectified status |
| Cross-branch analytics | none | recurrence fingerprints + **k-anonymity ≥ 3 branches** clusters |
| Access scope | free-text "unit" | **row-level**: districts/branches per user, fail-closed |
| PII to the LLM provider | raw | **deterministic redaction** with reversible vault, re-hydrated locally |
| Roles | 16 | **22** (adds Audit Manager, QA Reviewer, Branch Manager, District Business Director, CEO/Top Management, Board Audit Committee) |
| Evidence files | references only | **immutable encrypted object store** (Supabase Storage) with SHA-256, custody log, second-person verification, sealed on lock |
| Board / NBE reporting | none | **Board Audit Committee pack (.docx)** with heatmap, systemic patterns, ageing, NBE summary — and **period locking** |
| Report explanation | tables only | **deterministic narrative layer**: every table carries what it shows, why it moved, what it implies and what is asked of the reader, plus appendices (register, definitions, basis of preparation, limitations, document control) |
| Consolidated reporting | per-branch documents only | **one consolidated pack** (enterprise / district / branch) in **.docx and a 10-sheet analyst .xlsx**: league tables, four-period trend, recurrence, ageing, evidence custody, QAIP |
| Quality assurance (QAIP) | none | **10 quality metrics** computed from the register + **all 52 IIA 2024 Standards mapped** with evidence and support level |
| Management / Board sign-in | Telegram only | **email + password + TOTP 2FA** web identities with server-side sessions, lockout and audit trail |

Test coverage: `tests/test_enterprise_governance.py` (23 tests),
`tests/test_evidence_and_board_pack.py` (8 tests),
`tests/test_identity_and_consolidated.py` (10 tests) and
`tests/test_report_narrative.py` (8 tests) and `tests/test_delivery.py` (18 tests) — scope isolation,
maker-checker, lock immutability, tamper detection, SoD on remediation, durability
across restarts, HTTP API authorisation, the redaction round-trip, password/TOTP
correctness (RFC 6238 vector, replay, lockout, idle expiry), QAIP arithmetic and
consolidated-report aggregation and rendering.

---

## 2. Data model

Storage runs on the existing Supabase/Postgres/SQLite knowledge-base connection
(`src/audit_records.py` → `RecordStore`), so **no new infrastructure and no
Supabase migration are required**. Records are Fernet-encrypted at rest when
`KB_ENCRYPTION_KEY` is set.

| Collection | Key | Contents |
|---|---|---|
| `districts` | `ADE` | code, name, region |
| `branches` | `ADE-002` | name, district, city, risk tier, staff count, last/next audit date, status |
| `engagements` | `ENG-2026-0001` | branch, period, plan (start/end/hours), team, state, rating |
| `findings` | `FND-2026-000001` | 5C content, severity, exposure, annex rows, fingerprint, recurrence count, AI metadata, redaction metadata, state |
| `versions` | `finding:FND-…:0001` | append-only snapshot per action with `prev_hash` / `hash` |
| `tickets` | `TKT-2026-000001` | MAP item, owner, target date, progress log, evidence, state |
| `anchors` | `2026-12-06` | daily tamper-evidence anchor (version count + last hash) |
| `sequences` | `engagements_2026` | human-readable ID counters |

Every write is a single statement / single REST upsert, so a Render restart
mid-audit cannot half-write a finding.

---

## 3. Roles and row-level scope

22 roles, grouped in the UI:

* **Branch & District** — Branch Operation Auditor, District Auditor
* **Head Office** — Corporate, KYC/AML, Finance/GL, Credit, Trade Finance, IT & Digital, General Operation auditors
* **Management & Review** — Operation Audit Team Leader, **Operation Audit Manager (Report Lock)**, Operation Audit District Manager, Division Manager, **QA Reviewer (QAIP)**
* **Business & Management** — **Branch Manager (Action Plan Owner)**, **District Business Director**
* **Executive & Board** — Internal Audit Department Director, Chief Internal Audit Officer, **CEO / Top Management**, **Board Audit Committee Member**, System Admin

Scope resolution (`scope_of`):

| Mode | Who | Sees |
|---|---|---|
| `all` | Director, CIAO, QA, CEO, Board, Admin | all 30 pilot branches |
| `districts` | Team Leader, Audit/ District Manager, District Auditor, Division Manager, District Business Director | every branch in the assigned district codes |
| `branches` | Branch/Head Office auditors, Branch Manager | only the assigned branch codes |
| `none` | anyone unassigned | **nothing** (fail-closed, with a UI banner telling them to ask the administrator) |

Assign assignments in **Users & Access → District codes / Branch codes**, or via
`POST /api/users` with `districts` / `branches`.

---

## 4. Workflow and segregation of duties

`src/workflow.py` holds a single transition table. Each action names the
permission required and the separation rule applied:

| Action | From → To | Permission | Rule |
|---|---|---|---|
| submit | draft/returned → submitted | `submit_findings` | author or delegate |
| review | submitted → reviewed | `review_findings` | note required, **actor ≠ author** |
| return | submitted/reviewed → returned | `review_findings` | **reason required** |
| approve | reviewed → approved | `approve_reports` | note required, **actor ≠ author**, **actor ≠ reviewer** |
| lock | approved → locked | `lock_reports` | note required |
| reopen | locked/approved → reviewed | `reopen_reports` | **reason required** (Director authority) |

Engagements use the same machinery, plus two extra gates: a branch report cannot
be locked while any finding on it is still unlocked, and locking updates the
branch's `last_audited` / `next_audit_due` so coverage stays accurate.

---

## 5. Hash-chained evidence trail

Every create/edit/transition appends a version record:

```
hash = SHA256( prev_hash | seq | entity | action | SHA256(snapshot) | actor_id | timestamp )
```

* `GET /api/lineage?entity_type=finding&entity_id=FND-…&verify=1` re-derives the
  whole chain from the stored snapshots and reports `intact: true|false` plus the
  broken sequence number.
* Editing a stored snapshot, rewriting a link, or replaying an old record is
  detected (covered by `test_hash_chain_is_verifiable_and_detects_tampering`).
* A **daily anchor** record holds the version count and head hash for the day —
  cheap tamper evidence that does not require a blockchain or a new service.

---

## 6. Confidentiality guardrail (new)

`src/redaction.py` masks customer-identifying data **before** any Groq/Gemini
call, and re-hydrates the model output locally:

| Masked | Preserved for audit quality |
|---|---|
| account numbers (labelled `A/C`, `account no`, `beneficiary account`, `card`) | GL / chart-of-accounts codes |
| Ethiopian phone numbers (`+251…`, `09…`, `07…`) | ETB amounts and exposures |
| TIN, national ID / passport, e-mail | voucher, ticket, serial and reference numbers |
| person names after `customer/Mr/Mrs/Dr/Ato` labels | branch codes, dates, control references |

The token vault (`⟦ACCT-1⟧ → 1002345678`) never leaves the bank; the auditor
sees the real value because re-hydration happens inside the server. Disable only
with an explicit compliance decision: `REDACT_PII_BEFORE_LLM=false`.

---

## 7. Follow-up register (IIA Standard 2500)

1. Manager approves a finding.
2. Team Leader raises a MAP ticket (`⏰ Raise MAP`) with owner + target date.
3. The action owner posts progress/evidence (`📝 Progress`), moving the ticket to
   `In-Progress` / `Ready for Verification`.
4. A **different** auditor with `verify_remediation` inspects the evidence and
   closes it (`✅ Verify & close`). The finding flips to `Rectified`, and the
   branch rating improves on the next computation.

Blocked by design: owner self-verification, raiser closure, closure without an
evidence reference, and any change to a closed ticket.

---

## 8. Analytics

`GET /api/dashboard` returns, always within the caller's scope:

* audit coverage (scheduled / due within 60 days / overdue, coverage %),
* findings by severity, state and audit area, total exposure, mean days submit→lock,
* follow-up ageing buckets (Current, 1–30, 31–60, 61–90, >90 days overdue),
* rating distribution across branches,
* **recurrence clusters** — same `fingerprint` (area + control ref + root cause)
  appearing in ≥ 3 branches, i.e. systemic weaknesses, never single-branch noise.

Branch rating is a pure function (`rate_branch`): 100 minus weighted penalties
(critical 22, high 12, medium 6, low 2.5; open findings count in full, rectified at
30%, repeats at +25%), mapped to Strong ≥ 85 / Satisfactory ≥ 70 / Needs
Improvement ≥ 55 / Unsatisfactory ≥ 35 / Critical. Same evidence ⇒ same rating.

---

## 8a. Evidence objects and chain of custody

`src/evidence_store.py` + `AuditRepository.attach_evidence()`.

| Property | Implementation |
|---|---|
| Encryption | the file is Fernet-encrypted **in the process**; the object that reaches Supabase Storage (or the `evidence_blobs` table) is ciphertext |
| Integrity | SHA-256 computed on upload, stored in the register, and **re-computed on every read**; a mismatch refuses the download and writes a `CRITICAL` log entry |
| Immutability | content-addressed path (`objects/{sha[:2]}/{sha}.{ext}`) — a different file can never overwrite an object; there is **no delete method** |
| Custody | append-only `custody[]` per object: UPLOADED → VIEWED → VERIFIED → SEALED, each with timestamp, user, role and note |
| Segregation of duties | the uploader cannot verify their own evidence; verification requires `verify_remediation` |
| Sealing | locking a finding or branch report seals its evidence set; nothing can be added to a locked finding |
| Retention | `AUDIT_EVIDENCE_7Y` (default), `AUDIT_EVIDENCE_10Y`, `WORKING_PAPER_5Y`, `TRANSIENT_90D`; `retention_until` is computed and stored per object |
| Scope | evidence inherits the branch scope of its finding; cross-district access is denied and logged |
| Size limit | 6 MB per object (base64 JSON transport), 9 MB body cap on the endpoint |

Storage backends: **Supabase Storage** private bucket `audit-evidence` (created
automatically), or an `evidence_blobs` table for Postgres/SQLite deployments.

---

## 8b. Board Audit Committee / NBE pack and period locking

`src/board_reports.py` + `AuditRepository.board_pack() / lock_period() / unlock_period()`.

* **Periods** — `2026-Q4`, `2026-10` or `2026` are normalised to quarters; findings are
  attributed by their engagement period month, so a pack never borrows another
  period's findings.
* **Pack contents** — cover page, executive summary with prior-period comparison,
  enterprise KPI table, **audit-area × district heatmap**, branch rating
  distribution, systemic control patterns (≥3 branches), top quantified exposures,
  Management Action Plan ageing, NBE compliance summary, coverage/plan status,
  governance sign-off page with the pack SHA-256.
* **No model writes a figure** — every number comes from the register.
* **Period locking** — the Director, CIAO or System Admin locks a period with a
  written basis of preparation. The pack payload snapshot, its SHA-256 and the
  .docx hash are frozen; later requests return the sealed snapshot even if new
  findings arrive. Re-opening requires the same authority plus a written reason,
  and both actions are appended to the hash chain under entity type `period`.
* **Distribution** — the pack is generated in memory and streamed as
  `Board_Audit_Committee_Report_{period}.docx`; nothing is written to a public path.

---

## 8c. Web identity for management and the Board

Telegram remains the auditor channel. Directors, executive management and the
Board Audit Committee get an ordinary web login (`src/web_identity.py`).

| Property | Implementation |
|---|---|
| Password storage | **scrypt** (N=16384, r=8, p=1) with a per-user salt; plaintext is never stored, never logged, never returned by any API |
| Password policy | 12+ characters and at least three of lower / upper / digit / symbol; reuse of the current password refused |
| Second factor | **TOTP** (RFC 6238, SHA-1, 6 digits, 30-second step, ±1 window) plus **8 single-use recovery codes** (stored as SHA-256 digests) |
| Replay protection | a TOTP counter used once cannot be used again; the enrolment code is the single documented exception |
| Sessions | server-side record (`web_sessions`) + HMAC-signed `ibia_session` cookie (HttpOnly, Secure on HTTPS, SameSite=Lax); 12-hour absolute life, 90-minute idle timeout, revocation on disable / password change / log-out |
| Lockout | 5 failed attempts → 15-minute lock (`423`), per-account counter, per-IP rate limit on the endpoint |
| Enumeration | unknown email and wrong password return the identical `401 bad_credentials` |
| Attribution | each web identity maps to a stable 12-digit numeric id that cannot collide with a Telegram id; role, district and branch scope come from the same 22-role matrix |
| Audit | WEB_LOGIN / WEB_TOTP / WEB_LOCKOUT / WEB_SESSION / WEB_LOGOUT / WEB_PASSWORD_* rows in the persistent audit log |

The Mini App opens a sign-in overlay automatically when no Telegram session and no
valid cookie are present: email + password → 6-digit code (or a recovery code) →
the normal interface, scoped by role. Enrolment is a two-step administrator flow
(`/api/auth?enrol=WU-0001` → confirm with a live code) that returns the secret once
and the recovery codes once.

---

## 8d. Quality assurance (QAIP) and IIA Standards conformance

`src/qaip.py` implements Principle 12 — Enhance Quality and Standard 8.3.

Ten metrics, each with a target, a rating and the standards it supports:
plan completion, review turnaround, five-C documentation completeness, evidence
coverage on locked findings, second-officer evidence verification, independent
review coverage, MAP closure rate, overdue management actions, independent
verification of closures, and deterministic rating coverage. Denominators of zero
are reported as **Not measured** rather than as a failure, so a fresh register is
not painted red. The weighted score maps to Conforming (≥90), Partially conforming
(≥70) or Improvement required.

All **52 standards** of the IIA *Global Internal Audit Standards* (2024, effective
9 January 2025) are mapped, grouped by the five domains and fifteen principles,
each with the evidence this platform produces and whether that evidence is
**Automated**, **Supported** or a **Manual document**. Current coverage: 25
automated, 15 supported, 12 manual (≈77%).

Outputs: `/api/qaip` (JSON) and `/api/qaip?format=docx` (report with metrics,
basis of each metric, domain map, full standards table and a sign-off block).

---

## 8e. Consolidated audit report

`src/consolidated_reports.py` produces one pack for the **enterprise**, a
**district** or a **single branch**, and the content is identical across the two
formats.

| Section | Content |
|---|---|
| 1–2 | Executive summary with movement against the prior period, enterprise scorecard |
| 3 | District league table: coverage %, findings, critical/high, exposure, open findings, MAP open/overdue, average score |
| 4 | Branch-by-branch table: rating, score, findings, exposure, open items, MAP, last and next audit |
| 5–7 | Shaded audit-area × district heatmap, rating distribution, four-period trend |
| 8–9 | Systemic patterns (≥3 branches) and recurring patterns across periods |
| 10–11 | Highest quantified exposures, MAP ageing matrix and the overdue list with owners |
| 12–13 | NBE compliance summary, audit coverage and plan status |
| 14–15 | Evidence custody and retention, QAIP metrics and the IIA conformance map |
| 16 | Governance sign-off with the report SHA-256 |

The `.xlsx` companion has ten sheets (Cover, KPIs, Districts, Branches, Heatmap,
Trend, Follow-up, Systemic, QAIP, IIA Standards) with frozen headers and colour
coding, so analysts can pivot on the same numbers the Board sees. Both files are
generated in memory, carry a content hash, and are written to the audit log
(`REPORT_CONSOLIDATED_DOCX` / `_XLSX`) with that hash.

Scope is enforced twice: the endpoint permission (`export_consolidated`) and the
row-level scope. A district auditor can produce their district pack and cannot
open another district; a branch auditor sees their branch only.

---

## 8f. The narrative layer (how the reports explain themselves)

`src/report_narrative.py` turns the register into prose. Every sentence is generated
from the same data as the table it explains, so a report can never contradict its
own figures, and a locked period re-renders identically.

What the reports now contain, beyond the tables:

| Element | What it does |
|---|---|
| *How to read this report* | tells each audience which sections matter to them and in what order |
| *Basis of preparation and methodology* | the eight rules the numbers obey — the finding lifecycle and segregation of duties, the hash chain and evidence sealing, how exposure is defined, the rating formula and its weights, period attribution, follow-up closure, and period locking |
| *Key messages* | three to five data-derived messages, each with the figure that justifies it and the implication for the reader |
| *What the Committee is asked to note and approve* | the explicit decisions, not an implicit request to "note the report" |
| *Section commentary* | a paragraph after each table: what concentrates where, what the movement means, what happens if nothing changes |
| *Management actions requested* | the numbered action list generated from overdue items, unverified evidence, critical findings and coverage gaps |
| *Appendix — findings register* | every finding in the period, ordered by severity then exposure, so any total can be traced to a row |
| *Appendix — definitions* | severity bands with the response each one requires, rating bands with their score ranges, ageing bands with the escalation they trigger, and a glossary |
| *Appendix — data quality and limitations* | what the figures are not, and where the reader should not rely on them |
| *Document control* | reference, scope, distribution, classification, version and lock status |

The narrative is deliberately template-driven rather than model-written: an
auditor can sign it, and a supervisor can re-perform it.

---

---

## 8g. Adding an officer with a real scope

`/add_user <telegram_id> <role> <Name> | <Unit> | <scope>` records the role **and** the
district/branch codes the role may see, because a branch role without scope is a
signed-in officer with an empty register. `security.parse_user_scope` parses the third
segment (`ADE-002` → branch, `ADE` → district), the bot echoes the recorded scope back,
and it warns explicitly when a scoped role was created without one. The same fields are
on the Users & Access form, so either route produces the same record.

## 8g. Delivery — every export reaches the officer, on every platform

A generated file is only useful if it arrives. The platform therefore treats
delivery as part of the render:

| Platform | What happens when an export button is pressed |
|---|---|
| Desktop browser / web identity | the artifact is fetched with the session and saved to the device |
| Telegram Desktop, Android, iOS | the artifact is **sent into the chat by the bot** *and* offered to the client's own downloader; the chat copy is the guaranteed path because an in-app WebView cannot always write to the file system |
| Any client with a session-less link | `POST /api/download-link` mints a 15-minute HMAC token bound to **one** artifact spec, so `Telegram.WebApp.downloadFile` (and a pasted link) can fetch it without a passcode |

Design rules the implementation holds to:

* **One artifact, one token.** A token for `Board pack · 2026-Q4 · docx` is refused for
  any other period, format or report (`delivery.normalise_spec` canonicalises the spec
  and the handler compares it before authorising).
* **Tokens are signed with the deployment's own secrets**, so a link dies with the
  instance and cannot be replayed elsewhere.
* **A failed chat upload never loses the file.** `send_to_chat="both"` returns the bytes
  with `X-Sent-To-Chat: 0` and the reason in `X-Chat-Error`, and the app saves the file
  locally; `send_to_chat="chat"` returns a JSON error explaining why.
* **Every delivery is logged** (`EXPORT_*`, `EXPORT_CHAT`) with the filename and byte
  count, so the trail shows what left the system and where it went.
* **No endpoint accepts a download link unless it declares an artifact spec** — the base
  handler refuses `?t=` on anything that does not opt in.

Covered surfaces: working paper `.docx`, 14-sheet master `.xlsx`, formal management
report `.docx`, batch exports, `.xlsx → .docx` conversion, consolidated report
`.docx`/`.xlsx` (enterprise, district, branch), Board pack `.docx`, QAIP report
`.docx`, and evidence downloads.

---

## 9. API surface

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/api/directory` | districts + branches in scope; `seed`; `upsert_branch` |
| GET/POST | `/api/engagements` | list / create / transition |
| GET/POST | `/api/findings` | list / get (`?id=`) / create / update / transition |
| GET | `/api/review-queue` | what my role must act on now |
| GET/POST | `/api/tickets` | MAP register: list / create / update / verify |
| GET | `/api/dashboard` | KPIs, coverage, ageing, recurrence clusters |
| GET | `/api/lineage` | version chain + `verify=1` integrity check |
| GET/POST | `/api/evidence` | upload (`data_base64`), list by finding, verify, detail, `?download=1` |
| GET/POST | `/api/board-pack` | pack JSON, `format=docx`, `periods=1`, lock / unlock |
| GET | `/api/consolidated` | consolidated report: `period`, `scope=enterprise\|district\|branch`, `target`, `format=json\|docx\|xlsx` |
| GET | `/api/qaip` | QAIP metrics + IIA conformance: `period`, `format=json\|docx` |
| GET/POST | `/api/auth` | `me=1`, `users=1`, `enrol=<id>`, and actions `login`, `totp`, `logout`, `change_password`, `create_user`, `update_user`, `reset_password`, `unlock`, `enrol_begin`, `enrol_confirm`, `disable_totp`, `revoke_sessions` |

All endpoints authenticate with the existing Telegram `initData` or admin
passcode, then authorise twice (endpoint permission, then branch scope). Denials
are written to the persistent audit log as `ACCESS_DENIED`.

---

## 10. Telegram companion commands

`/queue` — my review/approval/lock queue
`/tickets` — overdue action plans in my scope
`/branches` — branch register with ratings and cycle status
`/engage ADE-002 2026-12` — open an engagement (Team Leader and above)

The Mini App adds five panes: **Branches & Engagements** (with an evidence drawer),
**Review Queue**, **Follow-Up & MAP**, **Consolidated Reports** (with QAIP and IIA
conformance), and **Board Pack**, plus web-identity administration and scope fields
in **Users & Access**, and a full sign-in overlay for non-Telegram users.

---

## 11. Deliberate design decisions

1. **No LLM ever assigns a risk rating or a branch rating.** The model proposes a
   severity per finding; ratings are computed from stored data so they are
   reproducible in front of an examiner.
2. **Fail-closed scope.** An unassigned user sees nothing rather than everything.
3. **No deletion of findings.** Locked records can only be re-opened with a reason
   and a new version; nothing is ever hard-deleted.
4. **No new infrastructure.** The register reuses the existing database
   connection, so the free-tier deployment keeps working.
5. **Evidence retention is separate from policy retention.** Policy PDFs are still
   deleted after ingest; audit evidence references/hashes are retained in the
   finding record.

---

## 12. Next increments (not in this build)

* SSO / Entra ID federation as an additional sign-in method next to the local
  email + TOTP identities.
* Background job queue and progress reporting for large PDF ingestion.
* Board Audit Committee / NBE reporting pack templates and period locking.
* Audit plan module (risk-based annual plan, budget vs. actual hours).
* Optional cron (external scheduler) for deadline reminder messages.
