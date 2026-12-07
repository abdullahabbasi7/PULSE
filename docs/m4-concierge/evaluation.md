# M4 concierge: evaluation

Reproduce every number here with:

```bash
cd backend
python -m app.modules.concierge.ai.train
```

The script trains the intent classifier, scores all three AI parts, and writes the results to
`backend/.models/concierge_metrics.json`. The Concierge page also shows them at
`GET /api/v1/concierge/metrics`. These figures come from the run on 7 December 2026.

## 1. Intent classification (FR44.5)

The classifier uses TF-IDF features over word unigrams and bigrams and over character 2–5-grams, fed to
multinomial logistic regression (C = 8). Before the features are built, each message is
normalised: lower case, repeated letters squeezed, and a token added for every concept it names
(for example `qeemat`, `rate` and `قیمت` all add the token for *price*).

No public dataset exists for catering inquiries in English, Urdu and Roman Urdu, so the
team wrote 200 templates across the 10 intents and filled them with dishes, event types,
numbers, dates and greetings, which gave 1,824 messages. The split is by template: 20% of
the templates in each intent are held back, so no test message shares a template with any
training message. The headline test set is separate again: 45 messages written by hand in a
different style from the templates (20 English, 15 Roman Urdu, 10 Urdu script).

The baseline is a keyword rule list of the sort a developer would write by hand, where the first matching rule wins.

| Test set | Messages | Accuracy | Macro F1 |
|---|---|---|---|
| Hand-written, our classifier | 45 | 0.889 | 0.894 |
| Hand-written, keyword baseline | 45 | 0.689 | 0.735 |
| Held-out templates (synthetic) | 393 | 0.690 | 0.701 |

The classifier gets 20 points more accuracy than the keyword baseline and passes the 0.85
target (NFR-M4.3). The synthetic held-out score is lower because whole unseen templates are a
harder test than real messages, which reuse common phrasings.

Per-intent accuracy on the hand-written set: greeting, menu, price, event details, request for
a person and thanks are all 1.00; information 0.80; availability 0.75; complaint 0.75; terms 0.60.

The five errors:

| Message | Expected | Predicted |
|---|---|---|
| اگر تاریخ بدلنی پڑے تو کیا ہوگا؟ | terms | menu |
| guest count kab tak final karna hoga | terms | event details |
| کیا آپ راولپنڈی میں بھی سروس دیتے ہیں؟ | information | menu |
| Is 14th February open for you? | availability | information |
| کھانا کم پڑ گیا تھا، بہت شرمندگی ہوئی | complaint | menu |

Three of the five are in Urdu script, where the templates are thinnest. More Urdu-script
training text is the clearest next step. A wrong intent is usually harmless: a terms question
that is read as a menu question still goes to knowledge-base search, and the search does not
depend on the intent.

## 2. Language detection (FR44.4)

Detection uses three rules: Urdu when at least 30% of the letters are in the Arabic-script Unicode
block; Roman Urdu when the message has at least two words (or 15% of its words) from a list of
167 common Roman Urdu words that are not English words; otherwise English.

All 45 hand-written messages were labelled correctly (accuracy 1.00, against a target of 0.90).

## 3. Knowledge-base retrieval (FR44.7)

Each entry is split into passages. Each passage and each question becomes a
1,024-dimension vector made of hashed character 3–5-grams, hashed words and concept tokens,
stored in PostgreSQL with pgvector (HNSW index, cosine distance). The 8 nearest passages are
then re-ranked: 60% cosine similarity, 25% the share of the question's concepts that the
passage contains, and 15% match with the entry title.

The test uses the demo knowledge base (10 entries, 11 passages, in `ai/demo_kb.py`) and 34
hand-written questions with the entry that answers each one (18 English, 11 Roman Urdu, 5 Urdu).

The baseline is plain word TF-IDF with cosine similarity.

| Method | Hit@1 | Hit@3 | MRR |
|---|---|---|---|
| Hybrid (vectors + re-ranking), used by the concierge | 0.912 | 1.000 | 0.956 |
| Multilingual vectors only | 0.882 | 0.971 | 0.926 |
| Word TF-IDF baseline | 0.588 | 0.853 | 0.727 |

By language (hybrid): English 0.944 hit@1, Roman Urdu 0.909, Urdu 0.800. Every question had the
right entry in its top 3. The target was 80% hit@1, and the result is 91%.

The word baseline does badly because the clients' words and the menu's words differ ("rate"
against "per head", "sabzi" against "vegetarian"), and an Urdu-script question shares no words
at all with an English menu. Concept tokens are what bridge that gap.

The typical remaining error is "advance kitna dena hai", which matches the cancellation terms
before the payment terms, since both talk about the advance. To cover such cases the assistant
quotes a second entry whenever its score is within 60% of the best one, so the client gets both.

## 4. Behaviour tests (FR44.1–FR44.16)

`backend/tests/test_concierge.py` has 11 automated tests that run against PostgreSQL with
row-level security:

- answers come from the knowledge base, in the client's language, with a quotation note on prices;
- a question outside the knowledge base goes to staff, and the assistant does not guess;
- asking for a person hands over; a staff reply takes the chat over; the chat can be handed back and closed;
- event details collected over two messages lead to a handover and then an M1 inquiry booking with history;
- STOP ends automatic replies; switching auto-reply off sends every message to staff;
- staff cannot edit the knowledge base, drivers cannot open the inbox, and company B never sees company A's entries, chats or passages;
- saved tokens are never returned;
- the webhook rejects a wrong verify token and a bad signature, accepts a signed message, and ignores the same message delivered twice.

The full backend suite (87 tests, M1–M4) passes.

## 5. Speed (NFR-M4.1)

Measured with 20 calls to the simulator endpoint (five kinds of message, four times each) on
the development container, with answers taken from the knowledge base (no hosted model):
median 25 ms, 95th percentile 50 ms. The target is under 1 second. With
`CONCIERGE_LLM=claude`, the time is set by the hosted model; the call has an 8-second timeout,
and the assistant falls back to the passage answer if the model is too slow.

## 6. Limits and next steps

- The intent data is generated from templates. Real client chats, collected with consent once
  companies use the concierge, should replace them, and the hand-written set should grow.
- The retrieval vectors are not a neural sentence embedding. They suit small per-company
  knowledge bases and need no GPU. A multilingual transformer embedding (for example
  multilingual-E5) can replace `embed()` and only the vector size in the migration changes.
- Event details are extracted with the M1 maximum-entropy tagger. The long proposal planned a
  fine-tuned XLM-R tagger; Chapters 1–3 do not require it, and the M1 tagger already reaches entity
  F1 0.997 on its test set. XLM-R stays as future work if real chats show the need.
- Without a hosted model, the answers to Urdu and Roman Urdu questions open in the client's
  language and then quote the passage in the language it was written in (usually English).
