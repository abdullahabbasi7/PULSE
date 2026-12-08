"""M4 WhatsApp concierge: knowledge base, assistant replies, handoff, staff inbox, webhook."""

import json
import random

import pytest

from app.modules.concierge import whatsapp
from app.modules.concierge.ai.demo_kb import DEMO_KB
from app.modules.concierge.ai.language import concepts, detect_language
from tests.conftest import unique_mobile

API = "/api/v1/concierge"


def _load_kb(client, headers, keys=None):
    for entry in DEMO_KB:
        if keys and entry["key"] not in keys:
            continue
        r = client.post(f"{API}/knowledge", headers=headers, json={k: entry[k] for k in ("kind", "title", "body")})
        assert r.status_code == 201, r.text
        assert r.json()["passages"] >= 1


def _say(client, headers, text, phone="+923001112233", name="Test Client"):
    r = client.post(f"{API}/simulate", headers=headers, json={"phone": phone, "name": name, "text": text})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- AI units

def test_language_detection_and_concepts():
    assert detect_language("What is the price per head?") == "en"
    assert detect_language("gold package ka rate kya hai") == "roman_ur"
    assert detect_language("فی کس ریٹ کیا ہے") == "ur"
    assert {"wedding", "price"} <= set(concepts("shadi ka rate?"))
    assert "price" in concepts("قیمت بتا دیں")


def test_whatsapp_payload_and_signature():
    payload = {"entry": [{"changes": [{"value": {
        "metadata": {"phone_number_id": "111"},
        "contacts": [{"wa_id": "923001234567", "profile": {"name": "Sara"}}],
        "messages": [
            {"from": "923001234567", "id": "wamid.1", "type": "text", "text": {"body": "hi"}},
            {"from": "923001234567", "id": "wamid.2", "type": "image", "image": {"caption": "venue photo"}},
        ],
    }}]}]}
    found = whatsapp.read_messages(payload, "111")
    assert [(m.wa_message_id, m.kind, m.text, m.name) for m in found] == [
        ("wamid.1", "text", "hi", "Sara"), ("wamid.2", "image", "venue photo", "Sara")]
    assert whatsapp.read_messages(payload, "999") == []
    body = json.dumps(payload).encode()
    assert whatsapp.valid_signature("secret", body, whatsapp.sign("secret", body))
    assert not whatsapp.valid_signature("secret", body, whatsapp.sign("other", body))
    assert not whatsapp.valid_signature(None, body, whatsapp.sign("secret", body))


# ---------------------------------------------------------------- knowledge base and answers

def test_small_talk_matches_no_passage_and_gets_a_welcome(client, new_company):
    headers, _ = new_company()
    _load_kb(client, headers)
    # Weak matches (scores like 0.03) are below the relevance threshold, so none are shown.
    for question in ("kya hal ha", "hi", "salam", "hello how are you"):
        assert client.post(f"{API}/knowledge/search", headers=headers, json={"question": question}).json() == []
    out = _say(client, headers, "assalam o alaikum kya hal ha")
    assert out["incoming"]["intent"] == "greeting"
    assert out["reply"]["text"].startswith("Wa alaikum assalam! Main theek hoon")
    assert out["conversation"]["status"] == "bot"


@pytest.mark.parametrize("text", ["assalam o alaikum", "Assalam o alaikum!", "salam", "aoa", "AoA", "assalamualaikum", "السلام علیکم"])
def test_salaam_alone_is_always_a_greeting(client, new_company, text):
    headers, _ = new_company()
    out = _say(client, headers, text)
    assert out["incoming"]["intent"] == "greeting"
    assert out["reply"]["text"].startswith(("Wa alaikum assalam!", "وعلیکم السلام!"))
    assert out["conversation"]["status"] == "bot"


def test_greeting_rule_only_takes_bare_greetings():
    from app.modules.concierge.ai.replies import is_greeting

    for text in ("assalam o alaikum", "salam", "aoa", "assalamualaikum", "hi", "Good evening", "kya hal ha", "how are you"):
        assert is_greeting(text), text
    for text in ("thanks", "assalam o alaikum, gold package ka rate?", "salam, shadi 20 jan ko hai", "hi menu bhej dein"):
        assert not is_greeting(text), text


def test_closing_and_salaam_replies_match_the_message():
    from app.modules.concierge.ai.replies import closing_reply, is_closing, with_salaam_back

    assert closing_reply("shukriya", "roman_ur").startswith("Koi baat nahi!")
    assert closing_reply("Allah hafiz", "roman_ur").startswith("Allah Hafiz!")
    assert closing_reply("ok thanks bye", "en").startswith("You're welcome! Goodbye, take care!")
    assert closing_reply("ok", "en").startswith("Great!")
    assert is_closing("theek hai shukriya") and not is_closing("thanks, what is the menu?")
    assert with_salaam_back("salam, gold package ka rate?", "roman_ur", "Gold: Rs 3,100").startswith("Wa alaikum assalam! Gold")
    assert with_salaam_back("gold package ka rate?", "roman_ur", "Gold: Rs 3,100") == "Gold: Rs 3,100"


