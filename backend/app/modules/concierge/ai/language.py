"""Language detection and spelling normalisation for client messages (M4).

Clients write in English, in Urdu script, or in Roman Urdu (Urdu typed with Latin letters),
often mixing them in one message. Detection is rule-based and explainable:

* Urdu: at least 30% of the letters are in the Arabic-script Unicode block.
* Roman Urdu: at least two words, or 15% of the words, come from a list of common Roman Urdu
  function words and verbs (hai, ka, ki, mein, chahiye, kitne ...). These words do not occur in
  English, so a mixed message such as "menu kya hai for 300 guests" counts as Roman Urdu.
* Otherwise English.

`concepts()` maps the many spellings of the same idea (qeemat / keemat / rate / قیمت) to one
concept token, so knowledge-base search works across the three languages.
"""

from __future__ import annotations

import re

LANGUAGES = ("en", "ur", "roman_ur")
LANGUAGE_NAMES = {"en": "English", "ur": "Urdu", "roman_ur": "Roman Urdu"}

_URDU_CHAR = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)

# Common Roman Urdu words that are not English words.
ROMAN_URDU_WORDS = {
    "hai", "hain", "hy", "ho", "hoga", "hogi", "honge", "hun", "hoon", "tha", "thi",
    "ka", "ki", "ke", "ko", "se", "mein", "mai", "mien", "pe", "tak", "wala", "wali", "walay",
    "kya", "kia", "kyun", "kab", "kahan", "kaise", "kesay", "kaisay", "kitna", "kitne", "kitni", "konsa", "kaunsa",
    "chahiye", "chahye", "chahiay", "chaiye", "karna", "karni", "karein", "karen", "krna", "kar", "kardo",
    "dein", "dain", "dena", "bata", "batao", "batayen", "bataen", "bta", "batain", "bhej", "bhejo", "bhejein",
    "aap", "ap", "apka", "apki", "apke", "aapka", "aapki", "aapke", "hum", "humein", "hamein", "humara", "hamara",
    "mera", "meri", "mere", "tum", "unka", "uska", "yeh", "ye", "woh", "wo", "yahan", "wahan",
    "nahi", "nahin", "nai", "haan", "ji", "jee", "bhai", "bhi", "aur", "ya", "lekin", "magar", "agar", "toh",
    "acha", "achha", "theek", "thik", "shukriya", "meherbani", "salam", "aoa", "assalam", "walaikum", "alaikum", "assalamualaikum", "asalamualaikum", "assalamoalaikum", "allah", "khuda", "hafiz", "jazakallah",
    "shadi", "shaadi", "baraat", "barat", "walima", "valima", "mehndi", "mangni", "aqeeqa", "khana", "khane",
    "log", "logon", "bande", "mehman", "mehmaan", "afraad", "sau", "hazar", "hazaar", "tareekh", "tarikh",
    "kal", "parson", "aaj", "agle", "agla", "agli", "aglay", "pichle", "raat", "shaam", "subah", "dopehar", "baje",
    "qeemat", "keemat", "kimat", "kharcha", "paise", "rupay", "peshgi", "wapas", "milega", "milegi",
    "sakte", "sakta", "sakti", "skte", "rahe", "raha", "rahi", "gaya", "gayi", "hua", "hui", "lagta", "lagega",
}

