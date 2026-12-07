# M4 WhatsApp concierge: run and test

Owner: Abdullah Iftikhar Abbasi. Other documents in this folder:
[requirements](requirements.md) (FR44.1 to FR44.16), [design](design.md) (tables, API,
sequences) and [evaluation](evaluation.md) (results and how to reproduce them).

## What it does

Clients write to the company's WhatsApp number in English, Urdu or Roman Urdu. The assistant:

- answers menu, price, terms and general questions only from the company's knowledge base;
- collects the event type, date, guest count, venue and dishes, and asks for whatever is missing;
- passes the chat to staff when the client asks for a person, complains, asks something the
  knowledge base does not cover, or has given all the event details (ready for a quotation).

It never confirms a booking, a date or a final price. Staff work in the **Inbox**; a manager can
turn a chat into an M1 inquiry booking with one dialog.

## 1. Run it in a GitHub Codespace

Open the codespace, then in the terminal:

```bash
git fetch origin claude/project-thread-gzkewr
git checkout claude/project-thread-gzkewr
docker compose down              # stop the old stack if it is running (keeps your data)
docker compose up --build        # first start after this change pulls the pgvector image
```

The database image changed from `postgres:16` to `pgvector/pgvector:pg16`, which is the same
PostgreSQL 16 with the vector extension added, so your existing data volume keeps working. The
backend runs `alembic upgrade heads`, which creates the M4 tables.

In a second terminal, load the demo data (skip `seed_demo` if you have already loaded it):

```bash
docker compose exec backend python -m scripts.seed_demo
docker compose exec backend python -m scripts.seed_concierge
```

`seed_concierge` adds a sample knowledge base (menus, packages, advance and cancellation terms,
FAQs) and three sample chats for Royal Caterers.

Open the app (port 5173), sign in as `owner@royal-demo.pk` / `Pulse@Demo2026`, and click
**WhatsApp Concierge** in the sidebar.

## 2. Try it without WhatsApp: the Simulator tab

Click the sample messages or type your own. Each client message shows the detected language,
the intent and its confidence, the details extracted and the knowledge-base entries used. Good
things to try:

| Message | What should happen |
|---|---|
| `gold package ka rate kya hai?` | Roman Urdu answer quoting Rs 3,100 per head, plus the quotation note |
| `ایڈوانس کتنا دینا ہوگا؟` | Urdu intro, then the 30% advance and cancellation terms |
| `Do you have sushi?` | Not in the knowledge base, so the chat is passed to staff |
| `meri behn ki shadi hai 20 January ko` then `400 mehman honge, Grand Marquee DHA mein` | Asks for the guest count, then summarises and hands over for a quotation |
| `manager se baat karni hai` | Hands over to staff |
| `STOP` | No more automatic replies to this number |

Then open the **Inbox**: chats waiting for staff are at the top. Reply, hand back to the
assistant, close, or use **Make booking…** to create an inquiry booking in Bookings & Events.

In the **Knowledge base** tab, add or edit entries and use **Test a question** to see which
passage would be used and its score.

## 3. Connect a real WhatsApp number (optional)

You need a Meta developer app with the WhatsApp product (the free test number works).

1. In the codespace **Ports** tab, set port **5173** to **Public**.
2. In PULSE, open **WhatsApp Concierge → WhatsApp** (owner only). Enter the **Phone number ID**,
   an **Access token** and the **App secret** from the Meta app, then click Save.
3. Copy the **Callback URL** and **Verify token** shown there into Meta: WhatsApp →
   Configuration → Webhook → Edit, then subscribe to the **messages** field.
4. Send a WhatsApp message to the test number from a phone added as a test recipient.

WhatsApp allows free-text replies only within 24 hours of the client's last message. Outside
that window a staff reply is stored, marked "Failed to send", and the reason is shown.

## 4. Optional: let Claude write the answers

By default the assistant quotes the best knowledge-base lines. To have Claude word the answer in
the client's language (still using only the retrieved passages), set these on the backend, in
`backend/.env` or under `environment:` in `docker-compose.yml`:

```bash
CONCIERGE_LLM=claude
ANTHROPIC_API_KEY=...        # or run `ant auth login` where the backend runs
# CONCIERGE_LLM_MODEL=claude-opus-5-5   (default)
```

If the key is missing or the call fails or times out (8 s), the assistant falls back to the
quoted answer, so the chat never breaks.

## 5. Tests and evaluation

```bash
# all backend tests (needs the database running)
docker compose exec backend pytest
# only M4
docker compose exec backend pytest tests/test_concierge.py -v
# retrain the intent model and print every evaluation number
docker compose exec backend python -m app.modules.concierge.ai.train
```

Without Docker (see the main README for the setup):

```bash
cd backend
alembic upgrade heads
python -m scripts.seed_concierge
pytest tests/test_concierge.py
```

A local PostgreSQL needs the pgvector extension, for example the `postgresql-16-pgvector`
package on Ubuntu, or the Windows installer from the pgvector project.

## Settings reference

| Variable | Default | Meaning |
|---|---|---|
| `CONCIERGE_LLM` | `off` | `claude` lets Claude write answers from the retrieved passages |
| `CONCIERGE_LLM_MODEL` | `claude-opus-5-5` | Claude model used when switched on |
| `CONCIERGE_LLM_TIMEOUT` | `8` | Seconds before falling back to the quoted answer |
| `ANTHROPIC_API_KEY` | empty | Anthropic key (optional if `ant auth login` was used) |
| `CONCIERGE_MIN_SIMILARITY` | `0.30` | Minimum passage score to answer instead of handing over |
| `CONCIERGE_MIN_INTENT_CONFIDENCE` | `0.40` | Below this the message counts as unclear |
| `WHATSAPP_GRAPH_URL` | `https://graph.facebook.com/v26.0` | Cloud API base address |
| `WHATSAPP_SEND` | `true` | `false` stores replies without sending them |
