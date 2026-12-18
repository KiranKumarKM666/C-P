# Teacher WhatsApp attendance — architecture and API contract

A teacher sends a structured message to the FacultyFlow WhatsApp number, gets a preview, replies `YES` (or `NO` to discard), and the attendance is written through FacultyFlow's existing attendance import commit. The backend is the source of truth for identity, authorization, rosters, attendance rules, duplicate protection and audit. n8n orchestrates and sends replies; it never touches the database.

## What already existed and was reused

| Need | Existing piece reused |
| --- | --- |
| Public Meta webhook, `X-Hub-Signature-256` check, GET handshake | `GET/POST /api/parent-notifications/meta` (Meta allows one callback URL per app, so the same endpoint now also accepts inbound `messages`) |
| Service-to-service auth for n8n | Header `X-FacultyFlow-Worker-Key`, constant-time compare (`same_secret`), same as the six parent workflows |
| Preview → commit with expiry and idempotency | `AttendanceImport` (30-minute preview) + `commit_attendance_import` (roster check, lock check, `AttendanceAuditLog`, `audit_events`, idempotency key) |
| Teacher ↔ class authorization | `_authorize_offering_actor` (offering owner, HOD, or active delegation) |
| Same-day edit rule (ADR C) | `_has_active_delegation`; past dates need HOD or a delegation |
| Optional AI | `services/ai.py` provider (`AI_PROVIDER`), behind `TEACHER_WHATSAPP_AI_FALLBACK` |

## What was added

- `app/services/teacher_whatsapp.py`: three tables, the deterministic parser, USN-suffix resolution, inbound ingestion and reply-receipt reconciliation.
  - `teacher_whatsapp_contacts`: maps a FacultyFlow account to one E.164 number, with an `active` flag.
  - `teacher_whatsapp_events`: one row per Meta message ID (`wamid`, unique), so a redelivery is a no-op. It is the durable queue n8n claims from.
  - `teacher_whatsapp_confirmations`: a pending preview, the HMAC of its 6-character code, and its status and expiry.
- `app/routers/teacher_whatsapp.py`: the admin and worker endpoints below.
- `alembic/versions/5c1e7a9f3b20_teacher_whatsapp.py`.
- `n8n/07`–`11`: five workflows.
- No frontend pages. Contacts are managed through the admin API.

## Data flow

```text
Teacher WhatsApp ──► Meta Cloud API ──HTTPS, signed──► POST /api/parent-notifications/meta
                                                        verify X-Hub-Signature-256 (raw body)
                                                        phone_number_id must match
                                                        sender must be an active teacher contact
                                                        insert once per wamid ─► teacher_whatsapp_events (queued)
                                                        after commit: POST $TEACHER_WHATSAPP_N8N_WAKE_URL (empty ping)
n8n 07 Router (webhook ping, or every 15 min) ──► POST /worker/claim ─► {event_id, claim_token, route, to}   (no message text)
      ├─ route=preview ─► 08 Parse & Validate ─► POST /worker/events/{id}/preview
      ├─ route=confirm|cancel ─► 09 Confirmation ─► POST /worker/events/{id}/confirm|cancel
      └─ route=help ─► POST /worker/events/{id}/help
                      every branch returns {event_id, claim_token, to, reply}
      └─► 10 Send Message ─► Meta Graph /messages (text) ─► POST /worker/events/{id}/outcome
Meta status webhooks (sent/delivered/read/failed) ─► same /meta endpoint ─► reply_status
11 Error handler ◄─ any failed execution (metadata only)
```

Why a ping plus a claim instead of pushing the message to n8n: the parent-notification workflows already use claim/lease. The ping carries nothing, so the n8n webhook needs no secret and a forged ping can only make n8n claim an empty queue. Messages stay in the database queue, so they survive n8n downtime; the 15-minute schedule picks up anything a missed ping left behind, and rate-limited replies when their backoff ends.

