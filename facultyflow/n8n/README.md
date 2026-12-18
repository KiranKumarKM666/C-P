# FacultyFlow parent WhatsApp rollout

This integration targets FacultyFlow commit `8151a0fbeb7e10707b29f109a8630d5361c969c0`. It adds three tables to the existing PostgreSQL schema and uses FacultyFlow's existing authentication, course ownership checks, attendance policy, mark records, and intervention records. The existing `guardian_links` table is reused. Existing guardian data and historical attendance, marks, and interventions are preserved. Historical events are not backfilled. The first scheduled low-attendance evaluation considers existing attendance.

## Configure Railway

Deploy the source changes through the existing Railway build. The entrypoint applies Alembic and initializes metadata on a fresh database, consistent with the existing project. Start with messaging disabled. Use the real production authentication configuration and ensure that seeded or default privileged credentials are disabled or rotated before enabling the integration.

| Variable | Value |
| --- | --- |
| `PARENT_WHATSAPP_ENABLED` | `false` during setup. Change to `true` to collect and dispatch. |
| `PARENT_WHATSAPP_WORKER_KEY` | High-entropy secret, unique to this integration. |
| `PARENT_WHATSAPP_APP_SECRET` | Meta app secret used to validate the raw request signature. |
| `PARENT_WHATSAPP_VERIFY_TOKEN` | Independent random webhook handshake secret. |
| `PARENT_WHATSAPP_PHONE_NUMBER_ID` | Meta sending phone number ID. |
| `PARENT_WHATSAPP_TIMEZONE` | Defaults to `Asia/Kolkata`. Used for quiet hours and attendance dates. |
| `PARENT_WHATSAPP_TEMPLATE_LANGUAGE` | Defaults to `en_US`. Match the approved Meta template language. |
| `PARENT_WHATSAPP_NOTIFY_MARKS` | `false` by default. Set `true` to queue optional published-assessment and saved-matrix updates. |
| `PARENT_ATTENDANCE_THRESHOLD` | Defaults to `75`. Alerts apply below this percentage. |
| `PARENT_ATTENDANCE_REMINDER_DAYS` | Defaults to `7`. Accepts an integer from 1 to 365. |

In Meta, configure `https://YOUR-FACULTYFLOW-HOST/api/parent-notifications/meta` as the HTTPS callback URL. Use the verification token above and subscribe to the `messages` field so sent, delivered, read and failed receipts reach FacultyFlow.

## Prepare approved Meta utility templates

Create or map approved positional **body-only** templates. Use the following parameter order when submitting templates for review. Configure the actual approved template name in each corresponding Railway variable.

| Variable | Body wording to adapt for approval |
| --- | --- |
| `PARENT_TEMPLATE_ABSENCE` | FacultyFlow attendance notice. {{1}} was marked absent for {{2}} on {{3}}, period {{4}}. Please contact the course faculty with questions. |
| `PARENT_TEMPLATE_LOW_ATTENDANCE` | FacultyFlow attendance notice for {{1}} in {{2}}. Recorded attendance is {{3}}. The required minimum is {{4}}. Please contact the course faculty to discuss support. |
| `PARENT_TEMPLATE_MARKS_REPORT` | FacultyFlow marks report for {{1}} (USN {{2}}), {{3}}. Part {{4}}. Recorded assessments: {{5}}. Overall total: {{6}}. Please contact the course faculty with questions. |
| `PARENT_TEMPLATE_PERFORMANCE` | FacultyFlow academic update for {{1}} in {{2}}. Academic marks have been updated. Please contact the course faculty for details. |
| `PARENT_TEMPLATE_INTERVENTION` | FacultyFlow support update for {{1}} in {{2}}. Course faculty would like to discuss academic support. Please contact the course faculty to arrange a conversation. |
| `PARENT_TEMPLATE_PROGRESS` | FacultyFlow progress report for {{1}} (USN {{2}}), {{3}}. Part {{4}}. Recorded assessments: {{5}}. Overall marks and attendance: {{6}}. Please contact the course faculty with questions. |

Individual marks reports include published assessment records and legacy matrix results, with matching published assessment names taking precedence over their matrix copies. Exempt rows remain visible and are excluded from the raw aggregate. Recorded absences and non-submissions contribute to maximum marks with zero earned in the raw aggregate. The aggregate is an unweighted total. Intervention details stay in FacultyFlow.

