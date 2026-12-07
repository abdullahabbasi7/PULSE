# M4 LLM-Augmented RAG Event Concierge: detailed requirements

Owner: Abdullah Iftikhar Abbasi (23108151). Increment 3 (FYP-I final).

Chapter 3 gives M4 one requirement:

> **FR44** The system shall reply to client inquiries on the company's WhatsApp number in several
> languages, including English, Urdu and Roman Urdu, using the company's own menus and terms, and
> shall pass the conversation to staff when it cannot answer (M4).

Chapter 3 also says the requirements of Modules 4 to 12 are written in detail when their increment
starts. The requirements below refine FR44. They are numbered FR44.1 to FR44.16 so that the
numbering of Chapter 3 (and of M5 and M6, written in parallel) does not change. Every one of them
follows the rules Chapter 3 already sets for the whole system: row-level security per company,
role checks on every route, and **human approval for anything that commits the company**.

## Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR44.1 | The system shall let the owner connect the company's WhatsApp Business Platform number by entering its phone number ID, access token and app secret, and shall show the webhook address and verify token to paste into the Meta app. Saved tokens shall never be shown again, only whether they are set. | High |
| FR44.2 | The system shall accept incoming WhatsApp messages only through the company's own webhook address, only when the request carries a valid signature made with the company's app secret, and only for companies that are approved and have the concierge switched on. A message delivered twice shall be stored and answered once. | High |
| FR44.3 | The system shall keep one conversation per client mobile number, stored in international format, and shall link it to the existing client record with the same number when there is one. | High |
| FR44.4 | The system shall detect whether each client message is written in English, Urdu (Urdu script) or Roman Urdu, and shall reply in the same language. | High |
| FR44.5 | The system shall classify each client message into one of ten intents (greeting, menu question, price question, terms question, general information, availability check, event details, request for a person, complaint, thanks or goodbye), with a confidence score. | High |
| FR44.6 | The system shall let owners and managers add, edit, switch off and delete knowledge-base entries of five kinds (menu, package, terms, FAQ, other). Each entry shall be split into passages and indexed for search when it is saved, and only the company's own entries shall ever be searched. | High |
| FR44.7 | The system shall answer menu, price, terms and general questions only from the passages it retrieves from the company's knowledge base, and shall record which entries each answer used. If no passage is similar enough to the question, it shall not guess; it shall pass the conversation to staff. | High |
| FR44.8 | The system shall extract the event type, date (including relative dates such as "agle jumma"), time, guest count (including forms such as "5 sau"), venue and dishes from client messages, keep them on the conversation across messages, and ask the client for whichever of event type, date and guest count are still missing. | High |
| FR44.9 | The system shall never confirm a booking, a date's availability or a final price by itself. When the event details are complete it shall summarise them, tell the client that the team will confirm availability and send a quotation, and pass the conversation to staff. | High |
| FR44.10 | The system shall pass a conversation to staff, and stop replying automatically, when the client asks for a person, complains, the intent is unclear and no answer is found, a question cannot be answered from the knowledge base, a non-text message arrives, or the event details are complete. The reason shall be recorded and the conversation shall appear as waiting in the staff inbox. | High |
| FR44.11 | The system shall give owners, managers and staff an inbox of conversations, filterable by status (assistant replying, waiting for staff, with staff, closed), showing unread counts, the full message history, and for each client message its language, intent, confidence and the knowledge-base entries used. | High |
| FR44.12 | The system shall let staff reply from the inbox, which takes the conversation over from the assistant, hand it back to the assistant, or close it. Each staff message shall be sent on WhatsApp and stored with the staff member's name. | High |
| FR44.13 | The system shall let owners and managers turn the details collected in a conversation into an M1 booking in the "inquiry" state, after reviewing and correcting them. The booking shall be linked to the conversation, use the matching client record or create one, and its history shall record that it came from the concierge. | Medium |
| FR44.14 | The system shall provide a chat simulator in which staff can write as a client and see the assistant's reply and its reasoning (language, intent, extracted details, passages used) without a WhatsApp account. | Medium |
| FR44.15 | The system shall stop automatic replies to a client who sends STOP (or "band karo"), and shall let the owner switch automatic replies off for the whole company, in which case every new message goes straight to the staff inbox. | Medium |
| FR44.16 | The system shall let the owner delete a conversation and all of its messages. | Medium |

## Non-functional requirements specific to M4

These refine the Chapter 3 targets for M4.

| ID | Requirement |
|---|---|
| NFR-M4.1 | **Speed.** Without a hosted language model, the assistant shall reply within 1 second of the webhook call on the reference machine; with a hosted model, within 8 seconds, so that WhatsApp does not retry the delivery. |
| NFR-M4.2 | **Grounding.** Every factual answer shall come from the company's knowledge base. When a hosted language model is used, it shall be told to answer only from the retrieved passages and to answer HANDOFF otherwise. |
| NFR-M4.3 | **Accuracy targets.** Intent accuracy at least 0.85 and language detection accuracy at least 0.90 on held-out hand-written messages; knowledge-base retrieval shall put the right entry first for at least 80% of hand-written questions. Results are in `evaluation.md`. |
| NFR-M4.4 | **Isolation.** Conversations, messages and knowledge-base passages are tenant tables with row-level security. The public webhook finds its company only through a database function that returns a single company for a secret webhook key. |
| NFR-M4.5 | **Privacy.** Access tokens and app secrets are write-only through the API. Client messages are visible only to the company's owner, managers and staff. A client can stop automatic replies (FR44.15), and the owner can delete a conversation (FR44.16), as required by PECA 2016 and GDPR. |
| NFR-M4.6 | **Works offline of paid services.** The concierge shall work fully without any paid language-model service; a hosted model (Claude) only improves the wording of answers and can be switched on with one setting. |

## Traceability

| FR44 clause | Refined by |
|---|---|
| "reply to client inquiries on the company's WhatsApp number" | FR44.1, FR44.2, FR44.3, FR44.12 |
| "in several languages, including English, Urdu and Roman Urdu" | FR44.4, FR44.5, FR44.8 |
| "using the company's own menus and terms" | FR44.6, FR44.7, FR44.9 |
| "pass the conversation to staff when it cannot answer" | FR44.10, FR44.11, FR44.12 |
| Link with M1 (inquiry to booking) | FR44.8, FR44.13 |
| Testing and compliance | FR44.14, FR44.15, FR44.16 |
