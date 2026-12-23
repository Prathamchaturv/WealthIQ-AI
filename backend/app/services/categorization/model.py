"""Character n-gram text classifier trained on synthetic narrations plus user corrections."""

import hashlib
import threading
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy.sparse import vstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from app.services.categorization.categories import category_type_allowed
from app.services.categorization.cleaner import clean_transaction
from app.services.categorization.knowledge import Knowledge, default_knowledge
from app.services.categorization.synthetic import SyntheticRow, generate_dataset

TRAINING_SEED = 7
CORRECTION_WEIGHT = 20.0
_USER_MODEL_CACHE_SIZE = 32


@dataclass(frozen=True)
class ModelPrediction:
    category: str
    confidence: float
    alternatives: tuple[tuple[str, float], ...]


class CategoryModel:
    """TF-IDF over character 2-4-grams (word-bounded) with multinomial logistic regression.

    Character n-grams make the model tolerant of typos, truncation ("SWIGGY INSTAMA")
    and unseen names that share fragments with known ones.
    """

    def __init__(self, vectorizer: TfidfVectorizer, classifier: LogisticRegression):
        self.vectorizer = vectorizer
        self.classifier = classifier

    @classmethod
    def train(cls, texts: Sequence[str], labels: Sequence[str]) -> "CategoryModel":
        vectorizer = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(2, 4), min_df=2, sublinear_tf=True
        )
        matrix = vectorizer.fit_transform(texts)
        classifier = LogisticRegression(max_iter=2000, C=10.0)
        classifier.fit(matrix, labels)
        model = cls(vectorizer, classifier)
        model._base_matrix = matrix
        model._base_labels = np.asarray(labels)
        return model

    def with_corrections(
        self, texts: Sequence[str], labels: Sequence[str]
    ) -> "CategoryModel":
        """Retrain the classifier with the user's corrections as extra, heavily weighted rows."""
        if not texts:
            return self
        base_matrix = getattr(self, "_base_matrix", None)
        if base_matrix is None:
            return self
        matrix = vstack([base_matrix, self.vectorizer.transform(texts)])
        all_labels = np.concatenate([self._base_labels, np.asarray(labels)])
        weights = np.concatenate(
            [np.ones(base_matrix.shape[0]), np.full(len(texts), CORRECTION_WEIGHT)]
        )
        same_classes = set(labels) <= set(self.classifier.classes_)
        classifier = LogisticRegression(max_iter=2000, C=10.0, warm_start=same_classes)
        if same_classes:
            classifier.classes_ = self.classifier.classes_
            classifier.coef_ = self.classifier.coef_.copy()
            classifier.intercept_ = self.classifier.intercept_.copy()
        classifier.fit(matrix, all_labels, sample_weight=weights)
        return CategoryModel(self.vectorizer, classifier)

    def predict(self, text: str, direction: str) -> ModelPrediction | None:
        if not text.strip():
            return None
        probabilities = self.classifier.predict_proba(self.vectorizer.transform([text]))[0]
        allowed = [
            (str(label), float(probability))
            for label, probability in zip(self.classifier.classes_, probabilities)
            if category_type_allowed(str(label), direction)
        ]
        total = sum(probability for _, probability in allowed)
        if not allowed or total <= 0:
            return None
        ranked = sorted(
            ((label, probability / total) for label, probability in allowed),
            key=lambda item: item[1],
            reverse=True,
        )
        best_label, best_probability = ranked[0]
        return ModelPrediction(best_label, best_probability, tuple(ranked[1:3]))


def training_texts(
    rows: Sequence[SyntheticRow], knowledge: Knowledge
) -> tuple[list[str], list[str]]:
    texts = [
        clean_transaction(
            row.merchant, row.narration, protected_tokens=knowledge.protected_tokens
        ).model_text
        for row in rows
    ]
    return texts, [row.category for row in rows]


@lru_cache(maxsize=1)
def base_model() -> CategoryModel:
    knowledge = default_knowledge()
    texts, labels = training_texts(generate_dataset(knowledge, seed=TRAINING_SEED), knowledge)
    return CategoryModel.train(texts, labels)


_user_models: OrderedDict[str, CategoryModel] = OrderedDict()
_user_models_lock = threading.Lock()


def model_for_corrections(
    corrections: Sequence[tuple[str, str]], *, scope: str
) -> CategoryModel:
    """The base model, retrained with these (text, label) corrections; cached per scope."""
    model = base_model()
    if not corrections:
        return model
    digest = hashlib.sha256(
        "\n".join(f"{label}\t{text}" for text, label in corrections).encode("utf-8")
    ).hexdigest()
    key = f"{scope}:{digest}"
    with _user_models_lock:
        cached = _user_models.get(key)
        if cached is not None:
            _user_models.move_to_end(key)
            return cached
    trained = model.with_corrections(
        [text for text, _ in corrections], [label for _, label in corrections]
    )
    with _user_models_lock:
        _user_models[key] = trained
        while len(_user_models) > _USER_MODEL_CACHE_SIZE:
            _user_models.popitem(last=False)
    return trained