# Concept dictionary: one canonical concept per idea, with English, Roman Urdu and Urdu spellings.
# Multi-word phrases are matched before single words.
CONCEPTS: dict[str, list[str]] = {
    "price": ["price", "prices", "pricing", "rate", "rates", "cost", "costs", "charges", "charge", "fee", "budget",
              "qeemat", "keemat", "kimat", "kitne ka", "kitne ki", "kitna", "kitne", "kharcha", "paise", "rupay",
              "rupees", "how much", "قیمت", "ریٹ", "کتنے", "کتنا", "خرچہ", "پیسے", "روپے"],
    "per_head": ["per head", "per person", "per guest", "per plate", "fi kas", "fee kas", "har bande", "head",
                 "فی کس", "فی بندہ"],
    "menu": ["menu", "menus", "dishes", "dish", "food", "items", "khana", "khane", "kya kya", "مینو", "کھانا", "کھانے"],
    "package": ["package", "packages", "deal", "deals", "plan", "pakage", "پیکج", "پیکیج"],
    "advance": ["advance", "deposit", "booking amount", "token money", "bayana", "peshgi", "ایڈوانس", "بیعانہ", "پیشگی"],
    "cancel": ["cancel", "cancellation", "cancelled", "refund", "refundable", "wapas", "mansookh", "postpone",
               "کینسل", "منسوخ", "واپس", "ریفنڈ"],
    "payment": ["payment", "pay", "paid", "bank", "transfer", "cash", "easypaisa", "jazzcash", "cheque", "ادائیگی", "ادائگی"],
    "wedding": ["wedding", "shadi", "shaadi", "barat", "baraat", "nikah", "شادی", "بارات", "نکاح"],
    "walima": ["walima", "valima", "ولیمہ", "ولیمے"],
    "mehndi": ["mehndi", "mehendi", "mayun", "مہندی"],
    "corporate": ["corporate", "office", "conference", "seminar", "company event", "دفتر"],
    "birthday": ["birthday", "salgirah", "سالگرہ"],
    "chicken": ["chicken", "murgh", "murgi", "چکن", "مرغ"],
    "mutton": ["mutton", "gosht", "bakra", "مٹن", "گوشت"],
    "beef": ["beef", "gaye", "بیف"],
    "fish": ["fish", "machli", "مچھلی"],
    "biryani": ["biryani", "biriyani", "بریانی"],
    "qorma": ["qorma", "korma", "قورمہ"],
    "karahi": ["karahi", "karhai", "kadai", "کڑاہی"],
    "bbq": ["bbq", "barbecue", "tikka", "boti", "seekh", "باربی کیو", "تکہ"],
    "dessert": ["dessert", "desserts", "sweet", "sweets", "meetha", "kheer", "firni", "halwa", "ice cream",
                "میٹھا", "کھیر", "فرنی", "حلوہ"],
    "drinks": ["drinks", "drink", "cold drink", "soft drinks", "juice", "tea", "chai", "مشروبات", "چائے"],
    "vegetarian": ["veg", "vegetarian", "vegan", "sabzi", "daal", "سبزی", "دال"],
    "decor": ["decor", "decoration", "decorations", "sajawat", "stage", "flowers", "phool", "lighting", "سجاوٹ", "پھول", "اسٹیج"],
    "staff": ["waiter", "waiters", "staff", "bairay", "bera", "service", "ویٹر", "عملہ"],
    "crockery": ["crockery", "plates", "cutlery", "bartan", "chafing", "برتن"],
    "minimum": ["minimum", "min", "at least", "kam se kam", "کم از کم"],
    "guests": ["guests", "guest", "people", "persons", "log", "logon", "bande", "mehman", "mehmaan", "afraad", "pax",
               "مہمان", "لوگ", "افراد"],
    "location": ["location", "address", "where", "office", "pata", "kahan", "map", "پتہ", "کہاں", "دفتر"],
    "hours": ["timing", "timings", "hours", "open", "khula", "kab tak", "وقت", "اوقات"],
    "contact": ["contact", "phone", "number", "call", "rabta", "رابطہ", "فون"],
    "tasting": ["tasting", "taste", "trial", "sample", "chakhna", "چکھنا"],
    "delivery": ["delivery", "deliver", "transport", "outside city", "travel", "ڈیلیوری"],
    "hall": ["hall", "venue", "marquee", "lawn", "banquet", "jagah", "ہال", "مارکی", "جگہ"],
    "tax": ["tax", "gst", "taxes", "service charge", "ٹیکس"],
    "children": ["children", "kids", "bachay", "bache", "bachon", "بچے", "بچوں"],
}

_PHRASES = sorted(
    ((spelling.lower(), concept) for concept, spellings in CONCEPTS.items() for spelling in spellings),
    key=lambda pair: -len(pair[0]),
)


def detect_language(text: str) -> str:
    """Return 'ur', 'roman_ur' or 'en'."""
    letters = _LETTER.findall(text)
    if letters:
        urdu = sum(1 for c in letters if _URDU_CHAR.match(c))
        if urdu / len(letters) >= 0.3:
            return "ur"
    words = [w.lower() for w in _WORD.findall(text)]
    if not words:
        return "en"
    hits = sum(1 for w in words if w in ROMAN_URDU_WORDS)
    if hits >= 2 or (hits >= 1 and hits / len(words) >= 0.15):
        return "roman_ur"
    return "en"


def concepts(text: str) -> list[str]:
    """Concept tokens found in the text, e.g. 'shadi ka rate?' -> ['wedding', 'price']."""
    lowered = " " + re.sub(r"[^\w؀-ۿ]+", " ", text.lower()) + " "
    found: list[str] = []
    for spelling, concept in _PHRASES:
        needle = f" {spelling} "
        if needle in lowered:
            found.append(concept)
            lowered = lowered.replace(needle, " ")
    return found


def normalise(text: str) -> str:
    """Lower-case, collapse repeated letters ('pleaseee' -> 'pleasee') and spaces."""
    text = text.lower().strip()
    text = re.sub(r"([^\W\d_])\1{2,}", r"\1\1", text)
    return re.sub(r"\s+", " ", text)
