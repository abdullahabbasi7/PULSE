# M4 concierge: design

This file holds the M4 parts of the Software Design Specification: architecture, data model,
API, the main sequences and the design decisions. The requirements are in `requirements.md` and
the results in `evaluation.md`.

## 1. Where M4 sits

```
Client's WhatsApp ──► Meta WhatsApp Cloud API ──► POST /api/v1/concierge/webhook/{key}
                                                        │  signature check (app secret)
                                                        ▼
                                         concierge_find_webhook(key)  (SECURITY DEFINER)
                                                        │  → company_id, set for the transaction (RLS)
                                                        ▼
            ┌──────────────────────── service.handle_incoming ────────────────────────┐
            │ store message → if assistant in charge: responder.respond()            │
            │   language.detect_language   intents.IntentClassifier                  │
            │   bookings.ai.InquiryReader (M1)  ── event details                     │
            │   service.search (pgvector) → retrieval.rerank → answer / handoff      │
            │   llm.write_answer (Claude, optional)                                  │
            │ store reply → whatsapp.send_text (Graph API)                           │
            └─────────────────────────────────────────────────────────────────────────┘
Staff (React) ──► /api/v1/concierge/...  inbox, reply, knowledge base, simulator, settings
                  └─► M1: POST /conversations/{id}/booking creates an inquiry booking
```

Code layout:

| Path | Contents |
|---|---|
| `backend/app/modules/concierge/routes.py` | REST API and the public webhook |
| `backend/app/modules/concierge/service.py` | Database work: indexing, search, message handling, staff replies, booking from chat |
| `backend/app/modules/concierge/whatsapp.py` | Signature check, payload reading, sending |
| `backend/app/modules/concierge/ai/language.py` | Language detection, concept dictionary |
| `backend/app/modules/concierge/ai/intents.py`, `intent_data.py`, `train.py` | Intent classifier, its training data and the evaluation |
| `backend/app/modules/concierge/ai/retrieval.py` | Passage splitting, vectors, re-ranking |
| `backend/app/modules/concierge/ai/responder.py` | The decision for one message |
| `backend/app/modules/concierge/ai/replies.py` | Fixed reply texts in three languages |
| `backend/app/modules/concierge/ai/llm.py` | Optional Claude answer writer |
| `backend/migrations/versions/0009_concierge.py` | Tables, indexes, RLS policies, webhook lookup function |
| `frontend/src/modules/concierge/` | Inbox, Simulator, Knowledge base and WhatsApp settings tabs |

## 2. Data model

Every table is a tenant table: `company_id`, an index on it, row-level security, and the
`company_isolation` policy. Links between tenant tables use composite keys `(id, company_id)`,
so a row can never point at another company's row.

**concierge_settings** (one row per company)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| company_id | uuid, unique | |
| enabled | boolean | accept messages from WhatsApp |
| auto_reply | boolean | off = every message waits for staff (FR44.15) |
| webhook_key | text, unique | secret part of the webhook address |
| verify_token | text | Meta's webhook verification |
| phone_number_id | text, unique when set | WhatsApp Business phone number ID |
| display_phone | text | |
| access_token, app_secret | text | write-only through the API |
| welcome_note | text | extra line after the greeting |
| created_at, updated_at | timestamptz | |

**kb_entries**: id, company_id, kind (`menu`, `package`, `terms`, `faq`, `other`), title, body,
is_active, created_by → users, created_at, updated_at.

**kb_passages**: id, company_id, entry_id → kb_entries (cascade), position, text,
`embedding vector(1024)`, created_at. HNSW index with `vector_cosine_ops`.

**conversations**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| channel | text | `whatsapp` or `simulator` |
| client_phone | text | international format; unique per company and channel |
| client_name | text | WhatsApp profile name or client record |
| client_id | uuid → clients | matched on the mobile number |
| status | text | `bot`, `waiting`, `staff`, `closed` |
| handoff_reason | text | why the chat was passed to staff |
| assigned_to | uuid → users | staff member who took it over |
| language | text | last detected language |
| details | jsonb | event details collected so far |
| opted_out | boolean | client sent STOP |
| unread | integer | client messages not yet read by staff |
| booking_id | uuid → bookings | booking made from this chat |
| last_message_at, last_client_message_at, created_at | timestamptz | |

**conversation_messages**: id, company_id, conversation_id → conversations (cascade), direction
(`in`/`out`), sender (`client`/`assistant`/`staff`), staff_id → users, text, language, intent,
intent_confidence, analysis (jsonb: alternatives, extracted details, sources used, how it was
answered, handoff), wa_message_id (unique per company, used to drop duplicates), delivery
(`received`, `sent`, `failed`, `simulated`, `not_sent`), delivery_error, created_at.

**concierge_find_webhook(key)** is a SECURITY DEFINER function. It returns the company, verify
token, app secret, phone number ID and switches for the one settings row whose webhook key
matches, and only when the company is approved (`status = 'active'`).

## 3. Conversation states

