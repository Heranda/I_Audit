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

Test coverage: `tests/test_enterprise_governance.py` (19 tests) and
`tests/test_evidence_and_board_pack.py` (8 tests) — scope isolation,
maker-checker, lock immutability, tamper detection, SoD on remediation, durability
across restarts, HTTP API authorisation, and the redaction round-trip.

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

All endpoints authenticate with the existing Telegram `initData` or admin
passcode, then authorise twice (endpoint permission, then branch scope). Denials
are written to the persistent audit log as `ACCESS_DENIED`.

---

## 10. Telegram companion commands

`/queue` — my review/approval/lock queue
`/tickets` — overdue action plans in my scope
`/branches` — branch register with ratings and cycle status
`/engage ADE-002 2026-12` — open an engagement (Team Leader and above)

The Mini App adds four panes: **Branches & Engagements** (with an evidence drawer),
**Review Queue**, **Follow-Up & MAP**, and **Board Pack**, plus scope fields in
**Users & Access**.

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

* Web identity for management/Board users (email + TOTP or Entra ID); the current
  channel is Telegram plus the admin passcode.
* Board Audit Committee / NBE reporting pack templates and period locking.
* Audit plan module (risk-based annual plan, budget vs. actual hours).
* Optional cron (external scheduler) for deadline reminder messages.
