"""Train a compact linear combat grid from SpireNet greedy combat labels."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from spire_rsi.splits import load_data_splits


def softmax_masked(logits: np.ndarray, mask: np.ndarray) -> np.ndarray:
    masked = np.where(mask, logits, -1.0e30)
    shifted = masked - np.max(masked, axis=1, keepdims=True)
    exp = np.exp(shifted) * mask
    return exp / np.maximum(1.0e-12, np.sum(exp, axis=1, keepdims=True))


def target_distribution(
    probs: np.ndarray, chosen: np.ndarray, mask: np.ndarray
) -> np.ndarray:
    target = np.where(mask, np.maximum(0.0, probs), 0.0)
    sums = np.sum(target, axis=1, keepdims=True)
    fallback = np.zeros_like(target)
    fallback[np.arange(len(chosen)), chosen] = 1.0
    return np.where(sums > 1.0e-9, target / np.maximum(1.0e-12, sums), fallback)


def evaluate(
    w: np.ndarray,
    feature: np.ndarray,
    mask: np.ndarray,
    chosen: np.ndarray,
    target: np.ndarray,
) -> tuple[float, float]:
    logits = np.einsum("nwd,d->nw", feature, w)
    p = softmax_masked(logits, mask)
    prediction = np.argmax(np.where(mask, logits, -1.0e30), axis=1)
    accuracy = float(np.mean(prediction == chosen))
    loss = float(
        -np.mean(np.sum(target * np.log(np.maximum(1.0e-12, p)), axis=1))
    )
    return accuracy, loss


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--kind", default="COMBAT", choices=["COMBAT", "CARD_REWARD"])
    parser.add_argument("--train-seeds", nargs="+", type=int, default=None)
    parser.add_argument("--val-seeds", nargs="+", type=int, default=None)
    parser.add_argument("--epochs", type=int, default=400)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--lr", type=float, default=0.05)
    parser.add_argument("--l2", type=float, default=1.0e-4)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    allowed = set(load_data_splits().seeds("meta_train"))
    if not args.train_seeds or not args.val_seeds:
        raise SystemExit("pass explicit --train-seeds and --val-seeds")
    if not set(args.train_seeds) <= allowed or not set(args.val_seeds) <= allowed:
        raise SystemExit(
            "linear distillation must use meta-train seeds only so meta-val "
            "stays an untouched evaluation split"
        )
    if set(args.train_seeds) & set(args.val_seeds):
        raise SystemExit("train and validation seeds must be disjoint")
    data = np.load(args.data)
    feature = data["feature"].astype(np.float64)
    mask = data["mask"].astype(bool)
    chosen = data["chosen"].astype(np.int64)
    probs = data["probs"].astype(np.float64)
    seeds = data["seeds"].astype(np.int64)
    if args.train_seeds:
        train_rows = np.isin(seeds, args.train_seeds)
    else:
        train_rows = np.ones(len(seeds), dtype=bool)
    if args.val_seeds:
        val_rows = np.isin(seeds, args.val_seeds)
    else:
        val_rows = ~train_rows
    if not np.any(train_rows):
        raise RuntimeError("no training rows")
    target = target_distribution(probs, chosen, mask)
    dim = feature.shape[2]
    w = np.zeros(dim, dtype=np.float64)
    first_moment = np.zeros_like(w)
    second_moment = np.zeros_like(w)
    rng = np.random.default_rng(args.seed)
    train_indices = np.flatnonzero(train_rows)
    step = 0
    for epoch in range(args.epochs):
        permutation = rng.permutation(train_indices)
        epoch_loss = 0.0
        batches = 0
        for start in range(0, len(permutation), args.batch_size):
            batch = permutation[start : start + args.batch_size]
            x = feature[batch]
            m = mask[batch]
            y = target[batch]
            logits = np.einsum("nwd,d->nw", x, w)
            p = softmax_masked(logits, m)
            diff = (p - y) * m
            grad = np.einsum("nw,nwd->d", diff, x) / max(1, len(batch))
            grad += args.l2 * w
            epoch_loss += float(
                -np.mean(np.sum(y * np.log(np.maximum(1.0e-12, p)), axis=1))
            )
            batches += 1
            step += 1
            first_moment = 0.9 * first_moment + 0.1 * grad
            second_moment = 0.999 * second_moment + 0.001 * grad * grad
            m_hat = first_moment / (1.0 - 0.9**step)
            v_hat = second_moment / (1.0 - 0.999**step)
            w -= args.lr * m_hat / (np.sqrt(v_hat) + 1.0e-8)
        if epoch % 50 == 0 or epoch == args.epochs - 1:
            train_acc, train_loss = evaluate(
                w, feature[train_rows], mask[train_rows], chosen[train_rows], target[train_rows]
            )
            message = (
                f"epoch={epoch} train_acc={train_acc:.4f} "
                f"train_loss={train_loss:.4f} batch_loss={epoch_loss/max(1,batches):.4f}"
            )
            if np.any(val_rows):
                val_acc, val_loss = evaluate(
                    w,
                    feature[val_rows],
                    mask[val_rows],
                    chosen[val_rows],
                    target[val_rows],
                )
                message += f" val_acc={val_acc:.4f} val_loss={val_loss:.4f}"
            print(message, flush=True)
    slug = args.kind.lower().replace("_", "-")
    report = {
        "version": f"{slug}-linear-v1",
        "kind": args.kind,
        "feature_version": f"{slug}-features-v1",
        "dim": dim,
        "weights": [float(value) for value in w],
        "train_seeds": sorted(int(x) for x in np.unique(seeds[train_rows])),
        "val_seeds": sorted(int(x) for x in np.unique(seeds[val_rows])),
        "train_acc": evaluate(
            w, feature[train_rows], mask[train_rows], chosen[train_rows], target[train_rows]
        )[0],
        "val_acc": (
            evaluate(
                w,
                feature[val_rows],
                mask[val_rows],
                chosen[val_rows],
                target[val_rows],
            )[0]
            if np.any(val_rows)
            else None
        ),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    np.save(out.with_suffix(".npy"), w)
    print(f"saved {out} dim={dim} nonzero={int(np.sum(np.abs(w) > 1e-6))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
