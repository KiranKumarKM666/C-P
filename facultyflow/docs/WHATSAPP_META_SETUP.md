# Meta WhatsApp Cloud API setup (owner guide)

Enter every secret only in your hosting provider's secret manager (Railway/Render variables) or in n8n's credential store. Never put one in chat, source code, workflow JSON or screenshots. Keep the Meta app in **Development** mode until the whole test flow below works.

FacultyFlow uses one Meta app and one WhatsApp number for both parent notifications and teacher attendance, so the webhook and its secrets are shared.

| FacultyFlow variable | What it is | Where it comes from |
| --- | --- | --- |
| `PARENT_WHATSAPP_APP_SECRET` | Meta **App Secret**; verifies `X-Hub-Signature-256` | App dashboard → App settings → Basic |
| `PARENT_WHATSAPP_VERIFY_TOKEN` | A random string **you invent** for the webhook handshake; it is not a Meta token | e.g. `python -c "import secrets;print(secrets.token_urlsafe(32))"` |
| `PARENT_WHATSAPP_PHONE_NUMBER_ID` | ID of the sending number (not the phone number itself) | WhatsApp → API Setup |
| `TEACHER_WHATSAPP_WORKER_KEY` | Secret n8n sends to FacultyFlow | generate as above; different from `PARENT_WHATSAPP_WORKER_KEY` |
| WhatsApp access token | Bearer token for the Graph API | stored **only** in n8n as the `Meta Cloud API bearer header` credential |

## 1. App and WhatsApp Business Account

1. In Meta for Developers, create a **Business** type app (or reuse the one the parent workflows use) and add the **WhatsApp** product.
2. Select or create the WhatsApp Business Account (WABA) that will own the number.

## 2. Test number and test recipients

1. WhatsApp → **API Setup** gives you a free test number and its **Phone number ID**.
2. Add up to five recipient numbers you control (the test teachers' phones) and verify each with the code Meta sends. The test number can only message these.
3. In FacultyFlow, link each test teacher as HOD: `PUT /api/teacher-whatsapp/teachers/{user_id}` with `{"phone": "+<country><number>"}`.

## 3. Temporary token for first tests

API Setup shows a temporary access token that expires after about 24 hours. Put it in n8n only: **Credentials → New → Header Auth**, name `Meta Cloud API bearer header`, header `Authorization`, value `Bearer <token>`.

## 4. Webhook

1. Deploy FacultyFlow over HTTPS ([RAILWAY_DEPLOYMENT.md](RAILWAY_DEPLOYMENT.md)). Meta cannot call `localhost`; for local testing use an HTTPS tunnel to port 8000 and treat that URL as temporary.
2. Set `PARENT_WHATSAPP_VERIFY_TOKEN`, `PARENT_WHATSAPP_APP_SECRET` and `PARENT_WHATSAPP_PHONE_NUMBER_ID` in the host's secret manager, then redeploy.
3. WhatsApp → **Configuration → Webhook**:
   - Callback URL: `https://YOUR-FACULTYFLOW-HOST/api/parent-notifications/meta`
   - Verify token: the same value as `PARENT_WHATSAPP_VERIFY_TOKEN`
   - Click **Verify and save**. FacultyFlow answers the challenge only if the token matches.
4. Under webhook fields, **subscribe to `messages`**. That one field carries both inbound teacher messages and `sent`/`delivered`/`read`/`failed` statuses.

## 5. Enable and test (Development mode)

1. Set `TEACHER_WHATSAPP_ENABLED=true` and `TEACHER_WHATSAPP_WORKER_KEY` on the host. Leave `PARENT_WHATSAPP_ENABLED=false` unless you are also testing parent messages.
2. Import and configure the n8n workflows (`facultyflow/n8n/README.md`, "Teacher attendance workflows") and publish **07 Router** only.
3. From a verified test phone, send the format in the [architecture doc](WHATSAPP_N8N_ARCHITECTURE.md#message-format). You should get a preview within about 15 seconds. Reply `YES` and check the record in FacultyFlow → Attendance.

Teacher replies are free-form text inside the 24-hour customer-service window that the teacher's own message opens, so **no template is needed** for this flow. If you later add business-initiated teacher messages (reminders, for example), create and get approval for a utility template first.

## 6. Production

1. Add a real business phone number to the WABA and complete **business verification** in Business Manager.
2. Create a **system user** in Business Settings, assign it the app and WABA with `whatsapp_business_messaging` and `whatsapp_business_management` permissions, and generate a **permanent token**. Replace the temporary token in the n8n credential.
3. Point `PARENT_WHATSAPP_PHONE_NUMBER_ID` and the n8n **Send WhatsApp text** node URL at the production number ID.
4. Switch the app to **Live** mode only after the test checklist in [WHATSAPP_OPERATIONS.md](WHATSAPP_OPERATIONS.md) passes.
5. Meta charges per conversation or message category, and service replies inside the 24-hour window are typically free. Check the current WhatsApp pricing page for your country before going live.
