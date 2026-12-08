"""Training data for the concierge intent classifier (M4).

There is no public dataset of catering inquiries in English, Urdu and Roman Urdu, so the training
messages are generated from templates written by the team, in the same way as the M1 inquiry
reader. Each template is filled with random slot values (dishes, event types, numbers, greetings).

The train/test split is by *template*, not by message: every test message comes from a template
the model never saw in training, so the score is not inflated by near-duplicates. A separate set of
hand-written messages (in train.py) gives the headline result.
"""

from __future__ import annotations

import random

INTENTS = (
    "greeting",
    "ask_menu",
    "ask_price",
    "ask_policy",
    "ask_info",
    "check_availability",
    "event_details",
    "ask_human",
    "complaint",
    "thanks_bye",
)

INTENT_LABELS = {
    "greeting": "Greeting",
    "ask_menu": "Menu question",
    "ask_price": "Price question",
    "ask_policy": "Terms question",
    "ask_info": "General information",
    "check_availability": "Availability check",
    "event_details": "Event details",
    "ask_human": "Asks for a person",
    "complaint": "Complaint",
    "thanks_bye": "Thanks or goodbye",
}

SLOTS = {
    "event": ["wedding", "shadi", "walima", "mehndi", "barat", "birthday", "engagement", "mangni", "corporate dinner",
              "office party", "aqeeqa", "nikah", "seminar", "family dinner"],
    "event_ur": ["شادی", "ولیمہ", "مہندی", "سالگرہ", "بارات", "منگنی", "نکاح"],
    "dish": ["biryani", "chicken karahi", "mutton qorma", "bbq", "kheer", "firni", "chicken tikka", "seekh kabab",
             "naan", "pulao", "haleem", "nihari", "fish", "pasta", "chinese", "salad bar", "gajar ka halwa"],
    "dish_ur": ["بریانی", "قورمہ", "کڑاہی", "کھیر", "نان", "پلاؤ", "حلیم", "تکہ"],
    "num": ["100", "150", "200", "250", "300", "350", "400", "500", "600", "800", "1000", "3 sau", "5 sau", "2 hazar"],
    "num_ur": ["100", "200", "300", "500", "تین سو", "پانچ سو"],
    "date": ["12 December", "5th January", "agle jumma", "next Saturday", "kal", "15/1", "20 tareekh", "this Sunday",
             "agle hafte", "28 Feb", "parson"],
    "date_ur": ["اگلے جمعہ", "کل", "بارہ دسمبر", "اتوار"],
    "venue": ["Grand Marquee", "our house", "ghar pe", "Pearl Banquet", "Emerald Hall", "DHA lawn", "farmhouse",
              "Serena Hotel", "community hall"],
    "greet": ["", "", "Hi ", "Hello ", "AoA ", "Salam ", "Assalam o alaikum ", "Dear team, ", "Bhai ", "Sir "],
    "pkg": ["gold", "silver", "platinum", "basic", "premium", "standard"],
}