def test_greeting_reply_returns_salaam_and_answers_how_are_you():
    from app.modules.concierge.ai.replies import greeting_reply

    assert greeting_reply("hi", "en", "Royal").startswith("Hello and welcome to Royal")
    assert greeting_reply("salam", "roman_ur", "Royal").startswith("Wa alaikum assalam! Royal mein khush aamdeed")
    assert greeting_reply("hello how are you", "en", "Royal").startswith("Hello! I'm doing well")
    assert greeting_reply("السلام علیکم، کیا حال ہے", "ur", "Royal").startswith("وعلیکم السلام! میں ٹھیک ہوں")


def test_answers_from_knowledge_base_in_clients_language(client, new_company):
    headers, _ = new_company()
    _load_kb(client, headers)
    hits = client.post(f"{API}/knowledge/search", headers=headers, json={"question": "gold package ka rate kya hai"}).json()
    assert hits[0]["title"] == "Packages and per-head prices" and hits[0]["used"]

    out = _say(client, headers, "gold package ka rate kya hai?")
    reply = out["reply"]
    assert "3,100" in reply["text"] and reply["delivery"] == "simulated"
    incoming = out["incoming"]
    assert incoming["language"] == "roman_ur" and incoming["intent"] == "ask_price"
    assert incoming["analysis"]["sources"][0]["title"] == "Packages and per-head prices"
    assert "quotation" in reply["text"].lower()  # never presents a list price as final
    assert out["conversation"]["status"] == "bot"


def test_unknown_question_is_handed_to_staff_not_guessed(client, new_company):
    headers, _ = new_company()
    _load_kb(client, headers, keys={"menu_wedding", "packages"})
    out = _say(client, headers, "Do you have sushi and ramen?")
    assert out["conversation"]["status"] == "waiting"
    assert "Question not covered" in out["conversation"]["handoff_reason"]
    assert out["incoming"]["analysis"]["sources"] == []
    # While staff own the chat, the assistant stays quiet.
    again = _say(client, headers, "hello?")
    assert again["reply"] is None


def test_asking_for_a_person_and_staff_reply_flow(client, new_company, member):
    headers, _ = new_company()
    staff = member(headers, "staff")
    out = _say(client, headers, "manager se baat karni hai")
    conv_id = out["conversation"]["id"]
    assert out["conversation"]["status"] == "waiting" and out["incoming"]["intent"] == "ask_human"

    waiting = client.get(f"{API}/conversations?status=waiting", headers=staff).json()
    assert [c["id"] for c in waiting] == [conv_id] and waiting[0]["unread"] == 1

    detail = client.post(f"{API}/conversations/{conv_id}/reply", headers=staff, json={"text": "Ji, main Ali bol raha hoon."}).json()
    assert detail["status"] == "staff" and detail["assigned_name"] == "Test Staff"
    assert detail["messages"][-1]["sender"] == "staff" and detail["messages"][-1]["staff_name"] == "Test Staff"

    released = client.post(f"{API}/conversations/{conv_id}/release", headers=staff).json()
    assert released["status"] == "bot"
    closed = client.post(f"{API}/conversations/{conv_id}/close", headers=staff).json()
    assert closed["status"] == "closed"


def test_event_details_are_collected_then_turned_into_a_booking(client, new_company):
    headers, _ = new_company()
    phone = "+92" + unique_mobile()[1:]
    first = _say(client, headers, "Assalam o alaikum, meri behn ki shadi hai 20 January ko", phone=phone)
    assert first["conversation"]["details"]["event_type"] == "wedding"
    assert first["conversation"]["details"]["event_date"].endswith("-01-20")
    assert "mehmanon" in first["reply"]["text"]  # asks for the missing guest count
    assert first["conversation"]["status"] == "bot"

    second = _say(client, headers, "400 mehman honge, Grand Marquee DHA mein", phone=phone)
    conv = second["conversation"]
    assert conv["details"]["guest_count"] == 400 and "Grand Marquee" in conv["details"]["venue"]
    assert conv["status"] == "waiting" and "quotation" in conv["handoff_reason"]
    assert "confirm" in second["reply"]["text"] or "tasdeeq" in second["reply"]["text"]

    d = conv["details"]
    made = client.post(f"{API}/conversations/{conv['id']}/booking", headers=headers, json={
        "client_name": "Hina Khan", "event_type": d["event_type"], "event_date": d["event_date"],
        "venue": d["venue"], "guest_count": d["guest_count"]})
    assert made.status_code == 201, made.text
    booking = client.get(f"/api/v1/bookings/{made.json()['booking_id']}", headers=headers).json()
    assert booking["status"] == "inquiry" and booking["guest_count"] == 400
    assert booking["client"]["name"] == "Hina Khan" and "shadi" in booking["inquiry_text"]
    history = client.get(f"/api/v1/bookings/{booking['id']}/history", headers=headers).json()
    assert [h["action"] for h in history] == ["created", "from_concierge"]
    again = client.post(f"{API}/conversations/{conv['id']}/booking", headers=headers, json={
        "event_type": "wedding", "event_date": d["event_date"], "venue": "X Hall", "guest_count": 10})
    assert again.status_code == 409