## Import all six n8n workflows

1. Import the six JSON files from this directory using n8n's workflow import. Each export is inactive. The common delivery pipeline is implemented in the FacultyFlow worker endpoints so each JSON can be imported independently.
2. Create two HTTP Header Auth credentials in n8n. Set `FacultyFlow worker header` to header name `X-FacultyFlow-Worker-Key` and value from Railway. Set `Meta Cloud API bearer header` to `Authorization` and value `Bearer YOUR_SERVER_SIDE_META_ACCESS_TOKEN`. Assign the credentials to the matching nodes after import.
3. Replace `https://facultyflow.example.invalid` in FacultyFlow HTTP nodes. Replace the Graph API version placeholder and sender ID in every **Send Meta template** node using your supported Graph version and the sending number ID above.
4. Keep execution-data saving disabled. Limit access to the workflows, execution logs and n8n credentials because job items contain phone numbers and report text. Use only synthetic academic records and Meta's test environment or an approved school-controlled test recipient during staging verification.
5. In FacultyFlow, open **Governance → Parent WhatsApp**. An administrator verifies each guardian number and records WhatsApp consent. Use international format with `+` and country code. Registering a second number adds a second guardian. To replace a number, revoke the old consent and register the new number. Use the separate marks permission only where consent covers that disclosure. Older guardian links require admin confirmation before live use.
6. Enable Railway messaging in staging. Test one case in each workflow and confirm the delivery status progresses from queued to accepted to delivered or read as applicable. Test revoked consent, a corrected absence, and an unauthorized request. Then configure the production credentials and publish the workflows. Align the workflow timezone and the daily attendance scan time with the institution.

## Operation

- Attendance saves, imports and corrections create absence events from committed records. A student, course, date, period and recipient number identify a unique absence. A correction to present before claim suppresses the pending absence.
- Low attendance is evaluated daily at 08:00 by default. It uses FacultyFlow policy for late arrival, on-duty, excused, cancelled and lab records. With multiple offerings attached to the same course, notification attendance calculations use the newest offering's policy because attendance rows reference courses. A recorded recovery resets the reminder cycle.
- The **Parent WhatsApp** tab allows faculty to queue an individual marks report, a recorded absence, a low-attendance warning or a progress report using FacultyFlow data. A course access check runs server-side on every request. The latest 100 delivery records appear in the tab. The history API accepts `before=<id>` for earlier rows.
- Each worker claims up to 25 due jobs per minute using PostgreSQL row locks and `SKIP LOCKED`. Consent and quiet hours are checked at claim time. Missing template configuration defers a job. A queued job older than 48 hours is skipped at claim time. Revocation stops future claims, including queued reports, but cannot recall a delivery already handed to the worker or accepted by Meta.
- A confirmed HTTP 429 rejection backs off, using `Retry-After` if available, and stops after five attempts. Other definitive HTTP 4xx responses are recorded as failures. An ambiguous response, timeout or expired claim is recorded as unknown. A later signed receipt can reconcile it. Review unknown deliveries with the provider before requesting another report to avoid duplicate messages.
- The signed Meta webhook advances delivery state in order and can recover an acceptance that the worker did not post back. Receipt authentication uses the request bytes, the configured sender identity and the recipient fingerprint. Delivery history stores state and timestamps for course staff. Payload parameters are cleared when the job leaves the queue for a terminal or provider-accepted state.
- To pause outbound delivery while continuing to accumulate events, unpublish the n8n workflows. To stop collecting new events as well, set `PARENT_WHATSAPP_ENABLED=false`. Configure backups and data retention using the institution's existing PostgreSQL processes.

## Faculty API

Existing FacultyFlow bearer tokens are required on course and guardian endpoints. `POST /api/parent-notifications/courses/{course_id}/marks-report` accepts `student_id`, `action: "marks_report"` and a caller-generated `request_key`. The `/request` endpoint on the same course path supports `absence`, `low_attendance`, `marks_report` and `progress`. For absence, optionally pass `class_date` (ISO date) and `period` to select the recorded event. Reuse the request key when retrying the same request. A `202` response returns a queue count.

