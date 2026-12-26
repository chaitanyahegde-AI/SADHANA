"""Make the 4 Our Story clips from the 5 stills, free and offline (no AI video).

  python scripts/make_story_motion.py            desktop and mobile
  python scripts/make_story_motion.py desktop

Each clip starts exactly on still N and ends exactly on still N+1:
a slow push in towards the subject of still N, a soft dissolve, then a slow
settle out onto still N+1. The output names match generate_story.py, so
build_story_frames.py turns them into scroll frames the same way.

The mobile version is a tall window cut from the desktop stills around each
subject. It rewrites story/stills/mobile/stillN_1080x1920.jpg.
"""
import argparse
import shutil
import subprocess
import sys
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
STORY = ROOT / "story"
CLIP_SIZE = {"desktop": (1920, 1080), "mobile": (1080, 1920)}
RENDER = {"desktop": (1280, 720), "mobile": (720, 1280)}
FPS, SECONDS, ZOOM = 30, 5, 1.16

# Where the subject sits in each desktop still (x, y as a share of width/height).
FOCUS = {1: (0.24, 0.45), 2: (0.62, 0.42), 3: (0.50, 0.42), 4: (0.50, 0.62), 5: (0.27, 0.55)}
# Mobile: centre of the tall window at rest, and where it pans to as the clip leaves.
MOBILE_X = {1: 0.262, 2: 0.295, 3: 0.50, 4: 0.50, 5: 0.27}
MOBILE_PAN = {2: 0.80}  # from the bee across to the comb
# Mobile: extra plain sky (mirrored) so the whole bee fits in a tall frame.
MOBILE_SKY = {1: ("top", 0.25), 2: ("bottom", 0.23)}


def ease(t):
    t = min(max(t, 0), 1)
    return t * t * (3 - 2 * t)


def still_path(version, n):
    w, h = CLIP_SIZE[version]
    return STORY / "stills" / version / f"still{n}_{w}x{h}.jpg"


@lru_cache(maxsize=None)
def source(version, n):
    im = Image.open(still_path("desktop", n)).convert("RGB")
    if version == "mobile" and n in MOBILE_SKY:
        side, share = MOBILE_SKY[n]
        W, H = im.size
        extra = round(H * share)
        strip = im.crop((0, 0, W, extra) if side == "top" else (0, H - extra, W, H))
        tall = Image.new("RGB", (W, H + extra))
        tall.paste(ImageOps.flip(strip), (0, 0 if side == "top" else H))
        tall.paste(im, (0, extra if side == "top" else 0))
        im = tall
    return im


def view(version, n, zoom, size, pan=0.0):
    """Still `n` zoomed in towards its subject, resized to `size`."""
    im = source(version, n)
    W, H = im.size
    k = (zoom - 1) / (ZOOM - 1)
    fx, fy = FOCUS[n]
    if version == "desktop":
        rest, full = 0.5, W
    else:
        rest, full = MOBILE_X[n], H * 9 / 16
        fx = rest = rest + (MOBILE_PAN.get(n, rest) - rest) * pan
    cw, ch = full / zoom, H / zoom
    left = min(max((rest + (fx - rest) * k) * W - cw / 2, 0), W - cw)
    top = min(max((0.5 + (fy - 0.5) * k) * H - ch / 2, 0), H - ch)
    return im.resize(size, Image.BICUBIC, box=(left, top, left + cw, top + ch))


def frame(job):
    version, n, t = job
    size = RENDER[version]
    mix = ease((t - 0.35) / 0.3)                      # dissolve in the middle
    a = b = None
    if mix < 1:                                       # still N pushes in
        a = view(version, n, 1 + (ZOOM - 1) * ease(t / 0.7), size, ease(t / 0.6))
    if mix > 0:                                       # still N+1 settles out
        b = view(version, n + 1, ZOOM - (ZOOM - 1) * ease((t - 0.3) / 0.7), size)
    out = a if b is None else b if a is None else Image.blend(a, b, mix)
    return out.tobytes()


def make_clip(pool, version, n, dest):
    w, h = RENDER[version]
    total = FPS * SECONDS
    ff = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
         "-crf", "14", str(dest)], stdin=subprocess.PIPE)
    for data in pool.imap(frame, [(version, n, i / (total - 1)) for i in range(total)], chunksize=5):
        ff.stdin.write(data)
    ff.stdin.close()
    if ff.wait():
        sys.exit(f"ffmpeg failed on {dest.name}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("versions", nargs="*", help="desktop and/or mobile (default: both)")
    args = ap.parse_args(argv)
    if set(args.versions) - set(CLIP_SIZE):
        ap.error("versions are: desktop, mobile")
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is not installed.")
    missing = [p.name for n in range(1, 6) if not (p := still_path("desktop", n)).exists()]
    if missing:
        sys.exit("Missing desktop stills: " + ", ".join(missing))
    with Pool() as pool:
        for version in args.versions or ["desktop", "mobile"]:
            if version == "mobile":
                (STORY / "stills" / "mobile").mkdir(parents=True, exist_ok=True)
                for n in range(1, 6):
                    view("mobile", n, 1, CLIP_SIZE["mobile"]).save(still_path("mobile", n), quality=92)
            out = STORY / "clips" / version
            out.mkdir(parents=True, exist_ok=True)
            for n in range(1, 5):
                dest = out / f"clip{n}_{n}to{n + 1}.mp4"
                make_clip(pool, version, n, dest)
                print(f"  {version} {dest.name}")
    print("Done. Next: python scripts/build_story_frames.py")


if __name__ == "__main__":
    main()
