"""Teach the ball model on a folder of pictures from patches.py.

    python -m ml.vision.train.fit --patches patches --start kit/round1.pth --out my_model.pth

The defaults are round 7's recipe. It uses an NVIDIA card when PyTorch finds one, else the processor.
After every epoch it looks at the val pictures and keeps the epoch with the best (balls found minus
false alarms). That score only picks the epoch. The result to report comes from grade.py.
"""

from __future__ import annotations

import argparse
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from ml.vision.ballnet import CELL, MEAN, STD
from ml.vision.train.net import BallBranch, load

CROP = 256


def sample(img: np.ndarray, ball: np.ndarray, rng: np.random.Generator | None, night: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """One picture as the network sees it (3, 256, 256), and which 4x4 px cells hold the ball.
    With `rng` the crop, side and light are random (training); without, always the same (val)."""
    bx, by = float(ball[0]), float(ball[1])
    has_ball = bx >= 0
    height, width = img.shape[:2]
    if has_ball:  # keep the ball inside the crop
        lo_x, hi_x = max(0, int(bx) - CROP + 4), min(width - CROP, max(int(bx) - 4, 0))
        lo_y, hi_y = max(0, int(by) - CROP + 4), min(height - CROP, max(int(by) - 4, 0))
    else:
        lo_x, hi_x, lo_y, hi_y = 0, width - CROP, 0, height - CROP
    if rng is None:
        x0, y0 = (lo_x + hi_x) // 2, (lo_y + hi_y) // 2
    else:
        x0, y0 = int(rng.integers(lo_x, hi_x + 1)), int(rng.integers(lo_y, hi_y + 1))
    crop = img[y0:y0 + CROP, x0:x0 + CROP, ::-1].astype(np.float32) / 255  # BGR to RGB
    bx, by = bx - x0, by - y0
    if rng is not None:
        if rng.random() < 0.5:
            crop, bx = crop[:, ::-1], CROP - 1 - bx
        crop = np.clip(crop * rng.uniform(0.8, 1.2) + rng.uniform(-0.08, 0.08), 0, 1)
        if night and rng.random() < night:  # darker, less contrast
            crop = np.clip(crop ** rng.uniform(1.2, 1.8) * rng.uniform(0.45, 0.8), 0, 1)
        if rng.random() < 0.5:  # paint shirts whiter, so a white shirt is not taken for a ball
            r, g, b = crop[..., 0], crop[..., 1], crop[..., 2]
            kit = (g < np.maximum(r, b) + 0.02) & (crop.max(-1) > 0.25)
            a = rng.uniform(0.5, 1.0)
            crop = crop.copy()
            crop[kit] = crop[kit] * (1 - a) + a * np.clip(crop[kit].mean(-1, keepdims=True) * 1.6, 0.75, 1.0)
    cells = np.zeros((CROP // CELL, CROP // CELL), np.int64)
    if has_ball:
        cx, cy = int(bx // CELL), int(by // CELL)
        cells[max(cy - 1, 0):cy + 2, max(cx - 1, 0):cx + 2] = 1
    return ((crop - MEAN) / STD).transpose(2, 0, 1).astype(np.float32), cells


def loss_fn(logits: torch.Tensor, cells: torch.Tensor, ratio: int = 3) -> torch.Tensor:
    """Cross entropy on the ball cells and, for each, the `ratio` empty cells it got most wrong.
    Almost every cell is empty, so counting them all would teach it to never see a ball."""
    logits = logits.permute(0, 2, 3, 1).reshape(len(cells), -1, 2)
    cells = cells.view(len(cells), -1)
    with torch.no_grad():
        wrong = -F.log_softmax(logits, 2)[:, :, 0]
        ball = cells > 0
        wrong[ball] = -math.inf
        order = wrong.sort(1, descending=True)[1].sort(1)[1]
        used = ball | (order < ball.sum(1, keepdim=True).clamp(min=1) * ratio)
    return F.cross_entropy(logits[used], cells[used], reduction="sum") / max(int(ball.sum()), 1)


@torch.no_grad()
def evaluate(net: BallBranch, images: np.ndarray, balls: np.ndarray, idx: np.ndarray, device: str) -> tuple[float, float]:
    """Share of val balls found, and share of val pictures without a ball where it saw one."""
    net.eval()
    hits = alarms = with_ball = 0
    for k in range(0, len(idx), 32):
        batch = [sample(images[i], balls[i], None) for i in idx[k:k + 32]]
        x = torch.from_numpy(np.stack([b[0] for b in batch])).to(device)
        prob = torch.softmax(net(x), 1)[:, 1].cpu().numpy()
        for (_, cells), p in zip(batch, prob):
            y0, x0 = np.unravel_index(p.argmax(), p.shape)
            seen = p.max() >= 0.5
            if cells.any():
                with_ball += 1
                hits += bool(seen and cells[max(y0 - 1, 0):y0 + 2, max(x0 - 1, 0):x0 + 2].any())
            else:
                alarms += bool(seen)
    return hits / max(with_ball, 1), alarms / max(len(idx) - with_ball, 1)


def fit(patches: Path, start: Path | None, out: Path, epochs: int = 15, night: float = 0.0, lr: float = 3e-4,
        batch: int = 16, seed: int = 0, device: str | None = None) -> list[dict]:
    images = np.load(patches / "images.npy", mmap_mode="r")
    balls, val = np.load(patches / "balls.npy"), np.load(patches / "val.npy")
    train_idx, val_idx = np.nonzero(~val)[0], np.nonzero(val)[0]
    if not len(train_idx) or not (balls[val_idx, 0] >= 0).any():
        raise SystemExit("need train pictures, and val pictures with a ball, to pick the best epoch")
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    net = load(start).to(device)
    print(f"{len(train_idx)} train pictures ({int((balls[train_idx, 0] >= 0).sum())} with a ball), "
          f"{len(val_idx)} val, on {device}", flush=True)
    found, alarms = evaluate(net, images, balls, val_idx, device)
    print(f"before: val balls found {found:.3f}, false alarms {alarms:.3f}", flush=True)
    optimiser = torch.optim.Adam(net.parameters(), lr=lr)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimiser, max(epochs, 1))
    history, best = [], -math.inf
    for epoch in range(1, epochs + 1):
        net.train()
        t0, total, order = time.time(), 0.0, rng.permutation(train_idx)
        for k in range(0, len(order), batch):
            made = [sample(images[i], balls[i], rng, night) for i in order[k:k + batch]]
            x = torch.from_numpy(np.stack([m[0] for m in made])).to(device)
            cells = torch.from_numpy(np.stack([m[1] for m in made])).to(device)
            loss = loss_fn(net(x), cells)
            optimiser.zero_grad()
            loss.backward()
            optimiser.step()
            total += loss.item()
        schedule.step()
        found, alarms = evaluate(net, images, balls, val_idx, device)
        history.append({"epoch": epoch, "loss": total / (len(order) / batch), "found": found, "alarms": alarms})
        kept = found - alarms > best
        if kept:
            best = found - alarms
            torch.save({k: v.cpu() for k, v in net.state_dict().items()}, out)
        print(f"epoch {epoch}: loss {history[-1]['loss']:.3f}, val balls found {found:.3f}, "
              f"false alarms {alarms:.3f}, {time.time() - t0:.0f}s{', kept' if kept else ''}", flush=True)
    return history


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--patches", required=True, type=Path, help="folder written by patches.py cut")
    parser.add_argument("--start", type=Path, help="weights to start from (.pth); untrained when left out")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--epochs", type=int, default=15, help="0 only scores --start on the val pictures")
    parser.add_argument("--night", type=float, default=0.0, help="share of pictures to darken; round 7b used 0.3")
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--device", help="cuda or cpu; picked for you when left out")
    parser.add_argument("--threads", type=int, help="processor threads; fewer keeps the PC usable")
    args = parser.parse_args(argv)
    if args.threads:
        torch.set_num_threads(args.threads)
    fit(args.patches, args.start, args.out, args.epochs, args.night, args.lr, seed=args.seed, device=args.device)
    if args.epochs:
        print(f"best epoch -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
