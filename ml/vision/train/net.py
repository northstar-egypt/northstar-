"""The ball half of FootAndBall, as a PyTorch network we can train.

Follows FootAndBall (Komorowski, Kurzejamski, Sarwas, VISAPP 2020; MIT licence,
https://github.com/jac99/FootAndBall). The layer names match theirs, so their weights and ours load
into it. The player half is left out: we find players with YOLOX (detect.py).
Input: normalised RGB, sides a multiple of 32. Output: two scores (not ball, ball) per 4x4 px cell.
"""

from __future__ import annotations

from pathlib import Path

import torch
import torch.nn.functional as F
from torch import nn

BLOCKS = [[16], [32, 32], [32, 32], [64, 64], [64, 64]]  # channels; each block halves the picture
WIDTH = 32


class _Pyramid(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.layers = nn.ModuleList()
        channels = 3
        for block in BLOCKS:
            parts: list[nn.Module] = []
            for c in block:
                parts += [nn.Conv2d(channels, c, 3, padding=1, bias=False), nn.BatchNorm2d(c), nn.ReLU(inplace=True)]
                channels = c
            self.layers.append(nn.Sequential(*parts, nn.MaxPool2d(2, 2)))
        self.lateral_layers = nn.ModuleList(nn.Conv2d(b[-1], WIDTH, 1) for b in BLOCKS[1:])

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        levels = []
        for layer in self.layers:
            x = layer(x)
            levels.append(x)
        levels = levels[1:]
        out = self.lateral_layers[-1](levels[-1])
        for i in range(len(levels) - 2, -1, -1):  # from coarse to fine
            side = self.lateral_layers[i](levels[i])
            out = F.interpolate(out, size=side.shape[2:], mode="bilinear", align_corners=False) + side
        return out


class BallBranch(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.base_network = _Pyramid()
        self.ball_classifier = nn.Sequential(nn.Conv2d(WIDTH, WIDTH, 3, padding=1), nn.ReLU(inplace=True),
                                             nn.Conv2d(WIDTH, 2, 3, padding=1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.ball_classifier(self.base_network(x))


def load(path: Path | None) -> BallBranch:
    """A network with the weights in `path` (FootAndBall's own file or one of ours), or untrained."""
    net = BallBranch()
    if path is not None:
        state = torch.load(path, map_location="cpu", weights_only=True)
        net.load_state_dict({k: v for k, v in state.items() if not k.startswith("player_")})
    return net
