"""Train a state-value model from SpireNet pwin labels (offline, meta-train only)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--train-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--val-seeds", nargs="+", type=int, required=True)
    parser.add_argument("--epochs", type=int, default=300)
    parser.add_argument("--lr", type=float, default=0.0015)
    parser.add_argument("--hidden1", type=int, default=128)
    parser.add_argument("--hidden2", type=int, default=64)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    from spire_rsi.splits import load_data_splits

    allowed = set(load_data_splits().seeds("meta_train"))
    if not set(args.train_seeds) <= allowed or not set(args.val_seeds) <= allowed:
        raise SystemExit("value model must use meta-train seeds only")
    data = np.load(args.data)
    state = data["state"].astype(np.float32)
    pwin = data["pwin"].astype(np.float32)
    seeds = data["seeds"]
    train = np.isin(seeds, args.train_seeds)
    val = np.isin(seeds, args.val_seeds)
    if not train.any() or not val.any():
        raise SystemExit("empty value train/validation split")
    mean = state[train].mean(axis=0)
    std = state[train].std(axis=0)
    std = np.where(std < 1e-6, 1.0, std)
    x = (state - mean) / std
    torch.manual_seed(args.seed)
    model = nn.Sequential(
        nn.Linear(state.shape[1], args.hidden1),
        nn.ReLU(),
        nn.Dropout(args.dropout),
        nn.Linear(args.hidden1, args.hidden2),
        nn.ReLU(),
        nn.Dropout(args.dropout),
        nn.Linear(args.hidden2, 1),
        nn.Sigmoid(),
    )
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, weight_decay=0.001)
    loss_fn = nn.BCELoss()
    xt = torch.from_numpy(x[train])
    yt = torch.from_numpy(pwin[train])[:, None]
    xv = torch.from_numpy(x[val])
    yv = torch.from_numpy(pwin[val])[:, None]
    best_loss = float("inf")
    best_state = None
    best_epoch = -1
    for epoch in range(args.epochs):
        model.train()
        optimizer.zero_grad()
        pred = model(xt)
        loss = loss_fn(pred, yt)
        loss.backward()
        optimizer.step()
        model.eval()
        with torch.no_grad():
            vp = model(xv)
            vloss = float(loss_fn(vp, yv))
            mae = float((vp - yv).abs().mean())
        if vloss < best_loss:
            best_loss = vloss
            best_epoch = epoch
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        if epoch % 50 == 0 or epoch == args.epochs - 1:
            print(
                f"epoch={epoch} train_loss={float(loss):.4f} "
                f"val_loss={vloss:.4f} val_mae={mae:.4f}"
            )
    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        vp = model(xv)
        vloss = float(loss_fn(vp, yv))
        mae = float((vp - yv).abs().mean())
        corr = float(np.corrcoef(vp.numpy().ravel(), yv.numpy().ravel())[0, 1])
    layers = [m for m in model if isinstance(m, nn.Linear)]
    payload = {
        "version": "state-value-v1",
        "kind": "COMBAT_VALUE",
        "train_split": "meta-train",
        "validation_split": "meta-train",
        "evaluation_split_untouched": "meta-val",
        "width": int(state.shape[1]),
        "hidden1": args.hidden1,
        "hidden2": args.hidden2,
        "normalization": {"mean": mean.tolist(), "std": std.tolist()},
        "weights": [layer.weight.detach().cpu().numpy().tolist() for layer in layers],
        "biases": [layer.bias.detach().cpu().numpy().tolist() for layer in layers],
        "train_seeds": args.train_seeds,
        "val_seeds": args.val_seeds,
        "best_epoch": best_epoch,
        "val_loss": vloss,
        "val_mae": mae,
        "val_corr": corr,
        "mean_pwin": float(pwin.mean()),
    }
    Path(args.out).write_text(json.dumps(payload), encoding="utf-8")
    print(
        f"saved {args.out} best_epoch={best_epoch} val_loss={vloss:.4f} "
        f"val_mae={mae:.4f} val_corr={corr:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
