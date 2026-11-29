import csv
from collections import defaultdict
from typing import Dict, Any, List, Tuple
from backend.app.ml.text_classifier import classifier

NYC_DESCRIPTOR_TO_CIVICINTEL = {
    "Pothole": "cat-pothole",
    "Street Light Out": "cat-streetlight",
    "Lamppost Missing": "cat-streetlight",
    "Catch Basin Clogged/Flooding (Use Comments)": "cat-drainage",
    "Sewer Backup (Use Comments)": "cat-drainage",
    "Manhole Overflow": "cat-drainage",
    "Sidewalk Condition": "cat-footpath",
    "Broken Sidewalk": "cat-footpath",
    "Trash": "cat-garbage",
    "Garbage": "cat-garbage",
    "Dump": "cat-garbage"
}

def run_classifier_evaluation(
    csv_path: str = "validation/data/raw/nyc_311_sample.csv"
) -> Dict[str, Any]:
    """
    Evaluates the in-process TF-IDF text classifier against real NYC 311 free-text descriptors.
    Reported strictly as a secondary benchmark with the circularity caveat documented.
    Also tracks abstention rate when classifier returns None (confidence < 0.50).
    """
    test_samples = []

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            desc = r.get("descriptor", "").strip()
            ctype = r.get("complaint_type", "").strip()
            if not desc or len(desc) < 5:
                continue

            # Map ground truth
            gt_cat = None
            for pattern, target in NYC_DESCRIPTOR_TO_CIVICINTEL.items():
                if pattern.lower() in desc.lower() or pattern.lower() in ctype.lower():
                    gt_cat = target
                    break

            if gt_cat:
                test_samples.append((desc, gt_cat))

    if not test_samples:
        return {"error": "No test samples found matching category criteria"}

    # Evaluate classifier
    total = len(test_samples)
    abstained_count = 0
    predictions = []

    classes = ["cat-pothole", "cat-garbage", "cat-drainage", "cat-streetlight", "cat-footpath", "cat-excavation"]
    tp = defaultdict(int)
    fp = defaultdict(int)
    fn = defaultdict(int)
    confusion = defaultdict(lambda: defaultdict(int))

    for text, true_cat in test_samples:
        pred_cat, confidence = classifier.predict(text)
        if pred_cat is None:
            abstained_count += 1
            pred_cat = "abstained"

        confusion[true_cat][pred_cat] += 1

        if pred_cat == true_cat:
            tp[true_cat] += 1
        else:
            if pred_cat in classes:
                fp[pred_cat] += 1
            fn[true_cat] += 1

    per_class_metrics = {}
    f1_list = []

    for c in classes:
        c_tp = tp[c]
        c_fp = fp[c]
        c_fn = fn[c]

        prec = c_tp / (c_tp + c_fp) if (c_tp + c_fp) > 0 else 0.0
        rec = c_tp / (c_tp + c_fn) if (c_tp + c_fn) > 0 else 0.0
        f1 = (2 * prec * rec) / (prec + rec) if (prec + rec) > 0 else 0.0

        per_class_metrics[c] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "support": c_tp + c_fn
        }
        if (c_tp + c_fn) > 0:
            f1_list.append(f1)

    macro_f1 = sum(f1_list) / len(f1_list) if f1_list else 0.0
    abstention_rate = abstained_count / total if total > 0 else 0.0

    return {
        "dataset": "NYC 311 free-text descriptors sample (secondary benchmark)",
        "total_test_samples": total,
        "abstention_count": abstained_count,
        "abstention_rate_pct": round(abstention_rate * 100.0, 2),
        "macro_f1": round(macro_f1, 4),
        "per_class_metrics": per_class_metrics,
        "circularity_caveat": (
            "Circular/Self-referential caveat: In 311 datasets, complaint descriptors frequently "
            "contain the explicit category keyword (e.g., 'Pothole in street', 'Street light out'), "
            "which inflates lexical keyword matching scores. This evaluation is presented strictly "
            "as a secondary reference. Primary zero-shot validation requires human-annotated field "
            "complaints via validation/data/classifier_hand_labelled_template.csv."
        )
    }