# Templates per intent: English, Roman Urdu and Urdu script.
TEMPLATES: dict[str, list[str]] = {
    "greeting": [
        "hi", "hello", "hello there", "hey", "good morning", "good evening", "salam", "aoa", "assalam o alaikum",
        "assalamualaikum bhai", "hi is anyone there", "hello catering service?", "salam ji", "hello sir",
        "السلام علیکم", "سلام", "ہیلو", "hi team", "kya haal hai", "hello, are you open", "AoA kaise hain aap",
        "السلام علیکم جناب",
        # Small talk: "how are you" in its common spellings, so it gets a friendly welcome
        # instead of a knowledge-base search.
        "kya hal ha", "kya hal hai", "kia haal hai", "how are you", "کیا حال ہے",
    ],
    "ask_menu": [
        "{greet}what is on your menu", "{greet}can you share the menu", "{greet}send me your menu please",
        "{greet}do you have {dish}", "{greet}what dishes do you offer for a {event}", "{greet}menu bhej dein",
        "{greet}menu kya hai", "{greet}aap ke paas {dish} hai?", "{greet}{event} ke liye kya kya khana milta hai",
        "{greet}{dish} banate hain aap?", "{greet}kya {dish} menu mein hai", "{greet}do you serve vegetarian food",
        "{greet}which desserts do you have", "{greet}sweet dish mein kya options hain", "{greet}any chinese items",
        "مینو بھیج دیں", "آپ کے پاس {dish_ur} ہے؟", "{event_ur} کے لیے کیا کھانا ہے", "مینو میں کیا کیا ہے",
        "{greet}what's included in the {pkg} package", "{greet}{pkg} package mein kya kya hai",
        "{greet}BBQ items konsay hain", "{greet}starters mein kya hai",
    ],
    "ask_price": [
        "{greet}what is the price per head", "{greet}how much for {num} guests", "{greet}what are your rates",
        "{greet}how much does the {pkg} package cost", "{greet}price of {dish} per head", "{greet}rate kya hai",
        "{greet}per head kitne ka hai", "{greet}{num} logon ka kitna kharcha ayega", "{greet}{pkg} package kitne ka hai",
        "{greet}{dish} ka rate bata dein", "{greet}qeemat kya hai {event} ke liye", "{greet}rates send kar dein",
        "{greet}what would it cost for a {event}", "{greet}is the price negotiable", "{greet}cheapest package kya hai",
        "فی کس ریٹ کیا ہے", "{num_ur} مہمانوں کا کتنا خرچہ ہوگا", "قیمت بتا دیں", "پیکج کتنے کا ہے",
        "{greet}quotation chahiye {num} bande", "{greet}budget 5 lakh hai kya ho sakta hai",
    ],
    "ask_policy": [
        "{greet}how much advance do you take", "{greet}what is your cancellation policy", "{greet}is the advance refundable",
        "{greet}can I postpone the date", "{greet}what are your payment terms", "{greet}do you accept card payment",
        "{greet}advance kitna dena hoga", "{greet}cancel karne par paise wapas milenge?", "{greet}payment kaise karni hai",
        "{greet}peshgi kitni hai", "{greet}date change ho sakti hai?", "{greet}is tax included", "{greet}minimum guests kitne hain",
        "{greet}do you charge for waiters", "{greet}crockery is included?", "{greet}what is the minimum order",
        "ایڈوانس کتنا دینا ہوگا", "کینسل کرنے پر پیسے واپس ہوں گے؟", "ادائیگی کیسے کریں", "کم از کم کتنے مہمان",
        "{greet}refund policy kya hai", "{greet}terms and conditions bata dein", "{greet}jazzcash par payment ho sakti hai",
    ],
    "ask_info": [
        "{greet}where is your office", "{greet}what are your timings", "{greet}do you deliver outside the city",
        "{greet}do you do decoration too", "{greet}can we come for food tasting", "{greet}what is your address",
        "{greet}office kahan hai", "{greet}aap ki timings kya hain", "{greet}decoration bhi karte hain?",
        "{greet}tasting ho sakti hai?", "{greet}shehar se bahar service dete hain?", "{greet}what services do you provide",
        "{greet}do you provide waiters and crockery", "{greet}contact number kya hai", "{greet}do you have a hall",
        "آپ کا دفتر کہاں ہے", "اوقات کیا ہیں", "سجاوٹ بھی کرتے ہیں؟", "{greet}how many years have you been in business",
        "{greet}kya aap stage bhi banate hain", "{greet}do you cater halal food only",
    ],
    "check_availability": [
        "{greet}are you available on {date}", "{greet}is {date} free", "{greet}do you have a slot on {date}",
        "{greet}can you do an event on {date}", "{greet}{date} ko available hain?", "{greet}{date} free hai aap ka?",
        "{greet}{date} ki booking mil sakti hai?", "{greet}{date} ko {event} hai, aap free hain?",
        "{greet}is {date} already booked", "{greet}check availability for {date} please",
        "{date_ur} کو آپ فارغ ہیں؟", "{date_ur} کی بکنگ ہو سکتی ہے؟", "{greet}{date} ka din khali hai?",
        "{greet}are you free for a {event} on {date}",
    ],
    "event_details": [
        "{greet}we have a {event} on {date} for {num} guests at {venue}",
        "{greet}{event} hai {date} ko, {num} log, {venue} mein",
        "{greet}meri behn ki {event} hai {date}, {num} mehman honge",
        "{greet}I want to book catering for my {event} on {date}, around {num} people",
        "{greet}{num} guests, {date}, {venue}. We need {dish} and {dish}",
        "{greet}{event} {date} raat 8 baje, {num} bande, {dish} chahiye",
        "{greet}booking karni hai {event} ke liye {date}",
        "{greet}we need catering for {num} people",
        "{greet}{num} logon ka khana chahiye {venue}",
        "{greet}it's a {event}, guests around {num}",
        "{greet}hamara {event} {venue} mein hai {num} afraad",
        "{event_ur} ہے {date_ur} کو، {num_ur} مہمان",
        "{date_ur} کو {event_ur} ہے {num_ur} لوگ ہوں گے",
        "{greet}date is {date} and venue is {venue}",
        "{greet}{num} people. {dish}, {dish} and {dish}",
        "{greet}event {date} ko hai, jagah {venue}",
    ],
    "ask_human": [
        "{greet}can I talk to someone", "{greet}I want to speak to a person", "{greet}please call me",
        "{greet}connect me to the manager", "{greet}is there a human", "{greet}kisi banday se baat karwa dein",
        "{greet}manager se baat karni hai", "{greet}mujhe call karein", "{greet}owner ka number dein",
        "{greet}real person please", "{greet}agent se baat karao", "{greet}please have someone contact me",
        "کسی سے بات کروا دیں", "مینیجر سے بات کرنی ہے", "مجھے کال کریں", "{greet}I'd rather talk on phone",
        "{greet}call back kar dein please", "{greet}stop the bot, I need a person",
    ],
    "complaint": [
        "{greet}the food was cold at our {event}", "{greet}very bad service yesterday", "{greet}your waiters were rude",
        "{greet}I am not happy with the food", "{greet}{dish} was undercooked", "{greet}you were late by two hours",
        "{greet}khana thanda tha", "{greet}bohat bura experience tha", "{greet}waiters ne badtameezi ki",
        "{greet}{dish} kharab thi", "{greet}aap log late aye", "{greet}I want a refund for the bad service",
        "کھانا ٹھنڈا تھا", "بہت برا تجربہ تھا", "سروس بہت خراب تھی", "{greet}plates were missing and dirty",
        "{greet}hum bilkul khush nahi hain", "{greet}this is unacceptable",
    ],
    "thanks_bye": [
        "thanks", "thank you", "thank you so much", "ok thanks", "great, thanks", "bye", "ok bye", "shukriya",
        "bohat shukriya", "jazakallah", "theek hai shukriya", "acha ok", "ok", "alright", "perfect thanks",
        "شکریہ", "بہت شکریہ", "جزاک اللہ", "ٹھیک ہے", "thanks a lot, will get back", "ok ji", "khuda hafiz",
        "خدا حافظ", "noted, thanks",
    ],
}


def _fill(template: str, rng: random.Random) -> str:
    text = template
    for key, values in SLOTS.items():
        while "{" + key + "}" in text:
            text = text.replace("{" + key + "}", rng.choice(values), 1)
    if rng.random() < 0.25:
        text = text + rng.choice(["?", "!", " please", " pls", " ??", "."])
    if rng.random() < 0.3:
        text = text.lower()
    return text.strip()


def generate(per_template: int = 12, seed: int = 7, test_share: float = 0.2) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Return (train, test) lists of (text, intent). Templates are split, not messages."""
    rng = random.Random(seed)
    train: list[tuple[str, str]] = []
    test: list[tuple[str, str]] = []
    for intent, templates in TEMPLATES.items():
        shuffled = templates[:]
        rng.shuffle(shuffled)
        n_test = max(2, round(len(shuffled) * test_share))
        for i, template in enumerate(shuffled):
            target = test if i < n_test else train
            repeats = per_template if "{" in template else 3
            for _ in range(repeats):
                target.append((_fill(template, rng), intent))
    rng.shuffle(train)
    return train, test
