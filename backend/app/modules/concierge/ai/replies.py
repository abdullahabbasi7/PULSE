"""Fixed reply texts in English, Roman Urdu and Urdu (M4).

The assistant writes every sentence that is not a knowledge-base answer from these templates, so
what it can promise is controlled: none of them confirms a booking, a date or a price.
"""

from __future__ import annotations

import re
from datetime import date

from app.modules.concierge.ai.retrieval import has_content

FIELD_NAMES = {
    "event_type": {"en": "the type of event", "roman_ur": "event ki qisam (shadi, walima, mehndi...)", "ur": "تقریب کی قسم"},
    "event_date": {"en": "the date", "roman_ur": "tareekh", "ur": "تاریخ"},
    "guest_count": {"en": "the number of guests", "roman_ur": "mehmanon ki tadaad", "ur": "مہمانوں کی تعداد"},
    "venue": {"en": "the venue", "roman_ur": "jagah (venue)", "ur": "جگہ"},
}

EVENT_NAMES = {
    "wedding": {"en": "wedding", "roman_ur": "shadi", "ur": "شادی"},
    "mehndi": {"en": "mehndi", "roman_ur": "mehndi", "ur": "مہندی"},
    "walima": {"en": "walima", "roman_ur": "walima", "ur": "ولیمہ"},
    "engagement": {"en": "engagement", "roman_ur": "mangni", "ur": "منگنی"},
    "birthday": {"en": "birthday", "roman_ur": "salgirah", "ur": "سالگرہ"},
    "corporate": {"en": "corporate event", "roman_ur": "corporate event", "ur": "کارپوریٹ تقریب"},
    "conference": {"en": "conference", "roman_ur": "conference", "ur": "کانفرنس"},
    "religious": {"en": "religious gathering", "roman_ur": "mehfil", "ur": "محفل"},
    "other": {"en": "event", "roman_ur": "event", "ur": "تقریب"},
}

