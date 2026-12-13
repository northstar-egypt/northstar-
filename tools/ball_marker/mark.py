"""Mark the ball by hand in SoccerTrack frames, to grade and teach the ball detector.

Lead (needs the repo's vision venv and the clips in D:/northstar-data/vision/soccertrack2):

    python tools/ball_marker/mark.py prepare --data D:/northstar-data/vision/soccertrack2 \
        --out D:/northstar-data/vision/ball_marking_team --count 420 --clips 117093,118575
    python tools/ball_marker/mark.py split --out D:/northstar-data/vision/ball_marking_team --people 8
    python tools/ball_marker/mark.py merge --out D:/northstar-data/vision/ball_marking_team \
        returned/*.csv

Anyone marking (plain Python 3.9+, nothing to install), from inside an unzipped batch folder:

    python mark.py mark --out .          (or double-click start_marking.bat on Windows)

`prepare` picks frames where the answer key puts the ball within 1.5 m of a player's feet (the
moments the detector misses), at least one second apart, and cuts a zoomed picture around each
(plus one 4 frames before and after, to see the ball move). `split` deals them into one zip per
person, with a few shared pictures everyone marks so we can check we agree. `merge` joins the
returned marks files into one marks.csv and prints how well people agreed.

`mark` opens a page in your browser that shows the pictures one at a time. Click the ball's centre.
    N  ball not visible (hidden, blurred into a foot)      O  ball out of play / not on screen
    1  show 4 frames earlier   3  show 4 frames later   2  back to the frame being marked
    H  hide or show the hint ring (where the answer key roughly puts the ball, often 20 px off)
    B  back one picture (to fix a mistake)
Every answer is saved at once to marks.csv, so you can close the tab and come back any time
(stop the page with Ctrl+C in the terminal).

The pictures and marks are video data and stay outside the repository. Never commit them.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
from pathlib import Path

# clip -> (half, first frame of the clip inside that half). Not documented by SoccerTrack: found by
# sliding the hand-drawn players along the answer-key ball until they stand on it at event frames.
# On the three clips graded before (true start 9000) the search lands 3 to 7 frames early, so its
# answers are rounded to the nearest second. Starts differ per clip.
CLIPS = {
    "117092": (1, 9000), "117093": (1, 0), "118575": (1, 6000), "118576": (2, 9000), "118577": (1, 9000),
    "118578": (2, 9000), "128057": (1, 0), "128058": (1, 5950), "132831": (1, 0), "132877": (1, 9000),
}
CROP_W, CROP_H, ZOOM = 640, 360, 2.25
CONTEXT = 4
MARK_FIELDS = ["clip", "frame", "status", "x", "y"]


def player_feet(mot_txt: Path, step: int = 5) -> dict[int, list[tuple[float, float]]]:
    """Feet (bottom centre of each hand-drawn box) per frame, every `step` frames."""
    out: dict[int, list[tuple[float, float]]] = {}
    with mot_txt.open(encoding="utf-8") as handle:
        for row in csv.reader(handle):
            f = int(float(row[0]))
            if f % step == 0:
                x, y, w, h = map(float, row[2:6])
                out.setdefault(f, []).append((x + w / 2, y + h))
    return out


def prepare(data: Path, out: Path, count: int, clips: list[str], gap: int = 25, seed: int = 7) -> None:
    import cv2
    import numpy as np

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from scipy.spatial import cKDTree

    from ml.vision.evaluate_ball import read_ball_track
    from ml.vision.pitch import PitchMap

    rng = random.Random(seed)
    (out / "crops").mkdir(parents=True, exist_ok=True)
    picked, sizes = [], {}
    per_clip = count // len(clips)
    for clip in clips:
        half, start = CLIPS[clip]
        pm = PitchMap.from_file(data / "raw" / f"{clip}_keypoints.json")
        track = read_ball_track(data / "answer_key" / f"{clip}_{['1st', '2nd'][half - 1]}_ball.npz")
        cap = cv2.VideoCapture(str(data / f"{clip}.mp4"))
        width, height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        feet_by_frame = player_feet(data / f"{clip}.txt")
        ys = [y for pts in feet_by_frame.values() for _, y in pts]
        # hint grid: only the band where players stand (the sky maps to nonsense metres)
        gx, gy = np.meshgrid(np.arange(0, width, 2), np.arange(max(min(ys) - 150, 0), min(max(ys) + 50, height), 2))
        grid = np.stack([gx.ravel(), gy.ravel()], 1)
        tree = cKDTree(pm.to_metres(grid))
        sizes[clip] = (width, height)
        near_feet = []
        for f, pts in sorted(feet_by_frame.items()):
            if f + start not in track:
                continue
            ball = np.array(track[f + start])
            if np.hypot(*(pm.to_metres(np.array(pts)) - ball).T).min() <= 1.5:
                near_feet.append((f, grid[tree.query(ball)[1]]))
        rng.shuffle(near_feet)
        chosen: list[int] = []
        for f, hint in near_feet:
            if len(chosen) == per_clip:
                break
            if all(abs(f - g) >= gap for g in chosen):
                chosen.append(f)
                picked.append((clip, f, int(hint[0]), int(hint[1])))
        print(f"{clip}: {len(near_feet)} frames with the ball at someone's feet, picked {len(chosen)}")
    picked.sort()
    rows = []
    for clip in clips:
        cap = cv2.VideoCapture(str(data / f"{clip}.mp4"))
        for c, f, hx, hy in [p for p in picked if p[0] == clip]:
            width, height = sizes[clip]
            x0 = int(np.clip(hx - CROP_W // 2, 0, width - CROP_W))
            y0 = int(np.clip(hy - CROP_H // 2, 0, height - CROP_H))
            for tag, g in (("a", f - CONTEXT), ("m", f), ("b", f + CONTEXT)):
                cap.set(cv2.CAP_PROP_POS_FRAMES, max(g, 0))
                ok, img = cap.read()
                if ok:
                    cv2.imwrite(str(out / "crops" / f"{c}_{f}_{tag}.jpg"), img[y0:y0 + CROP_H, x0:x0 + CROP_W],
                                [cv2.IMWRITE_JPEG_QUALITY, 95])
            rows.append({"clip": c, "frame": f, "x0": x0, "y0": y0, "hint_x": hx, "hint_y": hy})
    write_rows(out / "frames.csv", rows)
    print(f"{len(rows)} pictures ready in {out}")


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_rows(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def read_marks(path: Path) -> dict[tuple[str, int], dict]:
    if not path.exists():
        return {}
    return {(r["clip"], int(r["frame"])): r for r in read_rows(path)}


def write_marks(path: Path, marks: dict[tuple[str, int], dict]) -> None:
    write_rows(path, [marks[k] for k in sorted(marks)], MARK_FIELDS)


def split(out: Path, people: int, overlap: int = 10, seed: int = 7) -> None:
    """One zip per person: their share of the pictures, plus `overlap` pictures everyone marks."""
    rows = read_rows(out / "frames.csv")
    rng = random.Random(seed)
    rng.shuffle(rows)
    shared, rest = rows[:overlap], rows[overlap:]
    batches = out / "batches"
    batches.mkdir(exist_ok=True)
    for k in range(people):
        name = f"batch_{k + 1}"
        folder = batches / name
        if folder.exists():
            shutil.rmtree(folder)
        (folder / "crops").mkdir(parents=True)
        mine = sorted(shared + rest[k::people], key=lambda r: (r["clip"], int(r["frame"])))
        rng.shuffle(mine)  # shared pictures are not all at the start
        write_rows(folder / "frames.csv", mine)
        for r in mine:
            for tag in "amb":
                src = out / "crops" / f"{r['clip']}_{r['frame']}_{tag}.jpg"
                if src.exists():
                    shutil.copy2(src, folder / "crops" / src.name)
        shutil.copy2(Path(__file__), folder / "mark.py")
        (folder / "start_marking.bat").write_text(
            '@echo off\r\ncd /d "%~dp0"\r\npython mark.py mark --out .\r\npause\r\n', encoding="ascii")
        zip_path = shutil.make_archive(str(batches / name), "zip", folder)
        print(f"{name}: {len(mine)} pictures ({len(shared)} shared) -> {zip_path}")


def merge(out: Path, files: list[Path], agree_px: float = 6.0) -> None:
    """Join marks files. A picture marked by more than one person counts only if they agree (same
    answer, and for a ball clicks within `agree_px` pixels, then averaged); otherwise it is dropped."""
    by_key: dict[tuple[str, int], list[dict]] = {}
    for f in files:
        for key, row in read_marks(f).items():
            by_key.setdefault(key, []).append(row)
    merged, agree, disagree, gaps = {}, 0, [], []
    for key, rows in by_key.items():
        if len(rows) == 1:
            merged[key] = rows[0]
            continue
        statuses = {r["status"] for r in rows}
        if statuses == {"ball"}:
            xs = [float(r["x"]) for r in rows]
            ys = [float(r["y"]) for r in rows]
            gap = max(((a - b) ** 2 + (c - d) ** 2) ** 0.5 for a, c in zip(xs, ys) for b, d in zip(xs, ys))
            gaps.append(gap)
            if gap <= agree_px:
                merged[key] = {**rows[0], "x": round(sum(xs) / len(xs), 1), "y": round(sum(ys) / len(ys), 1)}
                agree += 1
                continue
        elif len(statuses) == 1:
            merged[key] = rows[0]
            agree += 1
            continue
        disagree.append((key, [(r["status"], r["x"], r["y"]) for r in rows]))
    write_marks(out / "marks.csv", merged)
    counts: dict[str, int] = {}
    for r in merged.values():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print(f"{len(merged)} pictures in {out / 'marks.csv'}: {counts}")
    shared = agree + len(disagree)
    if shared:
        print(f"Marked by more than one person: {shared}, agreed on {agree}, dropped {len(disagree)}.")
        if gaps:
            gaps.sort()
            print(f"Where all said ball, distance between clicks: median {gaps[len(gaps) // 2]:.1f} px, "
                  f"largest {gaps[-1]:.1f} px.")
        for key, answers in disagree:
            print(f"  disagree {key[0]} frame {key[1]}: {answers}")


PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Ball marker</title><style>
body{margin:0;background:#111;color:#eee;font:15px Segoe UI,Arial}#bar{padding:8px 12px;background:#000}
#wrap{position:relative;display:inline-block;cursor:crosshair}#img{display:block;width:1440px}
#hint{position:absolute;border:1px solid #fc0;border-radius:50%;width:180px;height:180px;pointer-events:none}
#mark{position:absolute;color:#0f0;font:bold 28px monospace;pointer-events:none;transform:translate(-50%,-50%)}
#keys{padding:8px 12px;color:#bbb}#btns{padding:8px 12px}button{font:15px Segoe UI,Arial;padding:6px 12px;margin-right:4px;cursor:pointer}b{color:#fff}</style></head><body>
<div id="bar"></div><div id="wrap"><img id="img"><div id="hint"></div><div id="mark">+</div></div>
<div id="btns"><button onclick="act('n')">N: not visible</button> <button onclick="act('o')">O: out of play</button> <button onclick="act('1')">1: earlier</button> <button onclick="act('2')">2: this frame</button> <button onclick="act('3')">3: later</button> <button onclick="act('h')">H: hint ring</button> <button onclick="act('b')">B: back</button></div>
<div id="keys"><b>Click the ball's centre.</b> &nbsp; <b>N</b> not visible &nbsp; <b>O</b> out of play &nbsp;
<b>1</b>/<b>2</b>/<b>3</b> 4 frames earlier / the frame to mark / 4 frames later &nbsp; <b>H</b> hint ring &nbsp; <b>B</b> back.
Every answer is saved at once; close the tab any time and come back.</div>
<script>
let items=[],marks={},i=0,view="m",hint=true;const Z=2.25,img=document.getElementById("img");
const key=r=>r.clip+"_"+r.frame;
async function load(){const d=await (await fetch("/items")).json();items=d.items;marks=d.marks;
 i=items.findIndex(r=>!(key(r) in marks));if(i<0)i=items.length;show()}
function show(){if(i>=items.length){document.getElementById("bar").textContent="All "+items.length+" done. Thank you! You can close this tab.";img.style.display="none";return}
 const r=items[i];img.src="/crop/"+key(r)+"_"+view+".jpg";
 const h=document.getElementById("hint");h.style.display=hint?"block":"none";
 h.style.left=((r.hint_x-r.x0)*Z-90)+"px";h.style.top=((r.hint_y-r.y0)*Z-90)+"px";
 const m=marks[key(r)],mk=document.getElementById("mark");
 if(m&&m.status=="ball"){mk.style.display="block";mk.style.left=((m.x-r.x0)*Z)+"px";mk.style.top=((m.y-r.y0)*Z)+"px"}else mk.style.display="none";
 const lab={a:"  |  showing 4 frames EARLIER (press 2)",b:"  |  showing 4 frames LATER (press 2)"}[view]||"";
 document.getElementById("bar").textContent=(i+1)+" / "+items.length+"   marked "+Object.keys(marks).length+"   clip "+r.clip+" frame "+r.frame+(m?"   (already: "+m.status+")":"")+lab}
async function save(a){const r=items[i];const m={clip:r.clip,frame:r.frame,...a};marks[key(r)]=m;
 await fetch("/mark",{method:"POST",body:JSON.stringify(m)});i++;view="m";show()}
img.onclick=e=>{if(view!="m")return;const r=items[i],b=img.getBoundingClientRect();
 save({status:"ball",x:+(r.x0+(e.clientX-b.left)/Z).toFixed(1),y:+(r.y0+(e.clientY-b.top)/Z).toFixed(1)})};
const CODES={KeyN:"n",KeyO:"o",KeyH:"h",KeyB:"b",Digit1:"1",Digit2:"2",Digit3:"3",Numpad1:"1",Numpad2:"2",Numpad3:"3"};
function act(k){if(i>=items.length&&k!="b")return;
 if(k=="n")save({status:"not_visible",x:"",y:""});else if(k=="o")save({status:"out_of_play",x:"",y:""});
 else if(k=="1"){view="a";show()}else if(k=="2"){view="m";show()}else if(k=="3"){view="b";show()}
 else if(k=="h"){hint=!hint;show()}else if(k=="b"){i=Math.max(i-1,0);view="m";img.style.display="block";show()}}
document.onkeydown=e=>{const k=CODES[e.code];if(k){e.preventDefault();act(k)}};  // by key position, so any keyboard layout works
load();
</script></body></html>"""