```
            new message                     handoff (person, complaint, unknown,
   (new) ───────────────► bot ──────────────unclear, lead ready, media, auto-reply off)──► waiting
                           ▲  ▲                                                          │
            hand back      │  │ new client message                staff reply / take over │
   staff ──────────────────┘  └──────────── closed ◄── close ── staff ◄──────────────────┘
```

The assistant replies only in the `bot` state. A new client message on a closed chat reopens it
as `bot`.

## 4. API

All paths start with `/api/v1/concierge`. Roles: O owner, M manager, S staff.

| Method and path | Roles | Purpose |
|---|---|---|
| GET `/settings` | O M | WhatsApp settings (tokens shown only as set or not set) |
| PUT `/settings` | O | Save number, tokens, switches |
| POST `/settings/rotate-key` | O | New webhook address and verify token |
| GET `/knowledge` | O M S | Entries with passage counts |
| POST `/knowledge` | O M | Add an entry (indexed at once) |
| PATCH `/knowledge/{id}` | O M | Edit or switch off (re-indexed) |
| DELETE `/knowledge/{id}` | O M | Delete an entry and its passages |
| POST `/knowledge/search` | O M S | Show the passages and scores for a test question |
| GET `/conversations?status=&q=` | O M S | Inbox list with last message |
| GET `/conversations/summary` | O M S | Counts per status, unread total |
| GET `/conversations/{id}` | O M S | Full chat with AI annotations (marks it read) |
| POST `/conversations/{id}/reply` | O M S | Staff reply (takes the chat over) |
| POST `/conversations/{id}/take` | O M S | Take over without replying |
| POST `/conversations/{id}/release` | O M S | Hand back to the assistant |
| POST `/conversations/{id}/close` | O M S | Close |
| DELETE `/conversations/{id}` | O | Delete the chat and its messages |
| POST `/conversations/{id}/booking` | O M | Make an M1 inquiry booking from reviewed details |
| POST `/simulate` | O M S | Send a message as a test client |
| GET `/metrics` | O M S | Model evaluation results |
| GET `/webhook/{key}` | public | Meta's verification handshake |
| POST `/webhook/{key}` | public, signed | Incoming WhatsApp messages |

## 5. Main sequences

**A client asks a price question**

1. WhatsApp posts the message to `/webhook/{key}` with an `X-Hub-Signature-256` header.
2. The API looks up the key, checks the signature with the company's app secret and sets the company for the transaction.
3. The conversation for the client's number is found or created. The message is stored, and if WhatsApp delivered the same message ID before, nothing more happens.
4. The responder detects Roman Urdu, classifies `ask_price` (0.99), searches the knowledge base, re-ranks, and finds the packages passage (score above 0.30).
5. The reply is the best lines of that passage under an intro in Roman Urdu, followed by the note that the team confirms final prices in a written quotation. (With Claude switched on, Claude writes the reply from the same passages.)
6. The reply is stored and sent through the Graph API. The response to WhatsApp is 200.

**A client gives event details**

1. "shadi hai 20 January ko": intent `event_details`, and the M1 reader extracts the event type and date. These are merged into `conversations.details`, and the assistant asks for the guest count.
2. "400 mehman, Grand Marquee": the guest count and venue are merged. Event type, date and guests are now all known, so the assistant summarises, says the team will confirm availability and send a quotation, and sets the chat to `waiting` with the reason "ready for quotation".
3. A manager opens the chat, checks the details in the booking dialog and creates an inquiry booking. M1 records `created` and `from_concierge` in the booking history.

## 6. Design decisions

| Decision | Reason |
|---|---|
| One webhook address per company, with a secret key in the path | Each company brings its own WhatsApp Business account; the key picks the tenant before any data is read, and the signature proves the sender. |
| SECURITY DEFINER lookup for the webhook | The webhook has no signed-in user, and RLS hides every row until a company is set. The function returns only what routing needs. |
| pgvector in the same PostgreSQL | No extra service to run; passages are protected by the same RLS policy as every other tenant row. |
| Hashed n-gram and concept vectors instead of a neural embedding | Runs on any laptop or Codespace without a GPU or a download, copes with Roman Urdu spelling, and links Urdu, Roman Urdu and English through the concept dictionary. It scores 0.91 hit@1 against 0.59 for word TF-IDF. |
| Extractive answers by default, Claude optional | The concierge works with no paid service. When switched on, Claude only words the answer and is told to reply HANDOFF if the passages do not answer the question. |
| Hand over instead of guessing | FR44 and the safety requirement: nothing that commits the company happens without a person. |
| Reuse the M1 inquiry reader for event details | One extractor for both modules; it already handles "agle jumma" and "5 sau". |
| Fixed reply templates | Every sentence that is not quoted from the knowledge base is reviewed text, so the assistant cannot promise a booking, a date or a price. |
| Migration revises 0008, and the app runs `alembic upgrade heads` | M4, M5 and M6 were built in parallel; this way their migrations merge in any order. |