TEXT = {
    "welcome": {
        "en": "Hello and welcome to {company}! I'm the virtual assistant. Ask me about our menus, packages and terms, or tell me about your event (type, date and number of guests).",
        "roman_ur": "Assalam o alaikum, {company} mein khush aamdeed! Main virtual assistant hoon. Menu, packages ya terms ke baare mein poochein, ya apne event ki tafseel batayein (event, tareekh aur mehmanon ki tadaad).",
        "ur": "السلام علیکم، {company} میں خوش آمدید! میں ورچوئل اسسٹنٹ ہوں۔ مینو، پیکج یا شرائط کے بارے میں پوچھیں، یا اپنی تقریب کی تفصیل بتائیں (تقریب، تاریخ اور مہمانوں کی تعداد)۔",
    },
    "welcome_body": {
        "en": "Welcome to {company}! I'm the {company} virtual assistant. Ask me about our menus, packages and terms, or tell me about your event (type, date and number of guests).",
        "roman_ur": "{company} mein khush aamdeed! Main {company} ka virtual assistant hoon. Menu, packages ya terms ke baare mein poochein, ya apne event ki tafseel batayein (event, tareekh aur mehmanon ki tadaad).",
        "ur": "{company} میں خوش آمدید! میں {company} کا ورچوئل اسسٹنٹ ہوں۔ مینو، پیکج یا شرائط کے بارے میں پوچھیں، یا اپنی تقریب کی تفصیل بتائیں (تقریب، تاریخ اور مہمانوں کی تعداد)۔",
    },
    "salaam_back": {
        "en": "Wa alaikum assalam!",
        "roman_ur": "Wa alaikum assalam!",
        "ur": "وعلیکم السلام!",
    },
    "good_time": {"en": "{time}!", "roman_ur": "{time}!", "ur": "{time}!"},
    "thanks_back": {"en": "You're welcome!", "roman_ur": "Koi baat nahi!", "ur": "کوئی بات نہیں!"},
    "bye_back": {"en": "Goodbye, take care!", "roman_ur": "Allah Hafiz!", "ur": "اللہ حافظ!"},
    "ok_back": {"en": "Great!", "roman_ur": "Ji, theek hai!", "ur": "جی، ٹھیک ہے!"},
    "closing_tail": {
        "en": "If you need anything for your event, just message us here.",
        "roman_ur": "Event ke baare mein kuch bhi poochna ho to yahin message karein.",
        "ur": "تقریب کے بارے میں کچھ بھی پوچھنا ہو تو یہیں پیغام کریں۔",
    },
    "hello": {"en": "Hello!", "roman_ur": "Hello!", "ur": "ہیلو!"},
    "doing_well": {
        "en": "I'm doing well, thank you. Hope you are well too!",
        "roman_ur": "Main theek hoon, shukriya. Aap kaise hain?",
        "ur": "میں ٹھیک ہوں، شکریہ۔ آپ کیسے ہیں؟",
    },
    "thanks": {
        "en": "You're welcome! Message us any time.",
        "roman_ur": "Shukriya! Kabhi bhi message karein.",
        "ur": "شکریہ! کسی بھی وقت پیغام کریں۔",
    },
    "answer_intro": {
        "en": "Here is what we have on this:",
        "roman_ur": "Ji, is ke baare mein hamari maloomat yeh hai:",
        "ur": "جی، اس بارے میں ہماری معلومات یہ ہیں:",
    },
    "price_note": {
        "en": "Final prices are confirmed in a written quotation from our team.",
        "roman_ur": "Final qeemat hamari team written quotation mein confirm karegi.",
        "ur": "حتمی قیمت ہماری ٹیم تحریری کوٹیشن میں بتائے گی۔",
    },
    "noted": {
        "en": "Thank you, I've noted: {summary}.",
        "roman_ur": "Shukriya, maine note kar liya: {summary}.",
        "ur": "شکریہ، میں نے نوٹ کر لیا: {summary}۔",
    },
    "ask_missing": {
        "en": "Could you also tell me {fields}?",
        "roman_ur": "Barah-e-meherbani {fields} bhi bata dein.",
        "ur": "براہ کرم {fields} بھی بتا دیں۔",
    },
    "availability": {
        "en": "Our team checks every date by hand before confirming, so I can't confirm it myself.",
        "roman_ur": "Hamari team har tareekh khud check kar ke confirm karti hai, is liye main khud confirm nahi kar sakta.",
        "ur": "ہماری ٹیم ہر تاریخ خود دیکھ کر تصدیق کرتی ہے، اس لیے میں خود تصدیق نہیں کر سکتا۔",
    },
    "lead_ready": {
        "en": "That's everything I need. Our team will check availability for this date and send you a quotation shortly. Nothing is booked until our team confirms it with you.",
        "roman_ur": "Bas itni maloomat kaafi hai. Hamari team is tareekh ki availability check kar ke jald quotation bhej degi. Team ki tasdeeq se pehle booking pakki nahi hoti.",
        "ur": "بس اتنی معلومات کافی ہیں۔ ہماری ٹیم اس تاریخ کی دستیابی دیکھ کر جلد کوٹیشن بھیج دے گی۔ ٹیم کی تصدیق سے پہلے بکنگ پکی نہیں ہوتی۔",
    },
    "handoff_person": {
        "en": "Sure, I've passed your chat to our team. A staff member will reply here soon.",
        "roman_ur": "Ji zaroor, maine aap ki chat hamari team ko de di hai. Team ka koi member jald yahin jawab dega.",
        "ur": "جی ضرور، میں نے آپ کی بات ہماری ٹیم تک پہنچا دی ہے۔ ٹیم کا کوئی رکن جلد یہیں جواب دے گا۔",
    },
    "handoff_complaint": {
        "en": "I'm sorry to hear that. I've passed this to our team and a manager will get back to you here.",
        "roman_ur": "Humein bohat afsos hai. Maine yeh baat hamari team ko de di hai, manager jald aap se yahin rabta karega.",
        "ur": "ہمیں بہت افسوس ہے۔ میں نے یہ بات ہماری ٹیم تک پہنچا دی ہے، مینیجر جلد آپ سے یہیں رابطہ کرے گا۔",
    },
    "handoff_unknown": {
        "en": "I don't have that information, so I've passed your question to our team. A staff member will reply here soon.",
        "roman_ur": "Yeh maloomat mere paas nahi hai, is liye maine aap ka sawal hamari team ko de diya hai. Team jald yahin jawab degi.",
        "ur": "یہ معلومات میرے پاس نہیں ہیں، اس لیے میں نے آپ کا سوال ہماری ٹیم تک پہنچا دیا ہے۔ ٹیم جلد یہیں جواب دے گی۔",
    },
    "handoff_media": {
        "en": "Thanks! I can only read text messages, so I've passed this to our team.",
        "roman_ur": "Shukriya! Main sirf text message parh sakta hoon, is liye maine yeh hamari team ko de diya hai.",
        "ur": "شکریہ! میں صرف تحریری پیغام پڑھ سکتا ہوں، اس لیے یہ ہماری ٹیم تک پہنچا دیا ہے۔",
    },
    "opted_out": {
        "en": "You won't get automatic replies from us any more. Our staff can still reply if you write to us.",
        "roman_ur": "Ab aap ko hamari taraf se automatic jawab nahi milenge. Aap message karein to hamari team jawab de sakti hai.",
        "ur": "اب آپ کو ہماری طرف سے خودکار جواب نہیں ملیں گے۔ آپ پیغام کریں تو ہماری ٹیم جواب دے سکتی ہے۔",
    },
}