Guardian registration is an admin-only `PUT /api/parent-notifications/students/{student_id}/guardians`. It requires `guardian_name`, `phone`, `consent_reference` and optional `allow_marks`, `quiet_hours_start` and `quiet_hours_end`. Supplying matching quiet-hour start and end values disables quiet-hour delay for that contact. Use `POST /api/parent-notifications/guardians/{link_id}/revoke` to withdraw recorded consent.

References: [n8n workflow scheduling](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.scheduletrigger/) · [Meta WhatsApp Cloud API examples](https://github.com/fbsamples/whatsapp-api-examples).

## Teacher attendance workflows (07–11)

Teachers send attendance over WhatsApp; FacultyFlow previews it and records it after the teacher replies `YES`. Design, message format and API: [../docs/WHATSAPP_N8N_ARCHITECTURE.md](../docs/WHATSAPP_N8N_ARCHITECTURE.md). Meta setup: [../docs/WHATSAPP_META_SETUP.md](../docs/WHATSAPP_META_SETUP.md). Operations and test checklist: [../docs/WHATSAPP_OPERATIONS.md](../docs/WHATSAPP_OPERATIONS.md).

| File | Workflow | Role |
| --- | --- | --- |
| `07-teacher-whatsapp-inbound-router.json` | FacultyFlow - WhatsApp Inbound Router | Runs instantly when FacultyFlow pings its webhook (plus a 15-minute safety schedule), claims queued teacher messages and routes each by `route` |
| `08-teacher-parse-validate-attendance.json` | FacultyFlow - Parse and Validate Attendance | Sub-workflow: asks FacultyFlow for the preview (parsing, USN matching and authorization run in the backend); photos are downloaded from Meta and uploaded unchanged |
| `09-teacher-attendance-confirmation.json` | FacultyFlow - Attendance Confirmation | Sub-workflow: `YES`/`NO` through FacultyFlow |
| `10-teacher-whatsapp-send-message.json` | FacultyFlow - WhatsApp Send Message | Sub-workflow: sends the reply via the Graph API (previews get Yes/No buttons) and records the outcome |
| `11-teacher-error-operations-handler.json` | FacultyFlow - Error and Operations Handler | Error workflow: posts safe failure metadata to an operator webhook |

Setup:

1. Import 08, 09, 10 and 11 first, then 07. All exports are inactive and have execution saving off.
2. Create an HTTP Header Auth credential `FacultyFlow teacher worker header` with header `X-FacultyFlow-Worker-Key` and the value of `TEACHER_WHATSAPP_WORKER_KEY`. This is a separate secret from the parent worker key. Create (or reuse) a **WhatsApp API** credential named `WhatsApp account` with a Meta system-user access token, and select it in **Send WhatsApp text**, **Get photo link from Meta** and **Download original photo**.
3. Replace `https://YOUR-FACULTYFLOW-HOST` in every FacultyFlow node. In 10, replace `YOUR_PHONE_NUMBER_ID` with the sending number's Phone Number ID (Graph API `v23.0` is preset).
4. In 07, replace the webhook path `REPLACE-WITH-A-LONG-RANDOM-PATH` with a long random string (for example `python -c "import uuid;print(uuid.uuid4().hex)"`). After publishing, set the backend variable `TEACHER_WHATSAPP_N8N_WAKE_URL` to the node's **Production URL**. The ping carries no data; claiming still needs the worker key.
5. In 07, open **Parse and validate attendance**, **Confirm or cancel** and **Send reply** and select the imported 08, 09 and 10 workflows; the exported IDs are placeholders. In 11, replace the operator webhook URL with your Slack/Teams/incoming-webhook URL.
6. In the settings of 07–10, set **Error workflow** to 11 (publish 11 first; n8n refuses an unpublished error workflow).
7. Publish 08, 09 and 10, then 07. n8n refuses to publish a workflow that calls an unpublished sub-workflow. Test with Meta's test number and verified test recipients before production.

Retries: FacultyFlow calls retry up to 3 times, which is safe because the backend returns the stored reply for a repeated call. The Graph send is not retried automatically, to avoid duplicate WhatsApp messages. A 429 is requeued by FacultyFlow with backoff, and a timeout is recorded as `unknown` and reconciled by Meta's signed status webhook.
