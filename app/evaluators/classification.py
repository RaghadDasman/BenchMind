"""
Classification evaluator — rule-based (PRD §7.1 / §8 Classification task).

Per-row metric:
    classification_accuracy  → 1.0 if the predicted label matches the gold
                               label (after normalization), else 0.0.

Aggregate metric (computed across the whole run, see compute_macro_f1):
    macro_f1  → unweighted mean F1 across all observed labels. Computed in
                the reporting layer because F1 needs the full confusion
                matrix, not a single row.

Label normalization is lenient: lowercase, strip, drop punctuation, and
accept the gold label appearing inside a longer answer
(e.g. "The sentiment is: positive" matches gold "positive").
"""

from __future__ import annotations
import re
from collections import defaultdict
from typing import Any

from app.evaluators.registry import BaseEvaluator


def normalize_label(text: str) -> str:
    """Lowercase, strip, collapse whitespace, drop surrounding punctuation."""
    return re.sub(r"[^\w\s]", "", (text or "").strip().lower()).strip()


_NEGATIONS = {"not", "no", "never", "non", "isnt", "wasnt", "arent", "dont", "doesnt"}


def label_matches(prediction: str, reference: str) -> bool:
    pred, gold = normalize_label(prediction), normalize_label(reference)
    if not gold:
        return False
    if pred == gold:
        return True
    # accept the gold label as a whole word inside a longer answer …
    m = re.search(rf"\b{re.escape(gold)}\b", pred)
    if m is None:
        return False
    # … but reject negated mentions ("not positive" must NOT match gold "positive")
    preceding = pred[:m.start()].split()
    if preceding and preceding[-1] in _NEGATIONS:
        return False
    return True


class ClassificationAccuracyEvaluator(BaseEvaluator):
    metric_name = "classification_accuracy"

    async def evaluate(self, prediction, reference, context):
        if not reference:
            return None, "not evaluable (no reference label)", {}
        hit = 1.0 if label_matches(prediction, reference) else 0.0
        return hit, None, {
            "pred_label": normalize_label(prediction),
            "gold_label": normalize_label(reference),
        }


def compute_macro_f1(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """
    Macro-averaged F1 over (prediction, gold) label pairs.

    Returns {"macro_f1": float, "per_label": {label: {precision, recall, f1, support}}}.
    Uses normalized labels; gold defines the label set.
    """
    tp: dict[str, int] = defaultdict(int)
    fp: dict[str, int] = defaultdict(int)
    fn: dict[str, int] = defaultdict(int)
    support: dict[str, int] = defaultdict(int)

    # The label set is defined by the gold labels. A misclassification is only a
    # false-positive for a REAL label the prediction actually names — not for the
    # raw prediction text (which, for free-text LLM output, is a whole sentence
    # and would never collide with a label, silently inflating precision).
    label_set = {normalize_label(g) for _, g in pairs if normalize_label(g)}

    for pred_raw, gold_raw in pairs:
        gold = normalize_label(gold_raw)
        if not gold:
            continue
        support[gold] += 1
        # map the prediction to a known label: the gold (lenient match), else any
        # other label it clearly names, else "<none>" (names no label at all).
        if label_matches(pred_raw, gold_raw):
            pred_label = gold
        else:
            pred_label = "<none>"
            for lbl in label_set:
                if lbl != gold and label_matches(pred_raw, lbl):
                    pred_label = lbl
                    break
        if pred_label == gold:
            tp[gold] += 1
        else:
            fn[gold] += 1
            if pred_label in label_set:   # only real labels can take a false-positive
                fp[pred_label] += 1

    per_label: dict[str, Any] = {}
    f1s: list[float] = []
    for label in support:  # macro over gold labels
        p = tp[label] / (tp[label] + fp[label]) if (tp[label] + fp[label]) else 0.0
        r = tp[label] / (tp[label] + fn[label]) if (tp[label] + fn[label]) else 0.0
        f1 = 2 * p * r / (p + r) if (p + r) else 0.0
        per_label[label] = {"precision": round(p, 4), "recall": round(r, 4),
                            "f1": round(f1, 4), "support": support[label]}
        f1s.append(f1)

    macro = round(sum(f1s) / len(f1s), 4) if f1s else 0.0
    return {"macro_f1": macro, "per_label": per_label}
