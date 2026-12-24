"""Turn trained weights (.pth) into the ONNX file that ballnet.py runs without PyTorch.

    python -m ml.vision.train.export --weights my_model.pth --out my_model.onnx

It then runs both on the same noise and stops if they disagree.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import torch
from torch import nn

from ml.vision.train.net import load


class _Probability(nn.Module):
    def __init__(self, net: nn.Module) -> None:
        super().__init__()
        self.net = net

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return torch.softmax(self.net(x), dim=1)[:, 1]


def export(weights: Path, out: Path) -> float:
    """Writes `out`; returns the largest difference between the two, which must stay under 1e-4."""
    import onnxruntime as ort

    net = _Probability(load(weights)).eval()
    torch.onnx.export(net, (torch.randn(1, 3, 640, 640),), str(out), input_names=["image"], output_names=["ball"],
                      dynamic_axes={"image": {2: "h", 3: "w"}, "ball": {1: "h4", 2: "w4"}},
                      opset_version=17, dynamo=False)
    x = torch.randn(1, 3, 384, 512, generator=torch.Generator().manual_seed(0))  # another size on purpose
    with torch.no_grad():
        ours = net(x).numpy()
    session = ort.InferenceSession(str(out), providers=["CPUExecutionProvider"])
    gap = float(np.abs(session.run(None, {"image": x.numpy()})[0] - ours).max())
    if gap > 1e-4:
        raise SystemExit(f"the ONNX file disagrees with PyTorch by {gap:.2g}; do not use it")
    return gap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--weights", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    gap = export(args.weights, args.out)
    print(f"{args.out}: same answers as PyTorch (largest difference {gap:.1g})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
