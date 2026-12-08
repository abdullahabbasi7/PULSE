"""Knowledge-base passages and their vectors for retrieval-augmented answers (M4).

Each knowledge-base entry is split into passages of a few sentences. Each passage (and each
question) is turned into a 1,024-dimension vector and stored in PostgreSQL with pgvector; search
is a cosine-distance query limited by row-level security to the company's own passages.

The vector is built without a neural network so that it runs on any laptop or Codespace:

* character 3-5-grams of the normalised text, hashed into the vector (robust to spelling:
  "biryani" / "biriyani", "qorma" / "korma");
* word unigrams, hashed into the same space;
* concept tokens from `language.concepts`, weighted up, which link English, Roman Urdu and Urdu
  words for the same idea ("rate", "qeemat", "قیمت" -> price).

The vector is L2-normalised, so cosine similarity is a dot product. A multilingual sentence
embedding (for example multilingual-E5) can replace `embed()` later without changing the schema
beyond the vector size.
"""

from __future__ import annotations

import re

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer

from app.modules.concierge.ai.language import concepts, normalise

DIMENSIONS = 1024
CONCEPT_WEIGHT = 3.0

_chars = HashingVectorizer(analyzer="char_wb", ngram_range=(3, 5), n_features=DIMENSIONS, alternate_sign=False, norm="l2")
_words = HashingVectorizer(analyzer="word", ngram_range=(1, 1), n_features=DIMENSIONS, alternate_sign=False, norm="l2")
_concepts = HashingVectorizer(analyzer=lambda tokens: tokens, n_features=DIMENSIONS, alternate_sign=False, norm=None)

# Words that carry no meaning for search.
_STOP = {
    "the", "a", "an", "is", "are", "of", "for", "to", "and", "or", "in", "on", "at", "do", "you", "your", "we", "i",
    "me", "my", "it", "what", "please", "pls", "can", "hai", "ka", "ki", "ke", "ko", "se", "mein", "kya", "aap",
    "hum", "bhi", "ho", "hain", "with", "be", "will", "this", "that", "our", "us",
}


# Greetings and small talk. A message made only of these words ("hi", "salam", "kya hal hai")
# has nothing to look up, and short strings like "hi" would otherwise match random passages
# through shared letter groups.
SMALL_TALK = {
    "hi", "hii", "hello", "helo", "hey", "salam", "salaam", "slam", "assalam", "asalam", "aslam", "assalamualaikum",
    "assalamu", "alaikum", "alaykum", "walaikum", "wa", "o", "u", "aoa", "kya", "kia", "hal", "haal", "chaal", "ha",
    "he", "kaise", "kaisay", "kesay", "kese", "kaisi", "theek", "thik", "how", "r", "doing", "fine", "good", "morning",
    "evening", "afternoon", "ok", "okay", "thanks", "thank", "shukriya", "ji", "jee", "g", "bhai", "sir", "sahib",
    "dear", "there", "anyone", "team", "السلام", "علیکم", "سلام", "ہیلو", "کیا", "حال", "ہے", "آپ", "کیسے", "ہیں",
    "جی", "شکریہ",
}


# Other spellings of the salaam: asalamualaikum, assalamoalaikum, walaikumassalam ...
_SALAAM_WORD = re.compile(r"^(a?s+a?la+m\w*|sala+m\w*|w?a?alaikum\w*|walaikum\w*)$")


def has_content(text: str) -> bool:
    """True when the message has at least one word worth searching for (not just a greeting)."""
    words = (w.strip("،؟۔") for w in _clean(text).split())
    return any(w not in SMALL_TALK and not _SALAAM_WORD.match(w) for w in words)


def _clean(text: str) -> str:
    words = re.findall(r"[\w؀-ۿ]+", normalise(text))
    return " ".join(w for w in words if w not in _STOP)


def embed(text: str) -> np.ndarray:
    clean = _clean(text)
    vector = _chars.transform([clean]).toarray()[0] + 0.7 * _words.transform([clean]).toarray()[0]
    found = concepts(text)
    if found:
        c = _concepts.transform([found]).toarray()[0]
        c = c / (np.linalg.norm(c) or 1.0)
        vector = vector + CONCEPT_WEIGHT * c
    norm = np.linalg.norm(vector)
    return vector / norm if norm else vector


def rerank(question: str, hits: list, title_of=lambda h: h.title, text_of=lambda h: h.text, cosine_of=lambda h: h.score):
    """Re-score vector-search candidates: 60% cosine similarity, 25% share of the question's concepts
    found in the passage (this is what links an Urdu-script question to an English passage),
    15% match with the entry title (vector similarity or shared concepts, whichever is higher). Returns (score, hit) pairs, best first."""
    q_concepts = set(concepts(question))
    q_vector = embed(question)
    scored = []
    for h in hits:
        coverage = len(q_concepts & set(concepts(text_of(h)))) / len(q_concepts) if q_concepts else 0.0
        title = title_of(h)
        title_coverage = len(q_concepts & set(concepts(title))) / len(q_concepts) if q_concepts else 0.0
        title_sim = max(float(embed(title) @ q_vector), title_coverage)
        scored.append((0.6 * cosine_of(h) + 0.25 * coverage + 0.15 * title_sim, h))
    scored.sort(key=lambda pair: -pair[0])
    return scored


def to_pgvector(vector: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.5f}" for x in vector) + "]"


def split_passages(title: str, body: str, max_chars: int = 420) -> list[str]:
    """Split an entry into passages. Lines and sentences stay whole; each passage starts with the title
    so that it still makes sense on its own when it is retrieved."""
    pieces: list[str] = []
    for block in re.split(r"\n\s*\n", body.strip()):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        # Short lines (menu items, list entries) stay together; long lines are split into sentences.
        units: list[str] = []
        for line in lines:
            if len(line) > max_chars:
                units.extend(s.strip() for s in re.split(r"(?<=[.!?۔])\s+", line) if s.strip())
            else:
                units.append(line)
        current = ""
        for unit in units:
            if current and len(current) + len(unit) + 1 > max_chars:
                pieces.append(current)
                current = unit
            else:
                current = f"{current}\n{unit}" if current else unit
        if current:
            pieces.append(current)
    return [f"{title}: {p}" for p in pieces] or [title]