Why parsing lives in the backend: the rules (USN suffixes, sections, authorization, dates) need the database. Keeping one tested implementation avoids a second copy in n8n JavaScript. n8n never sees message text or student data: claim returns only the route and the reply address, and replies contain counts, not names.

## Message format (any simple style)

Parser: `backend/app/services/attendance_parser.py` (deterministic, no AI needed). It turns a message into one
block per section in the documented JSON shape (`intent`, `input_type`, `section`, `date`, `subject`, `session`,
`present`, `absent`, `late`, `remove`, `complete`, `uncertain`, `requires_clarification`, ...). The block is
stored in the preview payload (`payload.whatsapp.parsed`). AI only extracts; the backend validates and writes.

| Teachers can write | Example |
| --- | --- |
| Standard / short | `ATTENDANCE` + `Section: B`, or `B` then `P: 066, 067` / `A: 070` |
| Present- or absent-only | `B section` + `Present: 066, 067` (others stay unmarked) |
| Natural / casual | `Present students are 066, 067.` / `066 067 present` |
| Separators | commas, spaces, newlines, semicolons, `066-067-068`; `066-070` and `066 to 070` are refused as possible ranges |
| IDs | last 3 digits (`066`) or full USN (`3BR25AI066`), mixed allowed; typed numbers need 3 digits |
| Kannada-English | `hajar`/`bandidare` = present, `gairu hajar`/`bandilla` = absent, `mattu` = and, `indu` = today, `ninne` = yesterday, `baaki ella` = all remaining |
| Dates (Asia/Kolkata) | `today`, `yesterday`, `18/12/2026`, `18-12-2026`, `2026-12-18`, `18 Dec`, `18th December`; no date = today; `12/11` without a year is refused |
| Subject | `Subject: CS301` or the course name; optional when the teacher has one class in that section |
| Session | `FN`/`forenoon` -> period 1, `AN`/`afternoon` -> period 5, full day -> period 1; `Period: N` overrides (there is no session column) |
| Several sections | each `X section` starts a new block; one YES confirms all of them |
| All remaining | `All remaining enrolled students are present/absent` fills the rest of the roster (existing `complete_list_confirmed`) |
| Corrections | `Change 070 from ABSENT to PRESENT` (checked against the record), `Add 075 as PRESENT`, `Student 070 came late` (Late), `Remove 078`, `REPLACE ATTENDANCE` (removes unlisted records), `Cancel attendance for B section on 18/12/2026` |
| Query | `B section attendance today?` replies with the recorded counts |

Unclear input is never guessed: ranges, two statuses on one line, numbers without PRESENT/ABSENT, unknown or
ambiguous IDs, the same ID as present and absent, wrong "from" status, missing section, future dates and past
dates without HOD approval all come back as a list of questions, and nothing is saved. A message identical to
what is already recorded gets "already recorded" and no preview. Removing a record that already has correction
history is refused (the history is kept; the HOD corrects it in FacultyFlow).

Roster scope: students in FacultyFlow belong to a course (`students.course_id`), not to a section. If one course has several section offerings, they share that roster, which is the same behaviour as the web import.

## Photos of handwritten sheets

1. n8n claims the event (`route: "image"`, `media_id`), gets the media URL from Meta and downloads the bytes with its WhatsApp credential (the token never reaches FacultyFlow).
2. n8n posts the bytes unchanged to `/worker/events/{id}/image/upload?claim_token=...`.
3. FacultyFlow stores them byte-for-byte in `teacher_whatsapp_media` (sha256, mime, size), linked to the message; the preview payload keeps `original_image: {media_id, sha256, event_id}`. Nothing crops, rotates, resizes or re-encodes it.
4. The original bytes (base64 only for transport) go to the vision model of `AI_PROVIDER` (Gemini, OpenAI or Ollama). Handwritten 2-digit numbers are read as 3-digit roll numbers and shown back.
5. Any number the model marks uncertain stops the flow: the teacher gets what was read and is asked to type the corrected attendance. Otherwise the same validation and preview as typed text, always with YES required.

