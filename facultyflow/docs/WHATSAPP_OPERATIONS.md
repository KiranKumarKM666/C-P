# Teacher WhatsApp attendance — operations

## Switches

| Goal | Action |
| --- | --- |
| Pause replies, keep collecting messages | Unpublish n8n **07 Router**; messages stay queued in `teacher_whatsapp_events` |
| Stop accepting teacher messages | `TEACHER_WHATSAPP_ENABLED=false` (inbound teacher messages are dropped; parent receipts keep working) |
| Block one teacher's phone | `POST /api/teacher-whatsapp/teachers/{user_id}/deactivate` |
| Commit without YES | `TEACHER_WHATSAPP_REQUIRE_CONFIRMATION=false` (institution decision; AI-read messages still need YES) |
| AI for free-text messages | `TEACHER_WHATSAPP_AI_FALLBACK=true` and a non-mock `AI_PROVIDER`. This sends section, subject, date and the 3-digit IDs (no names) to that provider. `ollama` keeps it on your own server. |

## Event lifecycle (`teacher_whatsapp_events.status`)

`queued` → `processing` (5-minute lease) → `replied` | `failed` | `unknown`, or `ignored` (unknown or inactive sender) | `rate_limited` (more than 20 messages in 10 minutes).

- If n8n dies mid-way, the lease expires and the next claim retries. The backend returns the stored reply, so nothing is previewed or committed twice. After 5 attempts the event becomes `failed`.
- If Meta returns 429, the event is requeued with backoff (30 s, 60 s, 120 s and so on, or Meta's `Retry-After`).
- `unknown` means the send result was ambiguous (timeout). Check `reply_status`: a later signed Meta receipt fills it in. Do not resend by hand; the teacher can message again.
- Message text and reply are wiped once the reply is accepted, failed or unknown. `result`, `preview_id` and the delivery status remain for audit.

Useful queries:

```sql
-- stuck or failed in the last day
SELECT event_id, status, result, attempts, reply_status, received_at
FROM teacher_whatsapp_events WHERE status IN ('failed','unknown','processing') AND received_at > now() - interval '1 day';

-- WhatsApp commits with actor
SELECT a.created_at, u.name, a.entity_id AS preview_id, a.new_value
FROM audit_events a JOIN users u ON u.user_id = a.actor_id WHERE a.action = 'attendance.whatsapp_commit' ORDER BY 1 DESC;
```

## Errors

Workflow **11** receives any failed execution in 07–10 (set it as each workflow's *Error workflow*). It posts the workflow name, failing node, execution ID and URL, and a truncated error message with long digit runs redacted, to the operator webhook you configure. It never forwards item data. Teachers never see internal errors: the backend returns plain-language replies, and failed executions produce no reply.

## Data retention

- n8n: all five exports have execution saving off. Keep it off, and restrict who can open the n8n instance and its credentials.
- FacultyFlow: event rows hold only a hash of the phone number. Purge old rows on your usual schedule, for example `DELETE FROM teacher_whatsapp_events WHERE received_at < now() - interval '180 days'`. Attendance and audit tables follow your existing retention policy.

## Backups and upgrades

- n8n: back up the n8n database and keep `N8N_ENCRYPTION_KEY` stable and stored separately. Without it, saved credentials cannot be decrypted. Re-export workflows after edits and commit them here.
- FacultyFlow: migrations run on deploy (`entrypoint.py` → `alembic upgrade head`). Revision `5c1e7a9f3b20` adds the three teacher tables.

## Manual test checklist (Development mode, test numbers only)

1. Link a test teacher's number, send a valid message, and confirm the preview counts match and no attendance row appears yet.
2. Send a message with `099`, `6` and a duplicated ID, and confirm each is listed and nothing is written.
3. Send `YES`, check the rows in FacultyFlow and confirm the receipt shows a reference.
4. Send `YES` again and confirm the reply says there is nothing waiting and no rows change.
5. Send a new preview, then `NO`, and confirm nothing is written.
6. Send from a second, unlinked test phone and confirm there is no reply and an `ignored` event.
7. Send a photo and confirm you get the help reply.
8. Wait 30 minutes after a preview, then confirm, and check you get the expiry reply.
9. Stop n8n, send a message, start n8n, and confirm the reply arrives (queued, not lost).
10. Check `reply_status` reaches `delivered` or `read`, and that n8n has no saved executions containing message data.

## Demo (about 5 minutes, test number only)

1. Log in to the dashboard as HOD and open the class you will use; note two or three roll numbers (last 3 digits of the USN).
2. From a linked teacher phone (a verified Meta test recipient), send to the business number:
   ```text
   ATTENDANCE
   Section: A
   Date: today
   Subject: <course code>
   PRESENT: 001, 002
   ABSENT: 003
   ```
3. Within seconds the phone gets the **ATTENDANCE SUMMARY** with Yes/No buttons. Show that nothing is saved yet.
4. Tap **Yes** (or reply `YES`). The phone gets "Attendance recorded"; refresh the dashboard's attendance page to show the new records with source WhatsApp.
5. Optional: send `Change 003 from ABSENT to PRESENT` and confirm, to show a correction, or send an unknown number such as `999` to show the validation reply.
