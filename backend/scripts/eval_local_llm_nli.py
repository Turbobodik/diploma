"""Evaluate LocalLlamaNLIClassifier on the 24-pair adversarial edge-case benchmark."""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

from app.ml.local_llm import LocalLlamaNLIClassifier, LocalLlamaRuntime
from app.ml.nli import StubNLIClassifier

LABELS = ("entailment", "contradiction", "neutral")


def compute_metrics(y_true: list[str], y_pred: list[str]) -> dict:
    per_class: dict[str, dict[str, float]] = {}
    f1s: list[float] = []
    for lbl in LABELS:
        tp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == lbl and p == lbl)
        fp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t != lbl and p == lbl)
        fn = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == lbl and p != lbl)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        per_class[lbl] = {
            "precision": round(prec, 3),
            "recall": round(rec, 3),
            "f1": round(f1, 3),
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }
        f1s.append(f1)
    acc = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == p) / max(1, len(y_true))
    return {
        "accuracy": round(acc, 3),
        "macro_f1": round(sum(f1s) / len(f1s), 3),
        "per_class": per_class,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark LocalLlamaNLIClassifier on edge-case NLI pairs")
    parser.add_argument("--model", required=True, help="Path to local GGUF model file")
    parser.add_argument(
        "--dataset",
        default=str(Path(__file__).resolve().parents[1] / "tests" / "eval_nli_edge_cases.jsonl"),
        help="Path to JSONL benchmark file",
    )
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--n-ctx", type=int, default=1024)
    parser.add_argument("--min-conf", type=float, default=0.70)
    args = parser.parse_args()

    rows = [json.loads(line) for line in Path(args.dataset).read_text(encoding="utf-8").splitlines() if line.strip()]
    runtime = LocalLlamaRuntime(args.model, n_ctx=args.n_ctx, n_threads=args.threads)
    nli = LocalLlamaNLIClassifier(
        runtime=runtime,
        fallback=StubNLIClassifier(),
        min_verdict_confidence=args.min_conf,
    )

    y_true: list[str] = []
    y_pred: list[str] = []
    by_cat: dict[str, Counter] = defaultdict(Counter)
    t_all = time.perf_counter()

    preds = nli.predict_batch([(row["passage"], row["claim"]) for row in rows])
    for row, pred in zip(rows, preds, strict=True):
        y_true.append(row["label"])
        y_pred.append(pred.label)
        ok = pred.label == row["label"]
        by_cat[row["category"]]["total"] += 1
        by_cat[row["category"]]["ok"] += int(ok)
        status = "OK  " if ok else "FAIL"
        print(
            f"[{row['id']:6s}] {status} cat={row['category']:20s} exp={row['label']:13s} "
            f"got={pred.label:13s} score={pred.score:.2f}",
            flush=True,
        )

    metrics = compute_metrics(y_true, y_pred)
    print("\n=== SUMMARY ===")
    print(f"Elapsed:  {time.perf_counter() - t_all:.1f}s ({len(rows)} pairs)")
    print(f"Accuracy: {metrics['accuracy']:.3f} ({sum(t == p for t, p in zip(y_true, y_pred, strict=True))}/{len(rows)})")
    print(f"Macro-F1: {metrics['macro_f1']:.3f}")
    for lbl in LABELS:
        c = metrics["per_class"][lbl]
        print(
            f"  {lbl:13s}: P={c['precision']:.3f} R={c['recall']:.3f} F1={c['f1']:.3f} "
            f"(tp={c['tp']} fp={c['fp']} fn={c['fn']})"
        )
    print("\n=== BY CATEGORY ===")
    for cat, cnt in by_cat.items():
        print(f"  {cat:22s}: {cnt['ok']}/{cnt['total']}")


if __name__ == "__main__":
    main()
