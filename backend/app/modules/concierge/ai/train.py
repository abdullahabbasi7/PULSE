"""Train and evaluate the concierge models (M4).

    python -m app.modules.concierge.ai.train

1. Intent classifier: trained on generated messages, tested on a template-level held-out split and on
   hand-written messages phrased differently from any template. Baseline: a keyword-rule classifier.
2. Language detection: tested on hand-written messages in English, Urdu and Roman Urdu.
3. Retrieval: hand-written questions against the demo knowledge base; reports hit@1, hit@3 and MRR
   for the hashed multilingual vectors against a plain word TF-IDF baseline.

Saves the classifier and a metrics JSON in the model folder.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import accuracy_score, f1_score

from app.core.config import settings
from app.modules.concierge.ai.demo_kb import DEMO_KB
from app.modules.concierge.ai.intent_data import INTENTS, generate
from app.modules.concierge.ai.intents import IntentClassifier
from app.modules.concierge.ai.language import detect_language
from app.modules.concierge.ai.retrieval import embed, rerank, split_passages

MODEL_FILE = "concierge_intents.joblib"
METRICS_FILE = "concierge_metrics.json"

# Hand-written client messages (text, intent, language). None of them was used to write the templates.
HANDWRITTEN = [
    ("Assalam o alaikum, kia haal hain?", "greeting", "roman_ur"),
    ("Good afternoon!", "greeting", "en"),
    ("السلام علیکم، کیا آپ کیٹرنگ کرتے ہیں؟", "greeting", "ur"),
    ("Hey there 👋", "greeting", "en"),
    ("Could you send me the full menu for a walima?", "ask_menu", "en"),
    ("mutton karahi milegi aap ke paas?", "ask_menu", "roman_ur"),
    ("کیا آپ کے مینو میں مچھلی ہے؟", "ask_menu", "ur"),
    ("Do you have any options for vegetarians?", "ask_menu", "en"),
    ("desserts konse milte hain shadi package mein", "ask_menu", "roman_ur"),
    ("What's the per head charge for the gold package?", "ask_price", "en"),
    ("400 mehmanon ka kharcha kitna ho ga?", "ask_price", "roman_ur"),
    ("سلور پیکج کی قیمت کیا ہے؟", "ask_price", "ur"),
    ("How much would 250 guests cost roughly?", "ask_price", "en"),
    ("platinum ka rate kya chal raha hai aaj kal", "ask_price", "roman_ur"),
    ("Is the advance refundable if we cancel?", "ask_policy", "en"),
    ("booking ke liye kitni peshgi deni paregi?", "ask_policy", "roman_ur"),
    ("اگر تاریخ بدلنی پڑے تو کیا ہوگا؟", "ask_policy", "ur"),
    ("Can I pay through JazzCash?", "ask_policy", "en"),
    ("guest count kab tak final karna hoga", "ask_policy", "roman_ur"),
    ("Where exactly is your kitchen located?", "ask_info", "en"),
    ("aap log stage decoration bhi karwa dete hain?", "ask_info", "roman_ur"),
    ("کیا آپ راولپنڈی میں بھی سروس دیتے ہیں؟", "ask_info", "ur"),
    ("Can we book a tasting session?", "ask_info", "en"),
    ("office kab khulta hai", "ask_info", "roman_ur"),
    ("Is 14th February open for you?", "check_availability", "en"),
    ("agle mahine 3 tareekh ko free ho aap?", "check_availability", "roman_ur"),
    ("کیا انیس جنوری کو آپ دستیاب ہیں؟", "check_availability", "ur"),
    ("Are you booked on the 25th?", "check_availability", "en"),
    ("My daughter's nikah is on 18 January, roughly 350 guests at Pearl Marquee.", "event_details", "en"),
    ("bhai ki barat hai 22 tareekh ko, 600 log hon ge, Emerald hall", "event_details", "roman_ur"),
    ("ہماری مہندی ہے دس فروری کو، تقریباً دو سو مہمان", "event_details", "ur"),
    ("Office annual dinner, 120 people, 5 Feb, at our office lawn", "event_details", "en"),
    ("walima 9 march ko hai 450 afraad ke liye, biryani qorma aur firni", "event_details", "roman_ur"),
    ("I'd like to speak with your manager please", "ask_human", "en"),
    ("koi insaan se baat ho sakti hai?", "ask_human", "roman_ur"),
    ("براہ کرم مجھے فون کریں", "ask_human", "ur"),
    ("Can someone give me a call back?", "ask_human", "en"),
    ("The biryani at my sister's wedding was cold and bland", "complaint", "en"),
    ("kal waiters bohat late aye, bilkul acha nahi laga", "complaint", "roman_ur"),
    ("کھانا کم پڑ گیا تھا، بہت شرمندگی ہوئی", "complaint", "ur"),
    ("Half the plates were chipped, really disappointing", "complaint", "en"),
    ("Thanks a lot for the info!", "thanks_bye", "en"),
    ("acha theek hai, shukriya", "thanks_bye", "roman_ur"),
    ("بہت بہت شکریہ", "thanks_bye", "ur"),
    ("Okay, I'll discuss with family and get back. Bye", "thanks_bye", "en"),
]

# Hand-written questions with the demo knowledge-base entry that answers them.
RETRIEVAL_QUESTIONS = [
    ("What is the price per head of the gold package?", "packages"),
    ("gold package ka rate kya hai", "packages"),
    ("گولڈ پیکج فی کس کتنے کا ہے", "packages"),
    ("How much for 100 guests silver?", "packages"),
    ("do you have biryani and qorma", "menu_wedding"),
    ("shadi ke menu mein kya kya hai", "menu_wedding"),
    ("کیا آپ کے پاس قورمہ اور کھیر ہے", "menu_wedding"),
    ("which desserts do you serve", "menu_wedding"),
    ("vegetarian dishes available?", "menu_veg"),
    ("bachon ke liye kya hai", "menu_veg"),
    ("sabzi wala option hai?", "menu_veg"),
    ("how much advance do I need to pay", "advance"),
    ("advance kitna dena hai", "advance"),
    ("can I pay by credit card", "advance"),
    ("easypaisa se payment ho jaye gi?", "advance"),
    ("ایڈوانس کتنا ہے", "advance"),
    ("what if we cancel two weeks before", "cancellation"),
    ("cancel karne pe advance wapas milega?", "cancellation"),
    ("can we change the date later", "cancellation"),
    ("کینسل کرنے پر کیا پیسے واپس ہوں گے", "cancellation"),
    ("what is the minimum number of guests", "guests"),
    ("kam se kam kitne mehman hone chahiye", "guests"),
    ("when do I confirm the final guest count", "guests"),
    ("do you also do stage decoration", "services"),
    ("sajawat bhi karte hain?", "services"),
    ("do you cater outside Islamabad", "services"),
    ("do you have your own hall", "services"),
    ("can we come for food tasting", "tasting"),
    ("tasting free hai?", "tasting"),
    ("where is your office", "office"),
    ("office timings kya hain", "office"),
    ("آپ کا دفتر کہاں ہے", "office"),
    ("tea break rate for a seminar", "corporate"),
    ("office lunch boxes per person price", "corporate"),
]

# Keyword baseline for intents: the kind of rules a developer would write by hand.
_BASELINE_RULES = [
    ("complaint", ["bad", "cold", "rude", "late", "kharab", "bura", "thanda", "unacceptable", "not happy", "خراب", "ٹھنڈا"]),
    ("ask_human", ["call", "manager", "person", "someone", "human", "baat", "کال", "بات"]),
    ("ask_price", ["price", "rate", "cost", "kitne", "kharcha", "qeemat", "how much", "قیمت", "ریٹ", "خرچہ"]),
    ("ask_policy", ["advance", "cancel", "refund", "payment", "peshgi", "ایڈوانس", "کینسل"]),
    ("check_availability", ["available", "free", "slot", "booked", "فارغ", "دستیاب"]),
    ("ask_menu", ["menu", "dish", "khana", "مینو", "کھانا"]),
    ("ask_info", ["office", "address", "timing", "decoration", "tasting", "دفتر"]),
    ("event_details", ["guests", "log", "mehman", "people", "مہمان"]),
    ("thanks_bye", ["thank", "shukriya", "bye", "شکریہ"]),
    ("greeting", ["hi", "hello", "salam", "aoa", "سلام"]),
]


def keyword_baseline(text: str) -> str:
    lowered = text.lower()
    for intent, words in _BASELINE_RULES:
        if any(w in lowered for w in words):
            return intent
    return "greeting"


def _rank_metrics(ranks: list[int]) -> dict:
    return {
        "hit_at_1": round(float(np.mean([r == 1 for r in ranks])), 3),
        "hit_at_3": round(float(np.mean([r <= 3 for r in ranks])), 3),
        "mrr": round(float(np.mean([1.0 / r for r in ranks])), 3),
    }


def evaluate_retrieval() -> dict:
    passages = [(e["key"], p) for e in DEMO_KB for p in split_passages(e["title"], e["body"])]
    keys = [k for k, _ in passages]

    def ranks_for(score_matrix: np.ndarray) -> list[int]:
        ranks = []
        for row, (_, expected) in zip(score_matrix, RETRIEVAL_QUESTIONS):
            ordered: list[str] = []
            for idx in np.argsort(-row):
                if keys[idx] not in ordered:
                    ordered.append(keys[idx])
            ranks.append(ordered.index(expected) + 1)
        return ranks

    titles = {e["key"]: e["title"] for e in DEMO_KB}
    matrix = np.array([embed(p) for _, p in passages])
    queries = np.array([embed(q) for q, _ in RETRIEVAL_QUESTIONS])
    cosine = queries @ matrix.T
    vectors_only = ranks_for(cosine)
    hybrid = np.zeros_like(cosine)
    for qi, (question, _) in enumerate(RETRIEVAL_QUESTIONS):
        candidates = [(pi, float(cosine[qi, pi])) for pi in range(len(passages))]
        for score, (pi, _) in rerank(question, candidates, title_of=lambda c: titles[keys[c[0]]],
                                     text_of=lambda c: passages[c[0]][1], cosine_of=lambda c: c[1]):
            hybrid[qi, pi] = score
    ours = ranks_for(hybrid)

    tfidf = TfidfVectorizer().fit([p for _, p in passages])
    base = (tfidf.transform([q for q, _ in RETRIEVAL_QUESTIONS]) @ tfidf.transform([p for _, p in passages]).T).toarray()
    baseline = ranks_for(base)

    by_language: dict[str, list[int]] = {}
    for (q, _), r in zip(RETRIEVAL_QUESTIONS, ours):
        by_language.setdefault(detect_language(q), []).append(r)
    return {
        "questions": len(RETRIEVAL_QUESTIONS),
        "passages": len(passages),
        "hybrid_reranked": _rank_metrics(ours),
        "multilingual_vectors_only": _rank_metrics(vectors_only),
        "word_tfidf_baseline": _rank_metrics(baseline),
        "by_language": {lang: _rank_metrics(r) | {"n": len(r)} for lang, r in sorted(by_language.items())},
    }


def train_and_save(model_dir: str | None = None) -> IntentClassifier:
    started = time.time()
    train, test = generate()
    model = IntentClassifier().fit([t for t, _ in train], [y for _, y in train])

    test_pred = model.predict_many([t for t, _ in test])
    hw_texts = [t for t, _, _ in HANDWRITTEN]
    hw_true = [y for _, y, _ in HANDWRITTEN]
    hw_pred = model.predict_many(hw_texts)
    base_pred = [keyword_baseline(t) for t in hw_texts]
    lang_pred = [detect_language(t) for t in hw_texts]
    lang_true = [lang for _, _, lang in HANDWRITTEN]

    per_intent = {}
    for intent in INTENTS:
        idx = [i for i, y in enumerate(hw_true) if y == intent]
        per_intent[intent] = round(float(np.mean([hw_pred[i] == intent for i in idx])), 3) if idx else None
    errors = [
        {"text": t, "expected": y, "predicted": p} for t, y, p in zip(hw_texts, hw_true, hw_pred) if y != p
    ]

    model.metrics = {
        "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "training_seconds": round(time.time() - started, 1),
        "intent": {
            "train_messages": len(train),
            "synthetic_test": {
                "messages": len(test),
                "accuracy": round(accuracy_score([y for _, y in test], test_pred), 3),
                "macro_f1": round(f1_score([y for _, y in test], test_pred, average="macro"), 3),
            },
            "handwritten_test": {
                "messages": len(HANDWRITTEN),
                "accuracy": round(accuracy_score(hw_true, hw_pred), 3),
                "macro_f1": round(f1_score(hw_true, hw_pred, average="macro"), 3),
                "per_intent_accuracy": per_intent,
                "errors": errors,
            },
            "keyword_baseline_handwritten": {
                "accuracy": round(accuracy_score(hw_true, base_pred), 3),
                "macro_f1": round(f1_score(hw_true, base_pred, average="macro"), 3),
            },
        },
        "language": {
            "messages": len(HANDWRITTEN),
            "accuracy": round(accuracy_score(lang_true, lang_pred), 3),
            "counts": dict(Counter(lang_true)),
            "errors": [{"text": t, "expected": y, "predicted": p} for t, y, p in zip(hw_texts, lang_true, lang_pred) if y != p],
        },
        "retrieval": evaluate_retrieval(),
    }
    folder = Path(model_dir or settings.ai_model_dir)
    model.save(folder / MODEL_FILE)
    (folder / METRICS_FILE).write_text(json.dumps(model.metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    return model


if __name__ == "__main__":
    trained = train_and_save()
    print(json.dumps(trained.metrics, indent=2, ensure_ascii=False))