SUMMARY_LABELS = {
    "event_type": {"en": "{v}", "roman_ur": "{v}", "ur": "{v}"},
    "event_date": {"en": "on {v}", "roman_ur": "{v} ko", "ur": "{v} کو"},
    "start_time": {"en": "at {v}", "roman_ur": "{v} baje", "ur": "{v} بجے"},
    "guest_count": {"en": "{v} guests", "roman_ur": "{v} mehman", "ur": "{v} مہمان"},
    "venue": {"en": "at {v}", "roman_ur": "{v} mein", "ur": "{v} میں"},
    "menu": {"en": "menu: {v}", "roman_ur": "menu: {v}", "ur": "مینو: {v}"},
}


def _format_date(value: str) -> str:
    try:
        return date.fromisoformat(value).strftime("%d %B %Y").lstrip("0")
    except ValueError:
        return value


_SALAAM = re.compile(r"(?<!\w)(a?s+a?la+m\w*|sala+m\w*|slam|aoa)(?!\w)|السلام|سلام", re.IGNORECASE)
_HOW_ARE_YOU = re.compile(
    r"\b(k[iy]a\s+ha+l|ha+l\s+cha+l|ka[iy]?se\s+(ho|hain)|kaisay|kesay|kaisi\s+ho|how\s+(are|r)\s+(you|u)|how\s+do\s+you\s+do)\b"
    r"|کیا\s*حال|کیسے\s*ہیں|کیسے\s*ہو",
    re.IGNORECASE,
)


_HELLO = re.compile(r"\b(hi+|hel+o|hey+|good\s+(morning|afternoon|evening))\b|ہیلو", re.IGNORECASE)


_GOOD_TIME = re.compile(r"\bgood\s+(morning|afternoon|evening)\b", re.IGNORECASE)
_THANKS = re.compile(r"\b(thank\w*|thx|ty|shukri\w*|jazak\w*|meh?e?rbani)\b|شکریہ|جزاک|مہربانی", re.IGNORECASE)
_BYE = re.compile(r"\b(bye\w*|good\s*night|take\s+care|(khuda|allah)\s*hafiz|see\s+you)\b|خدا\s*حافظ|اللہ\s*حافظ", re.IGNORECASE)
_CLOSING_ONLY = re.compile(
    r"^(\s|[!.,،۔]|ok(ay)?|ji|jee|g|acha|achha|theek|thik|hai|alright|noted|perfect|great|so|much|a|lot|you|very|bohat|bahut|"
    r"sir|bhai|will|get|back|thank\w*|thx|ty|shukri\w*|jazak\w*|bye\w*|good\s*night|take\s+care|khuda|allah|hafiz|"
    r"see|soon|شکریہ|بہت|جزاک|اللہ|خدا|حافظ|ٹھیک|ہے|جی)+$",
    re.IGNORECASE,
)