With `AI_PROVIDER=mock` (or `TEACHER_WHATSAPP_IMAGES=false`) the photo is stored and the teacher is asked to type instead.

## Confirmation

Teachers reply `YES`/`CONFIRM` or `NO`/`CANCEL`, or tap the Yes/No buttons (sent when the preview fits WhatsApp's 1024-character button message). The reply applies to that teacher's latest preview(s); a new preview cancels older ones still waiting. Previews expire after 30 minutes. Before writing, `confirm` re-checks the contact, the date rule, offering authorization and the session lock, then calls `commit_attendance_import` with idempotency key `wa-<preview_id>` (removals are made in the same transaction and audited as `attendance.whatsapp_remove`).

`TEACHER_WHATSAPP_REQUIRE_CONFIRMATION=false` commits straight after a valid preview, except photos, AI reads, corrections, removals and "all remaining", which always need YES.

## API contract (all under `/api/teacher-whatsapp`)

Admin endpoints take a HOD bearer token:

| Method | Path | Body | Result |
| --- | --- | --- | --- |
| GET | `/teachers` | none | `[{contact_id, user_id, phone, active}]` |
| PUT | `/teachers/{user_id}` | `{"phone": "+9198…"}` | link or relink a number and activate it (422 bad format, 409 number used by another account) |
| POST | `/teachers/{user_id}/deactivate` | none | stop accepting messages from that number |

Worker endpoints take the header `X-FacultyFlow-Worker-Key: $TEACHER_WHATSAPP_WORKER_KEY`. They return 401 with a wrong key and 503 when `TEACHER_WHATSAPP_ENABLED` is not `true`.

| Method | Path | Body | Result |
| --- | --- | --- | --- |
| POST | `/worker/claim` | none | `{"jobs": [{event_id, claim_token, route, to, media_id?}]}`; `route` is preview, confirm, cancel, help or image; up to 20 events, 5-minute lease |
| POST | `/worker/events/{id}/{preview\|confirm\|cancel\|help}` | `{"claim_token"}` | `{event_id, claim_token, to, reply, result, buttons}`; returns 409 if the action does not match the message or the claim is stale; a repeated call returns the stored reply |
| POST | `/worker/events/{id}/image/upload?claim_token=` | raw photo bytes | same as above; stores the original once, a retry returns the stored reply |
| POST | `/worker/events/{id}/outcome` | `{"claim_token", "outcome": "accepted\|rate_limited\|rejected\|unknown", "provider_id", "retry_after_seconds"}` | `{"recorded": bool}`; `rate_limited` requeues with backoff (max 5 attempts) |

`result` is one of `preview`, `invalid`, `unauthorized`, `duplicate`, `query`, `needs_verification`, `unsupported`, `unreadable`, `committed`, `commit_failed`, `cancelled`, `nothing_pending`, `expired` or `help`. Voice and audio messages are not supported and get the help reply.

## Security controls

- **Webhook:** HMAC-SHA256 over the raw body, constant-time compare, 1 MB body cap, JSON shape check, `phone_number_id` match, and `wamid` uniqueness for replay and redelivery.
- **Sender:** messages are accepted only from an active contact linked to a faculty or admin account. Unknown senders are recorded without content and get no reply. Authorization for the class is enforced in the backend on every preview and again at commit.
- **Rate limits:** 20 inbound messages per number per 10 minutes.
- **Worker:** separate secret from the parent worker, and claim tokens bind each call to one lease.
- **Privacy:** message text and reply are cleared once Meta accepts the reply. n8n execution data saving is off in every export. Logs contain paths and status codes only. The WhatsApp access token lives only in n8n's credential store.
- **Audit:** `attendance_import.whatsapp_preview`, `attendance_import.commit`, `attendance.whatsapp_commit` (with `reason=source=whatsapp`) and `attendance_import.whatsapp_cancel`, plus `AttendanceAuditLog` for any changed status.

## Side effect to know about

Committed absences go through the existing commit path, so if `PARENT_WHATSAPP_ENABLED=true` they queue guardian absence notices exactly like a web import does.