def test_stop_ends_automatic_replies(client, new_company):
    headers, _ = new_company()
    assert _say(client, headers, "STOP")["conversation"]["opted_out"] is True
    assert _say(client, headers, "menu kya hai")["reply"] is None


# ---------------------------------------------------------------- roles and isolation

def test_roles_and_company_isolation(client, new_company, member):
    a, _ = new_company("Company A")
    b, _ = new_company("Company B")
    _load_kb(client, a, keys={"packages"})
    out = _say(client, a, "manager please call me")

    staff = member(a, "staff")
    driver = member(a, "driver")
    assert client.post(f"{API}/knowledge", headers=staff, json={"kind": "faq", "title": "x y", "body": "hello there"}).status_code == 403
    assert client.get(f"{API}/conversations", headers=driver).status_code == 403
    assert client.put(f"{API}/settings", headers=staff, json={"auto_reply": False}).status_code == 403

    assert client.get(f"{API}/knowledge", headers=b).json() == []
    assert client.get(f"{API}/conversations", headers=b).json() == []
    assert client.get(f"{API}/conversations/{out['conversation']['id']}", headers=b).status_code == 404
    # Company B's search never returns company A's passages.
    assert client.post(f"{API}/knowledge/search", headers=b, json={"question": "gold package price"}).json() == []


def test_settings_never_return_secrets(client, new_company):
    headers, _ = new_company()
    number_id = str(random.randint(10**11, 10**12))
    r = client.put(f"{API}/settings", headers=headers,
                   json={"phone_number_id": number_id, "access_token": "EAAG-secret", "app_secret": "s3cret"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["has_access_token"] and body["has_app_secret"] and body["connected"]
    assert "EAAG-secret" not in r.text and "s3cret" not in r.text


def test_auto_reply_off_sends_everything_to_staff(client, new_company):
    headers, _ = new_company()
    client.put(f"{API}/settings", headers=headers, json={"auto_reply": False})
    out = _say(client, headers, "hello")
    assert out["reply"] is None and out["conversation"]["status"] == "waiting"


# ---------------------------------------------------------------- WhatsApp webhook

def test_webhook_verification_signature_and_duplicates(client, new_company):
    headers, _ = new_company()
    _load_kb(client, headers, keys={"office"})
    number_id = str(random.randint(10**11, 10**12))
    cfg = client.put(f"{API}/settings", headers=headers, json={"phone_number_id": number_id, "app_secret": "app-secret"}).json()
    hook = f"{API}/webhook/{cfg['webhook_key']}"

    ok = client.get(hook, params={"hub.mode": "subscribe", "hub.verify_token": cfg["verify_token"], "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    assert client.get(hook, params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1"}).status_code == 403
    assert client.get(f"{API}/webhook/not-a-key", params={"hub.mode": "subscribe", "hub.verify_token": "x"}).status_code == 403

    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": number_id},
        "contacts": [{"wa_id": "923331234567", "profile": {"name": "Bilal"}}],
        "messages": [{"from": "923331234567", "id": "wamid.ABC", "type": "text", "text": {"body": "office kahan hai?"}}],
    }}]}]}
    body = json.dumps(payload).encode()
    bad = client.post(hook, content=body, headers={"X-Hub-Signature-256": whatsapp.sign("nope", body), "Content-Type": "application/json"})
    assert bad.status_code == 401

    signed = {"X-Hub-Signature-256": whatsapp.sign("app-secret", body), "Content-Type": "application/json"}
    first = client.post(hook, content=body, headers=signed)
    assert first.status_code == 200 and first.json()["messages"] == 1
    assert client.post(hook, content=body, headers=signed).json()["messages"] == 0  # same message again: ignored

    convs = client.get(f"{API}/conversations", headers=headers).json()
    assert len(convs) == 1 and convs[0]["client_name"] == "Bilal" and convs[0]["client_phone"] == "+923331234567"
    detail = client.get(f"{API}/conversations/{convs[0]['id']}", headers=headers).json()
    assert [m["sender"] for m in detail["messages"]] == ["client", "assistant"]
    reply = detail["messages"][1]
    assert "I-9/2" in reply["text"]
    # No access token saved, so the reply is kept but not sent; staff see why.
    assert reply["delivery"] == "not_sent" and "not connected" in reply["delivery_error"]
