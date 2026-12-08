#!/usr/bin/env python3
"""Pixel check: does the caption clear the device frame?

The caption box is a fixed rectangle and the caption sits at z-index 4, above the
device (z-index 3). So a headline that wraps one line too many does not clip — it
prints **on top of the screenshot**. Nothing in the build catches this; the only
reliable signal is the pixels.

This scans rows top-down and reports where the ink of the caption ends relative to
where the device starts:

  * a "device band" row  = the majority of the row is dark (the chassis / screen)
  * an "ink" row         = some but not most of the row is dark (text on a light bg)

If the last ink row is at or below the device band, the caption overlaps the
screenshot → exit 1.

Usage
-----
    # Measure only: where does the caption ink end, as a share of height.
    python3 scripts/verify_caption_clearance.py out/beautified/iphone-17/1320x2868/en-US

    # Judge a `device-bottom` slide: give the device top for that layout.
    python3 scripts/verify_caption_clearance.py shot.jpg --device-top-ratio 0.248

    # No coordinate yet? --detect points at a candidate. It never passes or fails
    # anything, because a guessed edge is not evidence.
    python3 scripts/verify_caption_clearance.py out/ --detect

**Scope, stated honestly:** "caption must sit above the device" is only true for
`device-bottom`-style layouts. In `device-top` / `hero` / `two-devices` the caption is
*below* or *beside* the device, so an overlap verdict there is meaningless. That is why
the gate is opt-in per file, and why this script measures first and judges only when
told what to compare against.

Requires ImageMagick (`magick`) on PATH. No Python imaging dependency on purpose:
the skill already assumes ImageMagick for staging/QA.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

COLS = 64           # horizontal downsample; enough to tell "text" from "chassis"
INK = 0.03          # row carries text when at least this share of columns is dark
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def magick_bin() -> str:
    for name in ("magick", "convert"):
        try:
            subprocess.run([name, "-version"], capture_output=True, check=True)
            return name
        except (FileNotFoundError, subprocess.CalledProcessError):
            continue
    print("verify_caption_clearance: ImageMagick not found (need `magick`)", file=sys.stderr)
    raise SystemExit(2)


def image_size(binary: str, path: Path) -> tuple[int, int]:
    out = subprocess.run(
        [binary, "identify", "-format", "%w %h", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    w, h = out.split()
    return int(w), int(h)


def gray_rows(binary: str, path: Path, height: int) -> list[bytes]:
    raw = subprocess.run(
        [binary, str(path), "-colorspace", "Gray", "-scale", f"{COLS}x{height}!", "-depth", "8", "gray:-"],
        capture_output=True, check=True,
    ).stdout
    if len(raw) < COLS * height:
        raise RuntimeError(f"{path}: short read ({len(raw)} < {COLS * height})")
    return [raw[i * COLS:(i + 1) * COLS] for i in range(height)]


def dark_ratio(row: bytes, dark: int) -> float:
    return sum(1 for v in row if v < dark) / len(row)


def find_device_top(rows: list[bytes]) -> int | None:
    """Locate the top edge of the device frame.

    A device top is a *horizontal* edge: nearly every column across the middle of
    the canvas changes at once. Text produces strong edges too, but only on the
    columns a glyph stroke happens to cross, so the share of "columns that jumped"
    separates the two cleanly.

    Search window is 10%–55% of the height: below the caption's start, above the
    middle of the screen. Without a window the strongest edge in the image is often
    the device's bottom edge or a theme colour band.

    Pass `--device-top-ratio` when the layout is known — that is exact, this is not.
    """
    lo, hi = 16, 48            # middle half of the canvas, avoids rounded corners
    start, stop = int(len(rows) * 0.10), int(len(rows) * 0.55)
    for y in range(max(1, start), min(len(rows), stop)):
        cur, prev = rows[y][lo:hi], rows[y - 1][lo:hi]
        jumped = sum(1 for a, b in zip(cur, prev) if abs(a - b) > 25) / (hi - lo)
        if jumped >= 0.90:
            return y
    return None


def analyze(binary: str, path: Path, dark: int, forced_top: float | None, detect: bool) -> dict:
    width, height = image_size(binary, path)
    rows = gray_rows(binary, path, height)

    if forced_top is not None:
        device_top = int(round(forced_top * height))
        top_source = "arg"
    elif detect:
        device_top = find_device_top(rows)
        top_source = "heuristic" if device_top is not None else None
    else:
        device_top, top_source = None, None

    # Last row that still carries ink, scanned only above the device. There is no
    # "measure the whole image" mode on purpose: the device's own screen content is
    # full of dark pixels, so without a coordinate the number would be meaningless.
    caption_bottom = None
    limit = device_top if device_top is not None else height
    for y in range(limit):
        if dark_ratio(rows[y], dark) >= INK:
            caption_bottom = y

    result = {
        "file": str(path),
        "width": width,
        "height": height,
        "device_top": device_top,
        "device_top_source": top_source,
        "caption_bottom": caption_bottom,
        "clearance_px": None,
        "clearance_ratio": None,
        "has_device": device_top is not None,
    }
    if device_top is not None and caption_bottom is not None:
        clearance = device_top - caption_bottom
        result["clearance_px"] = clearance
        result["clearance_ratio"] = round(clearance / height, 4)

    if top_source is None:
        result["verdict"] = "need-ratio"
    elif top_source == "heuristic":
        # A guess is reported as a guess: it is a lead to look at, not a gate.
        result["verdict"] = "detected"
    elif caption_bottom is None:
        result["verdict"] = "skip-no-caption"
    elif result["clearance_px"] > 0:
        result["verdict"] = "pass"
    else:
        result["verdict"] = "overlap"
    return result


def collect(targets: list[str]) -> list[Path]:
    files: list[Path] = []
    for t in targets:
        p = Path(t).expanduser()
        if p.is_dir():
            files.extend(sorted(f for f in p.rglob("*") if f.suffix.lower() in IMAGE_SUFFIXES))
        elif p.is_file():
            files.append(p)
        else:
            print(f"verify_caption_clearance: no such path {p}", file=sys.stderr)
            raise SystemExit(2)
    return files


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("targets", nargs="+", help="image files or directories")
    ap.add_argument("--dark", type=int, default=90, help="gray threshold for 'dark' (default 90)")
    ap.add_argument("--device-top-ratio", type=float, default=None,
                    help="device top as a share of image height; only then is a verdict issued")
    ap.add_argument("--detect", action="store_true",
                    help="guess the device top from the image; results are leads, not a gate")
    ap.add_argument("--min-clearance-ratio", type=float, default=0.005,
                    help="required gap between caption ink and device, as a share of height (default 0.005)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.device_top_ratio is None and not args.detect:
        print("verify_caption_clearance: need --device-top-ratio <0..1> (the gate) "
              "or --detect (a lead, not a verdict).\n"
              "The device top is a fixed design value per layout — record it once, "
              "reuse it for the batch. See references/acceptance.md.",
              file=sys.stderr)
        return 2

    binary = magick_bin()
    files = collect(args.targets)
    if not files:
        print("verify_caption_clearance: nothing to check", file=sys.stderr)
        return 2

    results = []
    failures = 0
    for f in files:
        try:
            r = analyze(binary, f, args.dark, args.device_top_ratio, args.detect)
        except Exception as e:  # noqa: BLE001 - report and keep scanning the batch
            results.append({"file": str(f), "verdict": "error", "error": str(e)})
            failures += 1
            continue
        if r["verdict"] == "overlap":
            failures += 1
        elif r["verdict"] == "pass" and (r["clearance_ratio"] or 0) < args.min_clearance_ratio:
            r["verdict"] = "tight"
            failures += 1
        results.append(r)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for r in results:
            if r["verdict"] in ("need-ratio", "skip-no-caption", "detected"):
                print(f"{r['verdict']:<15} {r['file']}")
                continue
            if r["verdict"] == "error":
                print(f"error           {r['file']}: {r['error']}")
                continue
            print(
                f"{r['verdict']:<15} {r['file']}  "
                f"caption_bottom={r['caption_bottom']} device_top={r['device_top']} "
                f"gap={r['clearance_px']}px ({r['clearance_ratio']:.2%})"
            )
        print(f"\n{len(results)} image(s), {failures} failure(s)")
        if any(r["verdict"] == "detected" for r in results):
            print("note: `detected` rows used an estimated device top — re-run with "
                  "--device-top-ratio before treating them as evidence")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
