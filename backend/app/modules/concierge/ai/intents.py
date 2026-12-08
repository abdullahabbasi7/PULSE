"""Intent classifier for client messages (M4).

TF-IDF over word unigrams and bigrams plus character 2-5-grams (within word boundaries), fed to
multinomial logistic regression. Character n-grams cope with Roman Urdu spelling variation
(chahiye / chahye / chaiye) and work on Urdu script without a tokenizer. Concept tokens from
`language.concepts` are appended so that "qeemat", "rate" and "قیمت" share a feature.
"""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from app.modules.concierge.ai.language import concepts, normalise

MODEL_VERSION = 2  # bump when the training templates change, so saved models retrain


def prepare(text: str) -> str:
    text = normalise(text)
    tags = " ".join(f"zz{c}" for c in concepts(text))
    return f"{text} {tags}".strip()


class IntentClassifier:
    def __init__(self) -> None:
        self.pipeline = Pipeline(
            [
                (
                    "features",
                    FeatureUnion(
                        [
                            ("words", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)),
                            ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=2)),
                        ]
                    ),
                ),
                ("clf", LogisticRegression(C=8.0, max_iter=3000)),
            ]
        )
        self.metrics: dict = {}

    def fit(self, texts: list[str], labels: list[str]) -> "IntentClassifier":
        self.pipeline.fit([prepare(t) for t in texts], labels)
        return self

    def predict(self, text: str) -> dict:
        proba = self.pipeline.predict_proba([prepare(text)])[0]
        classes = list(self.pipeline.classes_)
        order = np.argsort(proba)[::-1]
        return {
            "intent": classes[order[0]],
            "confidence": round(float(proba[order[0]]), 3),
            "alternatives": [{"intent": classes[k], "confidence": round(float(proba[k]), 3)} for k in order[1:3]],
        }

    def predict_many(self, texts: list[str]) -> list[str]:
        return list(self.pipeline.predict([prepare(t) for t in texts]))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"version": MODEL_VERSION, "model": self}, path)

    @staticmethod
    def load(path: Path) -> "IntentClassifier | None":
        try:
            payload = joblib.load(path)
        except Exception:
            return None
        if not isinstance(payload, dict) or payload.get("version") != MODEL_VERSION:
            return None
        return payload["model"]