def mark(out: Path, port: int = 8766, open_browser: bool = True) -> None:
    """Serve the marking page on this computer only (127.0.0.1) and open it in the browser."""
    import threading
    import webbrowser
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    items = [{k: (v if k == "clip" else int(v)) for k, v in r.items()} for r in read_rows(out / "frames.csv")]
    marks_path = out / "marks.csv"
    marks = read_marks(marks_path)
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the console quiet
            pass

        def reply(self, body: bytes, kind: str, code: int = 200) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                self.reply(PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif self.path == "/items":
                body = {"items": items, "marks": {f"{c}_{f}": m for (c, f), m in marks.items()}}
                self.reply(json.dumps(body).encode(), "application/json")
            elif self.path.startswith("/crop/"):
                name = Path(self.path[len("/crop/"):]).name  # no folders: only files in crops/
                path = out / "crops" / name
                if path.suffix == ".jpg" and path.exists():
                    self.reply(path.read_bytes(), "image/jpeg")
                else:
                    self.reply(b"not found", "text/plain", 404)
            else:
                self.reply(b"not found", "text/plain", 404)

        def do_POST(self):
            if self.path != "/mark":
                return self.reply(b"not found", "text/plain", 404)
            m = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            if m.get("status") not in ("ball", "not_visible", "out_of_play"):
                return self.reply(b"bad status", "text/plain", 400)
            row = {"clip": str(m["clip"]), "frame": int(m["frame"]), "status": m["status"],
                   "x": m.get("x", ""), "y": m.get("y", "")}
            with lock:
                marks[(row["clip"], row["frame"])] = row
                write_marks(marks_path, marks)
            self.reply(b"ok", "text/plain")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"Ball marker running at {url} ({len(marks)} of {len(items)} already marked). "
          f"Marks are saved to {marks_path}. Press Ctrl+C here to stop.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--data", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--count", type=int, default=300)
    p.add_argument("--clips", default=",".join(CLIPS), help="comma-separated clip ids")
    p.add_argument("--gap", type=int, default=25, help="fewest frames between two pictures of a clip")
    s = sub.add_parser("split")
    s.add_argument("--out", required=True, type=Path)
    s.add_argument("--people", required=True, type=int)
    s.add_argument("--overlap", type=int, default=10, help="pictures everyone marks, to check agreement")
    g = sub.add_parser("merge")
    g.add_argument("--out", required=True, type=Path)
    g.add_argument("files", nargs="+", type=Path)
    m = sub.add_parser("mark")
    m.add_argument("--out", required=True, type=Path)
    m.add_argument("--port", type=int, default=8766)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        prepare(args.data, args.out, args.count, args.clips.split(","), args.gap)
    elif args.command == "split":
        split(args.out, args.people, args.overlap)
    elif args.command == "merge":
        merge(args.out, args.files)
    else:
        mark(args.out, args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