def is_closing(text: str) -> bool:
    """A message made only of thanks / ok / goodbye words ("ok thanks", "Allah hafiz")."""
    return bool(_CLOSING_ONLY.match(text.strip()))


def closing_reply(text: str, language: str) -> str:
    """Answer thanks with "you're welcome", a goodbye with a goodbye, and a plain "ok" with an ok."""
    parts = []
    if _THANKS.search(text):
        parts.append(say("thanks_back", language))
    if _BYE.search(text):
        parts.append(say("bye_back", language))
    if not parts:
        parts.append(say("ok_back", language))
    parts.append(say("closing_tail", language))
    return " ".join(parts)


def is_greeting(text: str) -> bool:
    """Rule check that runs before the classifier: a message made only of a salaam, hello or
    "how are you" ("assalam o alaikum", "AoA", "salam", "kya hal hai") is always a greeting."""
    return not has_content(text) and bool(_SALAAM.search(text) or _HELLO.search(text) or _HOW_ARE_YOU.search(text))


def with_salaam_back(text: str, language: str, reply: str) -> str:
    """Put "Wa alaikum assalam!" in front of a reply to a message that opens with a salaam."""
    back = say("salaam_back", language)
    if _SALAAM.search(text) and not reply.startswith(back):
        return f"{back} {reply}"
    return reply


def greeting_reply(text: str, language: str, company: str) -> str:
    """Answer a greeting the way a person would: return the salaam, answer "how are you",
    then the welcome. "assalam o alaikum kya hal ha" -> "Wa alaikum assalam! Main theek hoon..." """
    parts = []
    if _SALAAM.search(text):
        parts.append(say("salaam_back", language))
    if _HOW_ARE_YOU.search(text):
        if not parts and _GOOD_TIME.search(text):
            parts.append(say("good_time", language, time=_GOOD_TIME.search(text).group(0).capitalize()))
        elif not parts:
            parts.append(say("hello", language))
        parts.append(say("doing_well", language))
    if not parts and _GOOD_TIME.search(text):
        parts.append(say("good_time", language, time=_GOOD_TIME.search(text).group(0).capitalize()))
    if not parts:
        return say("welcome", language, company=company)
    parts.append(say("welcome_body", language, company=company))
    return " ".join(parts)


def say(key: str, language: str, **values) -> str:
    text = TEXT[key].get(language) or TEXT[key]["en"]
    return text.format(**values) if values else text


def join_list(items: list[str], language: str) -> str:
    if len(items) <= 1:
        return "".join(items)
    word = {"en": "and", "roman_ur": "aur", "ur": "اور"}.get(language, "and")
    sep = "، " if language == "ur" else ", "
    return sep.join(items[:-1]) + f" {word} " + items[-1]


def summarise(details: dict, language: str) -> str:
    parts = []
    for field in ("event_type", "event_date", "start_time", "guest_count", "venue", "menu"):
        value = details.get(field)
        if not value:
            continue
        if field == "event_type":
            value = EVENT_NAMES.get(value, EVENT_NAMES["other"]).get(language, value)
        if field == "event_date":
            value = _format_date(value)
        if field == "menu":
            value = ", ".join(value)
        parts.append(SUMMARY_LABELS[field][language].format(v=value))
    return ", ".join(parts)


def missing_fields(fields: list[str], language: str) -> str:
    return join_list([FIELD_NAMES[f][language] for f in fields], language)
