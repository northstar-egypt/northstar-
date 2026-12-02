"""Every separate random stream in the generator has its own offset.

Two streams seeded alike draw the same random numbers: attrition and the football skills once
shared 7919, so release decisions repeated the skill draws."""

import re
from pathlib import Path


def test_stream_offsets_are_distinct():
    here = Path(__file__).resolve().parents[1]
    offsets = {}
    for path in here.glob("*.py"):
        for name, value in re.findall(r"^(_\w*STREAM_OFFSET)\s*=\s*(\d+)", path.read_text(encoding="utf-8"), re.M):
            offsets[f"{path.name}:{name}"] = int(value)
    assert len(offsets) >= 5
    assert len(set(offsets.values())) == len(offsets), offsets
