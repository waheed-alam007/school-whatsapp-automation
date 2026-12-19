# Manual WhatsApp Cloud API test

This note is the local path for connecting a Meta test number, exposing the API through a tunnel, and sending one message. Automated tests use the fake provider and never call Meta.

## 1. Create a Meta app and test number

1. Open [Meta for Developers](https://developers.facebook.com/) and create a Business-type app.
2. Add the WhatsApp product.
3. On **WhatsApp → API Setup**, copy:
   - Temporary access token
   - Phone number ID
   - WhatsApp Business Account ID
   - Test recipient number (add your own phone as a recipient)
4. On **App settings → Basic**, copy the App Secret.
5. Choose a verify token of your own, for example a long random string.

Keep the access token and app secret out of git, logs, and screenshots.

## 2. Point the school row at the test number

Start PostgreSQL, Redis, and the API. Apply migrations. Insert one school, then seed templates.

```powershell
cd apps/api
$env:DATABASE_URL="postgresql+psycopg://school:school@localhost:5433/schoolsystem"
alembic upgrade head
```

Insert a school (replace the WhatsApp values):

```sql
INSERT INTO schools (
  id, name, slug, timezone,
  whatsapp_phone_number_id, whatsapp_business_account_id, whatsapp_access_token,
  status, created_at, updated_at
) VALUES (
  gen_random_uuid(),
  'Demo School',
  'demo',
  'Asia/Karachi',
  'PHONE_NUMBER_ID',
  'WABA_ID',
  'ACCESS_TOKEN',
  'active',
  now(),
  now()
);
```

Seed approved templates:

```powershell
python -m app.cli seed-templates --school-slug demo
```

Set the API environment so it talks to Meta:

```powershell
$env:WHATSAPP_PROVIDER="whatsapp"
$env:WHATSAPP_VERIFY_TOKEN="YOUR_VERIFY_TOKEN"
$env:WHATSAPP_APP_SECRET="YOUR_APP_SECRET"
```

Restart the API, Celery worker, and Beat after changing those variables.

## 3. Expose the local API through a tunnel

Meta must reach `POST /webhooks/whatsapp` on a public HTTPS URL. From the machine that runs the API on port 8000:

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

or:

```powershell
ngrok http 8000
```

Copy the HTTPS origin, for example `https://example.trycloudflare.com`.

## 4. Subscribe the webhook

In the Meta app, open **WhatsApp → Configuration**:

1. Callback URL: `https://<tunnel-host>/webhooks/whatsapp`
2. Verify token: the same value as `WHATSAPP_VERIFY_TOKEN`
3. Subscribe to the `messages` field

Meta sends `GET /webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=...&hub.challenge=...`. The API returns the challenge only when the verify token matches.

## 5. Open the 24-hour window

From the recipient phone, send any WhatsApp message to the Meta test number. The webhook stores the event as `pending`. The worker writes `inbound_messages`, sets `wa_contacts.last_inbound_at`, and records first-message opt-in.

Confirm the API log shows a 200 for the webhook and does not print the message body or tokens.

## 6. Send one message

With the window open, enqueue one session message. From `apps/api`:

```powershell
python - <<'PY'
import uuid
from sqlalchemy import select
from app.core.db import SessionLocal
from app.models.school import School
from app.modules.messaging.schemas import EnqueueCommand
from app.modules.messaging.service import enqueue

session = SessionLocal()
school = session.scalar(select(School).where(School.slug == "demo"))
enqueue(
    session,
    EnqueueCommand(
        school_id=school.id,
        idempotency_key=f"manual:{uuid.uuid4()}",
        source_module="messaging",
        source_id=uuid.uuid4(),
        to_e164="+RECIPIENT_E164",
        intent="notice",
        body="School system test message",
    ),
)
print("queued")
PY
```

On Windows PowerShell, put the script in a file and run `python .\send_one.py` instead of the heredoc.

The worker calls the Cloud API with `biz_opaque_callback_data` set to the outbound id. The recipient should receive **School system test message**. A later status webhook moves the outbound row from `sent` to `delivered` and `read`.

If the send happens more than 24 hours after the last inbound message, messaging uses the approved `notice_v1` template instead of session text.

## 7. What to check

- `GET /webhooks/whatsapp` with the wrong verify token returns 403
- `POST /webhooks/whatsapp` with a bad `X-Hub-Signature-256` returns 401 and inserts nothing
- A Meta retry of the same payload returns 200 and does not insert a second `webhook_events` row
- `outbound_messages.provider_message_id` is filled after a successful send or a status callback
- Application logs contain ids and status, not the message body or access token
