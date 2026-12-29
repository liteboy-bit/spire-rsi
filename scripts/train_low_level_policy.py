"""Train a per-decision-kind low-level candidate scorer from teacher data.

The input NPZ is produced by ``collect_teacher_all.py``.  Each decision group
contains the public candidate features, a legal-action mask, and the teacher's
full probability distribution.  The model is a masked-softmax MLP over the
candidate rows; it never sees the teacher's argmax as an input.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from spire_rsi.splits import load_data_splits


class Scorer(nn.Module):
    def __init__(self, width: int, hidden1: int, hidden2: int, dropout: float):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Linear(width, hidden1),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden1, hidden2),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden2, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.layers(x).squeeze(-1)


def masked_log_softmax(scores: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    scores = scores.masked_fill(~mask, -1e9)
    return torch.log_softmax(scores, dim=-1)


def _legal_target(
    probs: torch.Tensor,
    mask: torch.Tensor,
    chosen: torch.Tensor,
) -> torch.Tensor:
    width = probs.shape[1]
    legal = probs * mask.float()
    totals = legal.sum(dim=1, keepdim=True)
    target = legal / totals.clamp_min(1.0e-8)
    zero = totals.squeeze(1) <= 1.0e-8
    if zero.any():
        target[zero] = F.one_hot(chosen[zero], num_classes=width).float()
    return target


def _evaluate(
    model: Scorer,
    x: torch.Tensor,
    mask: torch.Tensor,
    probs: torch.Tensor,
    chosen: torch.Tensor,
    n: int,
    w: int,
) -> tuple[float, float]:
    model.eval()
    with torch.no_grad():
        scores = model(x).view(n, w)
        legal = mask.view(n, w)
        logp = masked_log_softmax(scores, legal)
        target = _legal_target(probs, legal, chosen)
        loss = -(target * logp).sum(dim=1).mean().item()
        pred = scores.masked_fill(~legal, -1e9).argmax(dim=1)
        accuracy = (pred == chosen).float().mean().item()
    return float(loss), float(accuracy)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--kind", default="auto")
    parser.add_argument("--out", required=True)
    parser.add_argument("--train-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--val-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--epochs", type=int, default=200)
    parser.add_argument("--hidden1", type=int, default=64)
    parser.add_argument("--hidden2", type=int, default=32)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--lr", type=float, default=1.0e-3)
    parser.add_argument("--weight-decay", type=float, default=1.0e-4)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--normalize", action="store_true")
    parser.add_argument("--state-features", choices=["auto", "none"], default="auto")
    parser.add_argument(
        "--entity-features", choices=["auto", "none"], default="auto"
    )
    parser.add_argument("--select-metric", choices=["loss", "accuracy"], default="loss")
    parser.add_argument("--skip-bias", type=float, default=0.0)
    parser.add_argument(
        "--action-context", choices=["none", "centered"], default="none"
    )
    parser.add_argument("--hard-target", action="store_true")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    allowed = set(load_data_splits().seeds("meta_train"))
    all_seeds = list(args.train_seeds) + list(args.val_seeds)
    rejected = [seed for seed in all_seeds if seed not in allowed]
    if rejected:
        raise SystemExit(
            "low-level policy training must use meta-train seeds only; rejected "
            f"non-meta-train seeds: {rejected}"
        )
    overlap = set(args.train_seeds) & set(args.val_seeds)
    if overlap:
        raise SystemExit(f"train and validation seeds overlap: {sorted(overlap)}")

    data = np.load(args.data, allow_pickle=False)
    feature = data["feature"].astype(np.float32)
    mask = data["mask"].astype(np.bool_)
    chosen = data["chosen"].astype(np.int64)
    probs = data["probs"].astype(np.float32)
    seeds = data["seeds"].astype(np.int32)
    if feature.ndim != 3:
        raise SystemExit(f"feature must be 3-D, got {feature.shape}")
    n, width, feature_dim = feature.shape
    if mask.shape != (n, width):
        raise SystemExit(f"mask shape {mask.shape} != {(n, width)}")
    if probs.shape != (n, width):
        raise SystemExit(f"probs shape {probs.shape} != {(n, width)}")
    if chosen.shape != (n,):
        raise SystemExit(f"chosen shape {chosen.shape} != {(n,)}")
    if args.hard_target:
        probs = np.zeros_like(probs)
        probs[np.arange(n), chosen] = 1.0

    kind = args.kind
    if kind == "auto":
        if "kind" not in data:
            raise SystemExit("data has no kind array; pass --kind explicitly")
        kind = str(data["kind"].item())
    feature_version = (
        str(data["feature_version"].item())
        if "feature_version" in data
        else "unknown"
    )

    state = None
    state_dim = 0
    if args.state_features == "auto" and "state" in data:
        state = data["state"].astype(np.float32)
        if state.shape[0] != n:
            raise SystemExit(
                f"state has {state.shape[0]} rows, expected {n}"
            )
        state_dim = int(state.shape[1])
    entity = None
    entity_dim = 0
    entity_feature_version = "none"
    if args.entity_features == "auto" and "entity" in data:
        entity = data["entity"].astype(np.float32)
        if entity.shape[0] != n:
            raise SystemExit(
                f"entity has {entity.shape[0]} rows, expected {n}"
            )
        entity_dim = int(entity.shape[1])
        if "entity_features" in data:
            entity_feature_version = str(data["entity_features"].item())

    parts = [feature]
    feature = np.concatenate(parts, axis=2)
    if args.action_context == "centered":
        counts = np.maximum(mask.sum(axis=1, keepdims=True), 1)
        mean = (feature.sum(axis=1, keepdims=True) / counts[..., None]).astype(
            feature.dtype, copy=False
        )
        centered = feature - mean
        feature = np.concatenate([feature, centered], axis=2)
    parts = [feature]
    if state is not None:
        parts.append(np.repeat(state[:, None, :], width, axis=1))
    if entity is not None:
        parts.append(np.repeat(entity[:, None, :], width, axis=1))
    feature = np.concatenate(parts, axis=2)
    input_dim = int(feature.shape[2])

    train_rows = np.flatnonzero(np.isin(seeds, args.train_seeds))
    val_rows = np.flatnonzero(np.isin(seeds, args.val_seeds))
    if train_rows.size == 0:
        raise SystemExit("no training decisions for the requested train seeds")
    if val_rows.size == 0:
        raise SystemExit(
            "no validation decisions for the requested validation seeds"
        )

    normalization: dict[str, object] | None = None
    if args.normalize:
        valid = feature[train_rows][mask[train_rows]]
        mean = valid.mean(axis=0)
        std = valid.std(axis=0)
        std = np.where(std < 1.0e-6, 1.0, std)
        normalization = {
            "mean": mean.tolist(),
            "std": std.tolist(),
        }
        feature = (feature - mean) / std

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    model = Scorer(input_dim, args.hidden1, args.hidden2, args.dropout)
    optimizer = torch.optim.Adam(
        model.parameters(), lr=args.lr, weight_decay=args.weight_decay
    )

    tx = torch.from_numpy(feature[train_rows])
    tm = torch.from_numpy(mask[train_rows])
    ty = torch.from_numpy(probs[train_rows])
    tc = torch.from_numpy(chosen[train_rows])
    train_n = int(tx.shape[0])

    vx = torch.from_numpy(feature[val_rows])
    vm = torch.from_numpy(mask[val_rows])
    vy = torch.from_numpy(probs[val_rows])
    vc = torch.from_numpy(chosen[val_rows])
    val_n = int(vx.shape[0])

    best_metric = float("inf")
    best_loss = float("inf")
    best_accuracy = -1.0
    best_epoch = -1
    best_state: dict[str, torch.Tensor] | None = None
    batch_size = max(1, int(args.batch_size))
    for epoch in range(args.epochs):
        model.train()
        permutation = torch.randperm(train_n)
        total_loss = 0.0
        batches = 0
        for start in range(0, train_n, batch_size):
            batch = permutation[start : start + batch_size]
            batch_n = int(batch.numel())
            xb = tx[batch].reshape(batch_n * width, input_dim)
            mb = tm[batch].reshape(batch_n * width)
            yb = ty[batch].reshape(batch_n, width)
            cb = tc[batch].reshape(batch_n)
            scores = model(xb).view(batch_n, width)
            legal = mb.view(batch_n, width)
            logp = masked_log_softmax(scores, legal)
            target = _legal_target(yb, legal, cb)
            loss = -(target * logp).sum(dim=1).mean()
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item())
            batches += 1
        val_loss, val_accuracy = _evaluate(
            model,
            vx.reshape(-1, input_dim),
            vm.reshape(-1),
            vy.reshape(-1, width),
            vc.reshape(-1),
            val_n,
            width,
        )
        metric = (
            -val_accuracy if args.select_metric == "accuracy" else val_loss
        )
        if metric < best_metric:
            best_metric = metric
            best_loss = val_loss
            best_accuracy = val_accuracy
            best_epoch = epoch
            best_state = {
                key: value.detach().clone()
                for key, value in model.state_dict().items()
            }
        if epoch % 10 == 0 or epoch == args.epochs - 1:
            print(
                f"epoch={epoch} train_loss={total_loss / max(1, batches):.4f} "
                f"val_loss={val_loss:.4f} val_acc={val_accuracy:.4f}",
                flush=True,
            )
    if best_state is None:
        raise SystemExit("training produced no validation result")
    model.load_state_dict(best_state)
    layers = [module for module in model.layers if isinstance(module, nn.Linear)]
    payload = {
        "version": "low-level-policy-v1",
        "kind": kind,
        "feature_version": feature_version,
        "feature_dim": feature_dim,
        "state_dim": state_dim,
        "entity_dim": entity_dim,
        "entity_features": entity_feature_version,
        "input_dim": input_dim,
        "hidden": [args.hidden1, args.hidden2],
        "dropout": args.dropout,
        "normalization": normalization,
        "skip_bias": args.skip_bias,
        "action_context": args.action_context,
        "hard_target": bool(args.hard_target),
        "weights": [
            layer.weight.detach().cpu().numpy().tolist() for layer in layers
        ],
        "biases": [
            layer.bias.detach().cpu().numpy().tolist() for layer in layers
        ],
        "train_seeds": list(args.train_seeds),
        "val_seeds": list(args.val_seeds),
        "train_decisions": int(train_rows.size),
        "val_decisions": int(val_rows.size),
        "best_epoch": best_epoch,
        "val_acc": best_accuracy,
        "val_loss": best_loss,
        "select_metric": args.select_metric,
        "lr": args.lr,
        "batch_size": batch_size,
    }
    Path(args.out).write_text(json.dumps(payload), encoding="utf-8")
    print(
        f"saved {args.out} kind={kind} width={input_dim} "
        f"best_epoch={best_epoch} val_acc={best_accuracy:.4f} "
        f"val_loss={best_loss:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
