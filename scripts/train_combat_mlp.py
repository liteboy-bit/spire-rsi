"""Train a small masked-softmax MLP on SpireNet teacher decisions.

This is a static distillation prior for the low-level policy grid.  It reads the
same grouped feature dataset as the linear trainer and writes a small JSON
model that the grid can evaluate with NumPy.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from spire_rsi.splits import load_data_splits


class Scorer(nn.Module):
    def __init__(
        self, width: int, hidden1: int, hidden2: int, dropout: float = 0.0
    ) -> None:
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--train-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--val-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--epochs", type=int, default=800)
    parser.add_argument("--lr", type=float, default=0.002)
    parser.add_argument("--weight-decay", type=float, default=0.0001)
    parser.add_argument("--hidden1", type=int, default=128)
    parser.add_argument("--hidden2", type=int, default=64)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument(
        "--state-features",
        choices=["none", "v1"],
        default="none",
        help="append state-level features shared by all actions in a decision",
    )
    parser.add_argument(
        "--context-features",
        choices=["none", "group-v1"],
        default="none",
        help="add action-list context derived from the other legal actions",
    )
    parser.add_argument(
        "--entity-features",
        choices=["none", "entity-hash-v1"],
        default="none",
        help="append deterministic entity-identity hashes for COMBAT",
    )
    parser.add_argument(
        "--normalize-numeric",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="standardize the first 49 scalar/verb features using train-split stats",
    )
    parser.add_argument(
        "--select-metric",
        choices=["loss", "accuracy"],
        default="accuracy",
        help="checkpoint by validation loss or teacher-top1 accuracy",
    )
    args = parser.parse_args()
    allowed = set(load_data_splits().seeds("meta_train"))
    if not set(args.train_seeds) <= allowed or not set(args.val_seeds) <= allowed:
        raise SystemExit(
            "combat MLP training/validation must use meta-train seeds only so "
            "meta-val stays an untouched evaluation split"
        )
    if set(args.train_seeds) & set(args.val_seeds):
        raise SystemExit("train and validation seeds must be disjoint")
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    data = np.load(args.data)
    feature = data["feature"].astype(np.float32)
    mask = data["mask"].astype(bool)
    chosen = data["chosen"].astype(np.int64)
    probs = data["probs"].astype(np.float32)
    seeds = data["seeds"]
    train_rows = np.isin(seeds, args.train_seeds)
    val_rows = np.isin(seeds, args.val_seeds)
    if not train_rows.any() or not val_rows.any():
        raise SystemExit("empty train or validation split")

    state_features = args.state_features
    state_count = 0
    state = None
    if state_features != "none":
        from spire_rsi.llm.policy_grid import _COMBAT_STATE_COUNT

        if "state" not in data:
            raise SystemExit(
                f"{args.data} has no state array; collect a state-feature dataset first"
            )
        state = data["state"].astype(np.float32)
        if state.shape != (feature.shape[0], _COMBAT_STATE_COUNT):
            raise SystemExit(
                f"state array shape {state.shape}, expected "
                f"({feature.shape[0]}, {_COMBAT_STATE_COUNT})"
            )
        state_count = _COMBAT_STATE_COUNT

    entity_features = args.entity_features
    entity_count = 0
    entity = None
    if entity_features != "none":
        from spire_rsi.llm.entity_features import (
            ENTITY_FEATURE_COUNT,
            ENTITY_FEATURE_VERSION,
        )

        if entity_features != ENTITY_FEATURE_VERSION:
            raise SystemExit(f"unsupported entity feature version: {entity_features}")
        if "entity" not in data:
            raise SystemExit(
                f"{args.data} has no entity array; collect with --entity-features first"
            )
        entity = data["entity"].astype(np.float32)
        if entity.shape != (feature.shape[0], ENTITY_FEATURE_COUNT):
            raise SystemExit(
                f"entity array shape {entity.shape}, expected "
                f"({feature.shape[0]}, {ENTITY_FEATURE_COUNT})"
            )
        entity_count = ENTITY_FEATURE_COUNT

    context_features = args.context_features
    context_count = 0
    if state_count or context_features == "group-v1" or entity_count:
        from spire_rsi.llm.policy_grid import (
            _COMBAT_CONTEXT_COUNT,
            _COMBAT_DENSE_COUNT,
            combat_context_features,
        )

        dense = feature[:, :, :_COMBAT_DENSE_COUNT]
        buckets = feature[:, :, _COMBAT_DENSE_COUNT:]
        parts = [dense]
        if state_count:
            parts.append(np.repeat(state[:, None, :], feature.shape[1], axis=1))
        if context_features == "group-v1":
            context_count = _COMBAT_CONTEXT_COUNT
            context = np.zeros(
                (feature.shape[0], feature.shape[1], context_count), dtype=np.float32
            )
            for row in range(feature.shape[0]):
                valid = np.flatnonzero(mask[row])
                if valid.size:
                    context[row, valid] = combat_context_features(dense[row, valid])
            parts.append(context)
        if entity_count:
            assert entity is not None
            parts.append(np.repeat(entity[:, None, :], feature.shape[1], axis=1))
        parts.append(buckets)
        feature = np.concatenate(parts, axis=2)

    # The dense prefix is verbs, scalars, state features, then optional group
    # context; sparse card buckets stay binary and go last.
    numeric_count = 49 + state_count + context_count
    normalization: dict[str, object] | None = None
    if args.normalize_numeric:
        train_rows_flat = feature[train_rows].reshape(-1, feature.shape[-1])
        train_mask_flat = mask[train_rows].reshape(-1)
        valid_features = train_rows_flat[train_mask_flat]
        mean = valid_features[:, :numeric_count].mean(axis=0)
        std = valid_features[:, :numeric_count].std(axis=0)
        std = np.where(std < 1.0e-6, 1.0, std)
        normalization = {
            "count": numeric_count,
            "mean": mean.tolist(),
            "std": std.tolist(),
        }
        feature = feature.copy()
        feature[:, :, :numeric_count] = (
            feature[:, :, :numeric_count] - mean
        ) / std

    def tensors(rows: np.ndarray):
        x = torch.from_numpy(feature[rows])
        m = torch.from_numpy(mask[rows])
        y = torch.from_numpy(probs[rows])
        c = torch.from_numpy(chosen[rows])
        # Flatten action dimension, keep group identity for masked softmax.
        return (
            x.reshape(-1, feature.shape[-1]),
            m.reshape(-1),
            y.reshape(-1, y.shape[-1]),
            c.reshape(-1),
            x.shape[0],
            x.shape[1],
        )

    tx, tm, ty, tc, tn, tw = tensors(train_rows)
    vx, vm, vy, vc, vn, vw = tensors(val_rows)
    model = Scorer(feature.shape[-1], args.hidden1, args.hidden2, args.dropout)
    optimizer = torch.optim.Adam(
        model.parameters(), lr=args.lr, weight_decay=args.weight_decay
    )
    best_loss = float("inf")
    best_accuracy = -1.0
    best_state = None
    best_epoch = -1
    best_metric = float("inf")
    for epoch in range(args.epochs):
        model.train()
        optimizer.zero_grad()
        logits = model(tx).view(tn, tw)
        log_probs = masked_log_softmax(logits, tm.view(tn, tw))
        target = ty.view(tn, tw)
        target = target / target.sum(dim=-1, keepdim=True).clamp_min(1e-9)
        loss = -(target * log_probs).sum(dim=-1).mean()
        loss.backward()
        optimizer.step()
        if epoch % 25 == 0 or epoch == args.epochs - 1:
            model.eval()
            with torch.no_grad():
                vlogits = model(vx).view(vn, vw)
                vlogp = masked_log_softmax(vlogits, vm.view(vn, vw))
                target_v = vy.view(vn, vw)
                target_v = target_v / target_v.sum(dim=-1, keepdim=True).clamp_min(1e-9)
                vloss = -(target_v * vlogp).sum(dim=-1).mean().item()
                tidx = target_v.argmax(dim=-1)
                mask_flat = vm.view(vn, vw)
                valid = mask_flat.any(dim=-1)
                acc = ((vlogp.masked_fill(~mask_flat, -1e9).argmax(dim=-1) == tidx) & valid)
                acc = acc.float().mean().item()
            if args.select_metric == "accuracy":
                improved = acc > best_accuracy or (
                    abs(acc - best_accuracy) < 1.0e-12 and vloss < best_loss
                )
            else:
                improved = vloss < best_metric
            if improved:
                best_accuracy = max(best_accuracy, acc)
                best_loss = vloss
                best_metric = vloss if args.select_metric == "loss" else -acc
                best_epoch = epoch
                best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            print(
                f"epoch={epoch} train_loss={loss.item():.4f} "
                f"val_loss={vloss:.4f} val_acc={acc:.4f}",
                flush=True,
            )
    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        vlogits = model(vx).view(vn, vw)
        vlogp = masked_log_softmax(vlogits, vm.view(vn, vw))
        target_v = vy.view(vn, vw)
        target_v = target_v / target_v.sum(dim=-1, keepdim=True).clamp_min(1e-9)
        final_vloss = -(target_v * vlogp).sum(dim=-1).mean().item()
        top1 = vlogp.argmax(dim=-1)
        tidx = target_v.argmax(dim=-1)
        valid = vm.view(vn, vw).any(dim=-1)
        acc = ((top1 == tidx) & valid).float().mean().item()
    layers = [m for m in model.layers if isinstance(m, nn.Linear)]
    payload = {
        "version": (
            "combat-mlp-v4"
            if entity_features != "none"
            else (
                "combat-mlp-v3"
                if state_features != "none"
                else (
                    "combat-mlp-v2"
                    if context_features != "none"
                    else "combat-mlp-v1"
                )
            )
        ),
        "kind": "COMBAT",
        "context_features": (
            None if context_features == "none" else context_features
        ),
        "state_features": None if state_features == "none" else state_features,
        "entity_features": None if entity_features == "none" else entity_features,
        "train_split": "meta-train",
        "validation_split": "meta-train",
        "evaluation_split_untouched": "meta-val",
        "width": feature.shape[-1],
        "hidden1": args.hidden1,
        "hidden2": args.hidden2,
        "hyperparameters": {
            "hidden1": args.hidden1,
            "hidden2": args.hidden2,
            "dropout": args.dropout,
            "epochs": args.epochs,
            "lr": args.lr,
        },
        "normalization": normalization,
        "weights": [layer.weight.detach().cpu().numpy().tolist() for layer in layers],
        "biases": [layer.bias.detach().cpu().numpy().tolist() for layer in layers],
        "train_seeds": args.train_seeds,
        "val_seeds": args.val_seeds,
        "best_epoch": best_epoch,
        "val_acc": acc,
        "val_loss": final_vloss,
        "select_metric": args.select_metric,
    }
    Path(args.out).write_text(json.dumps(payload), encoding="utf-8")
    print(f"saved {args.out} width={payload['width']} best_epoch={best_epoch} val_acc={acc:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
