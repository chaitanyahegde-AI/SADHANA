"""Turn the Our Story clips into scroll frames for the website (free, runs locally).

  python scripts/build_story_frames.py            both versions that have all 4 clips
  python scripts/build_story_frames.py desktop

For each version it:
  * joins clip1..clip4 in order, dropping the repeated frames where one clip ends
    and the next begins (each clip starts on the still the previous one ended on)
  * picks about 150 evenly spaced frames and saves them as WebP under 80 KB
  * saves the 5 stills as WebP too (shown instead when reduced motion is on)
  * writes static/story/manifest.json, which the page reads

Needs ffmpeg and Pillow.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

ROOT = Path(__file__).resolve().parent.parent
FRAMES = 150
MAX_BYTES = 80 * 1024
SIZES = {"desktop": (1280, 720), "mobile": (720, 1280)}
CLIP_SIZE = {"desktop": (1920, 1080), "mobile": (1080, 1920)}
DUP_LIMIT = 2.0      # mean pixel difference (0-255) below which two frames count as the same


def webp_under(im, limit, start=80, floor=40):
    for q in range(start, floor - 1, -5):
        buf = BytesIO()
        im.save(buf, "WEBP", quality=q, method=6)
        if buf.tell() <= limit:
            return buf.getvalue()
    return buf.getvalue()


def diff(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(a, b).convert("L")).mean)


def extract(clip, size, out_dir, prefix):
    w, h = size
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(clip),
         "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}",
         str(out_dir / f"{prefix}_%04d.png")],
        check=True)
    return sorted(out_dir.glob(f"{prefix}_*.png"))


def build(version, story_dir, out_dir):
    clips = [story_dir / "clips" / version / f"clip{n}_{n}to{n + 1}.mp4" for n in (1, 2, 3, 4)]
    missing = [c.name for c in clips if not c.exists()]
    if missing:
        print(f"{version}: skipped, missing {', '.join(missing)}")
        return None
    size = SIZES[version]
    dest = out_dir / version
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        ordered, dropped = [], 0
        for k, clip in enumerate(clips, 1):
            frames = extract(clip, size, tmp, f"c{k}")
            if ordered:
                last = Image.open(ordered[-1]).convert("RGB")
                cut = 0   # at most 6 per join, so a slow start is never trimmed away
                while frames and cut < 6 and diff(last, Image.open(frames[0]).convert("RGB")) < DUP_LIMIT:
                    frames.pop(0)
                    cut += 1
                dropped += cut
            ordered += frames
        n = len(ordered)
        count = min(FRAMES, n)
        picks = [round(i * (n - 1) / (count - 1)) for i in range(count)] if count > 1 else [0]
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        biggest = 0
        for i, idx in enumerate(picks, 1):
            data = webp_under(Image.open(ordered[idx]).convert("RGB"), MAX_BYTES)
            (dest / f"f{i:03d}.webp").write_bytes(data)
            biggest = max(biggest, len(data))
    stills = 0
    for s in range(1, 6):
        src = story_dir / "stills" / version / f"still{s}_{CLIP_SIZE[version][0]}x{CLIP_SIZE[version][1]}.jpg"
        if src.exists():
            im = Image.open(src).convert("RGB").resize(size, Image.LANCZOS)
            (dest / f"still{s}.webp").write_bytes(webp_under(im, 160 * 1024, start=82))
            stills += 1
    print(f"{version}: {n} frames joined ({dropped} repeated frames dropped at the joins), "
          f"{count} saved, largest {biggest // 1024} KB, {stills} stills")
    return {"count": count, "w": size[0], "h": size[1], "stills": stills}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("versions", nargs="*", choices=["desktop", "mobile"], help="default: both")
    p.add_argument("--story-dir", default=str(ROOT / "story"))
    p.add_argument("--out-dir", default=str(ROOT / "static" / "story"))
    a = p.parse_args(argv)
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is not installed.")
    story_dir, out_dir = Path(a.story_dir), Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    for v in a.versions or ["desktop", "mobile"]:
        info = build(v, story_dir, out_dir)
        if info:
            manifest[v] = info
    if manifest:
        manifest["rev"] = max(int(manifest.get("rev", 0)) + 1, 1)
        manifest_path.write_text(json.dumps(manifest, indent=2))
        print(f"Wrote {manifest_path.relative_to(ROOT) if manifest_path.is_relative_to(ROOT) else manifest_path}")


if __name__ == "__main__":
    main()
