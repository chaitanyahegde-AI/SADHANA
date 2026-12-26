"""Make the "Our Story" stills and clips with the Runway API.

Run from the project folder, one step at a time, in this order:

  python scripts/generate_story.py status
  python scripts/generate_story.py stills desktop       5 stills, landscape
  python scripts/generate_story.py test-clip desktop    clip 1 only (still 1 -> 2)
  python scripts/generate_story.py clips desktop        clips 2-4
  python scripts/generate_story.py stills mobile
  python scripts/generate_story.py clips mobile

Every paid step prints its cost first and spends nothing until you agree:
type "yes" when asked, or pass --approve N where N is exactly the credits shown.

  --redo 3     make still 3 again (or clip 3 with the clip steps); the old file
               is kept as a .old copy

Safety:
  * The key is read from RUNWAYML_API_SECRET (or run_key) in the environment or
    .env. It is never printed.
  * Each task ID is written to story/state.json the moment Runway accepts it, so
    after a crash or a lost connection a rerun collects that task instead of
    paying for a new one.
  * Files that already exist are skipped. Outputs are downloaded straight away
    (Runway's links expire).
  * Clips run one at a time.
"""

import argparse
import base64
import io
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORY = ROOT / "story"
REFS = STORY / "refs"
STATE_FILE = STORY / "state.json"

IMAGE_MODEL = "nano_banana_2.1"
VIDEO_MODEL = "kling3.0_pro"
STILL_CREDITS = 6           # nano_banana_2.1 at 2K (2752x1536)
CLIP_SECONDS = 5
CLIP_CREDITS = 12 * CLIP_SECONDS   # kling3.0_pro, audio off: 12 credits a second
DOLLARS_PER_CREDIT = 0.01
MAX_UPLOAD = 5 * 1024 * 1024

VERSIONS = {
    "desktop": {"still_ratio": "2752:1536", "clip_ratio": "1920:1080", "clip_size": (1920, 1080)},
    "mobile": {"still_ratio": "1536:2752", "clip_ratio": "1080:1920", "clip_size": (1080, 1920)},
}

LOOK = ("Photorealistic macro photograph, bright and airy. A clean, soft pale-blue sky fills the "
        "background, warm golden sunlight from the side, high-key light, shallow depth of field "
        "with soft bokeh, natural colours, fine crisp detail. The subject is crisp and isolated "
        "with plenty of calm, empty sky around it.")
NO_TEXT = "No text, no letters, no logos, no watermark, no people, no hands."
MATCH = "Match the light, colour, lens and overall look of @style exactly."

STILLS = {
    1: f"{LOOK} A large honeybee, warm amber and black, resting on a white daisy that fills the "
       f"lower left of the frame, the bee big and close in sharp focus, a few soft out-of-focus "
       f"wildflowers far behind. {NO_TEXT}",
    2: f"{LOOK} The honeybee in flight on the left, wings softly blurred, heading right towards a "
       f"golden honeycomb that hangs down from the top right corner of the frame, honey glistening "
       f"on its cells. {MATCH} {NO_TEXT}",
    3: f"{LOOK} A golden honeycomb hanging down from the top edge of the frame, glowing amber "
       f"cells, and one heavy honey drop forming at its lowest tip in the centre. {MATCH} {NO_TEXT}",
    4: f"{LOOK} One single amber honey drop alone in the middle of the plain pale-blue sky, caught "
       f"mid-fall, sunlight glowing through it. Nothing else in the frame. {MATCH} {NO_TEXT}",
    5: f"{LOOK} A thin glowing stream of golden honey pours into the open Sadhana honey bottle "
       f"(cap off), the bottle partly filled, the honey glowing in the sunlight. The bottle is "
       f"exactly the real bottle in @bottle and @empty: the same clear plastic bottle, the same "
       f"shape, shoulders, neck and proportions. Its label is exactly @label: the same peach "
       f"colour, the same Kannada and English 'SADHANA HONEY' lettering, the same layout and "
       f"bee artwork, wrapped around the bottle as in @bottle. The bottle stands in the left third "
       f"of the frame with calm, empty sky on the right. Do not redraw, change or invent "
       f"any label text. {MATCH} Apart from the bottle's own label: no other text, no "
       f"watermark, no people, no hands.",
}

ONE_SHOT = "One continuous, smooth, slow camera move. No cuts, no scene change, gentle natural motion."
CLIPS = {  # clip n goes from still n to still n + 1
    1: f"The bee lifts off the daisy and flies to the right towards a honeycomb hanging from the "
       f"top right, the camera gliding slowly with it. {ONE_SHOT}",
    2: f"The bee flies out of frame as the camera drifts slowly towards the hanging honeycomb, "
       f"ending centred under its tip where a drop is forming. {ONE_SHOT}",
    3: f"The honey drop swells at the tip and breaks free; the honeycomb rises out of frame as "
       f"the camera follows the drop down in slow motion until it falls alone in the sky. {ONE_SHOT}",
    4: f"The falling drop becomes a thin glowing stream pouring into the open Sadhana bottle, "
       f"which rises into view and settles in the left third of the frame. The bottle and its "
       f"label stay exactly the same. {ONE_SHOT}",
}

BOTTLE_REFS = [("bottle", "bottle_filled.jpg"), ("label", "label_flat.jpg"), ("empty", "bottle_empty.jpg")]


# ---------- key and client ----------

def api_key():
    for name in ("RUNWAYML_API_SECRET", "run_key", "RUN_KEY"):
        if os.environ.get(name, "").strip():
            return os.environ[name].strip()
    env = ROOT / ".env"
    if env.exists():
        try:
            from dotenv import dotenv_values
            values = dotenv_values(env)
        except ImportError:
            values = {}
        for name in ("RUNWAYML_API_SECRET", "run_key", "RUN_KEY"):
            if (values.get(name) or "").strip():
                return values[name].strip()
    return None


def client():
    key = api_key()
    if not key:
        sys.exit("No Runway key found. Put RUNWAYML_API_SECRET=... in .env (or the environment) and try again.")
    from runwayml import RunwayML
    return RunwayML(api_key=key)


# ---------- state ----------

def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"tasks": {}}


def save_state(state):
    STORY.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


# ---------- files ----------

def still_raw(version, n):
    return STORY / "stills" / version / f"still{n}.png"


def still_input(version, n):
    w, h = VERSIONS[version]["clip_size"]
    return STORY / "stills" / version / f"still{n}_{w}x{h}.jpg"


def clip_file(version, n):
    return STORY / "clips" / version / f"clip{n}_{n}to{n + 1}.mp4"


def crop_for_clip(version, n):
    """Crop the still to the exact clip size and save a JPEG under 5 MB."""
    from PIL import Image
    out = still_input(version, n)
    if out.exists():
        return out
    w, h = VERSIONS[version]["clip_size"]
    im = Image.open(still_raw(version, n)).convert("RGB")
    target = w / h
    if im.width / im.height > target:
        new_w = round(im.height * target)
        left = (im.width - new_w) // 2
        im = im.crop((left, 0, left + new_w, im.height))
    else:
        new_h = round(im.width / target)
        top = (im.height - new_h) // 2
        im = im.crop((0, top, im.width, top + new_h))
    im = im.resize((w, h), Image.LANCZOS)
    for quality in (92, 88, 84, 80, 75, 70):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=quality, optimize=True)
        if buf.tell() < MAX_UPLOAD:
            out.write_bytes(buf.getvalue())
            return out
    sys.exit(f"Could not get {out.name} under 5 MB.")


def data_uri(path):
    from PIL import Image
    data = Path(path).read_bytes()
    if len(data) >= MAX_UPLOAD or Path(path).suffix.lower() not in (".jpg", ".jpeg"):
        im = Image.open(path).convert("RGB")
        im.thumbnail((2752, 2752))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        data = buf.getvalue()
    if len(data) >= MAX_UPLOAD:
        sys.exit(f"{path} is too large to send.")
    return "data:image/jpeg;base64," + base64.b64encode(data).decode()


def download(url, dest):
    import httpx
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with httpx.stream("GET", url, timeout=120, follow_redirects=True) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_bytes():
                f.write(chunk)
    tmp.replace(dest)


# ---------- the plan ----------

def still_job(version, n):
    refs = []
    if n > 1 or version == "mobile":
        refs.append({"uri": data_uri(still_raw("desktop", 1)), "tag": "style"})
    if version == "mobile":
        refs.append({"uri": data_uri(still_raw("desktop", n)), "tag": "scene"})
    if n == 5:
        refs += [{"uri": data_uri(REFS / f), "tag": tag} for tag, f in BOTTLE_REFS]
    prompt = STILLS[n]
    if version == "mobile":
        prompt = ("Recompose @scene as a tall vertical frame. Keep the same subject, setting, "
                  "light and look; only the framing changes. " + prompt)
    if n == 5 and version == "mobile":   # phones: bottle up top, the product panel comes in below
        prompt = prompt.replace("stands in the left third of the frame with calm, empty sky on the right",
                                "stands in the upper half of the frame with calm, empty sky below it")
    if n == 1 and version == "desktop":
        prompt = prompt.replace(" " + MATCH, "")
    args = {"model": IMAGE_MODEL, "prompt_text": prompt, "ratio": VERSIONS[version]["still_ratio"]}
    if refs:
        args["reference_images"] = refs
    return args


def clip_job(version, n):
    return {
        "model": VIDEO_MODEL,
        "prompt_image": [
            {"position": "first", "uri": data_uri(crop_for_clip(version, n))},
            {"position": "last", "uri": data_uri(crop_for_clip(version, n + 1))},
        ],
        "prompt_text": CLIPS[n],
        "ratio": VERSIONS[version]["clip_ratio"],
        "duration": CLIP_SECONDS,
        "audio": False,
    }


def items_for(step, version, redo):
    if step == "stills":
        return [("still", n) for n in (redo or [1, 2, 3, 4, 5])]
    if step == "test-clip":
        return [("clip", 1)]
    if step == "clips":
        if redo:
            return [("clip", n) for n in redo]
        return [("clip", n) for n in ((2, 3, 4) if version == "desktop" else (1, 2, 3, 4))]
    return []


def output_path(kind, version, n):
    return still_raw(version, n) if kind == "still" else clip_file(version, n)


def check_order(step, version):
    missing = lambda paths: [p.relative_to(ROOT).as_posix() for p in paths if not p.exists()]
    stills = [still_raw(version, n) for n in (1, 2, 3, 4, 5)]
    if step == "stills":
        # desktop first; mobile only after all desktop clips
        need = [] if version == "desktop" else missing([clip_file("desktop", n) for n in (1, 2, 3, 4)])
    elif step == "test-clip":
        need = missing(stills)
    else:  # clips: desktop needs the approved test clip first
        need = missing(stills + ([clip_file("desktop", 1)] if version == "desktop" else []))
    if need:
        sys.exit("Not yet: this step needs\n  " + "\n  ".join(need))


def plan(step, version, redo, state):
    """Return (to_create, to_collect, skipped) for this step."""
    create, collect, skipped = [], [], []
    for kind, n in items_for(step, version, redo):
        key = f"{version}/{kind}{n}"
        out = output_path(kind, version, n)
        task = state["tasks"].get(key)
        if redo:
            create.append((kind, n, key, out))
        elif out.exists():
            skipped.append(key)
        elif task and task.get("status") not in ("FAILED", "CANCELLED"):
            collect.append((kind, n, key, out))
        else:
            create.append((kind, n, key, out))
    return create, collect, skipped


def cost_of(create):
    return sum(STILL_CREDITS if kind == "still" else CLIP_CREDITS for kind, *_ in create)


# ---------- running ----------

def wait_and_save(rw, state, key, out, kind):
    task_id = state["tasks"][key]["id"]
    print(f"  {key}: waiting for task {task_id} ...", flush=True)
    while True:
        t = rw.tasks.retrieve(task_id)
        if t.status == "SUCCEEDED":
            break
        if t.status in ("FAILED", "CANCELLED"):
            state["tasks"][key]["status"] = t.status
            state["tasks"][key]["failure"] = getattr(t, "failure", "")
            save_state(state)
            print(f"  {key}: {t.status} {getattr(t, 'failure', '')}")
            return False
        time.sleep(8 if kind == "clip" else 4)
    state["tasks"][key]["status"] = "SUCCEEDED"
    save_state(state)
    try:
        download(t.output[0], out)
    except Exception as e:  # the task stays saved; a rerun downloads it again for free
        print(f"  {key}: finished, but the download failed ({type(e).__name__}: {e}). Run the same step again to fetch it (no new charge).")
        return False
    state["tasks"][key]["file"] = out.relative_to(ROOT).as_posix()
    save_state(state)
    print(f"  {key}: saved {out.relative_to(ROOT).as_posix()}")
    return True


def run(step, version, redo, approve):
    state = load_state()
    check_order(step, version)
    create, collect, skipped = plan(step, version, redo, state)
    for key in skipped:
        print(f"  {key}: already there, skipped")
    credits = cost_of(create)

    if create:
        print(f"\nThis step makes {len(create)} new item(s): "
              + ", ".join(k for _, _, k, _ in create))
        print(f"Cost: {credits} credits (about ${credits * DOLLARS_PER_CREDIT:.2f}).")
        if collect:
            print(f"Also collects {len(collect)} task(s) already paid for (no charge).")
        if approve is None and sys.stdin.isatty():
            if input("Spend these credits? Type yes to go on: ").strip().lower() != "yes":
                sys.exit("Stopped. Nothing was spent.")
        elif approve != credits:
            sys.exit(f"Not approved. Nothing was spent. To go ahead, run again with --approve {credits}")

    if not create and not collect:
        print("Nothing to do.")
        return

    rw = client()
    if create:
        balance = rw.organization.retrieve().credit_balance
        print(f"Runway balance: {balance} credits.")
        if balance < credits:
            sys.exit(f"Not enough credits ({balance} < {credits}). Add credits in the Runway developer portal. Nothing was spent.")

    for kind, n, key, out in collect:
        wait_and_save(rw, state, key, out, kind)

    for kind, n, key, out in create:   # strictly one at a time
        if redo and out.exists():
            out.replace(out.with_suffix(out.suffix + ".old"))
            inp = still_input(version, n) if kind == "still" else None
            if inp and inp.exists():
                inp.unlink()
        args = still_job(version, n) if kind == "still" else clip_job(version, n)
        endpoint = rw.text_to_image if kind == "still" else rw.image_to_video
        task = endpoint.create(**args)
        state["tasks"][key] = {
            "id": task.id, "status": "SUBMITTED", "model": args["model"],
            "credits": STILL_CREDITS if kind == "still" else CLIP_CREDITS,
            "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        save_state(state)
        if not wait_and_save(rw, state, key, out, kind):
            sys.exit("Stopped after a problem (see above). Saved tasks are collected free on the next run.")
        if kind == "still":
            crop_for_clip(version, n)


def status():
    state = load_state()
    spent = sum(t.get("credits", 0) for t in state["tasks"].values() if t.get("status") != "FAILED")
    for version in VERSIONS:
        print(version)
        for n in range(1, 6):
            p = still_raw(version, n)
            print(f"  still {n}: {'done' if p.exists() else state['tasks'].get(f'{version}/still{n}', {}).get('status', '-')}")
        for n in range(1, 5):
            p = clip_file(version, n)
            print(f"  clip {n} ({n}->{n + 1}): {'done' if p.exists() else state['tasks'].get(f'{version}/clip{n}', {}).get('status', '-')}")
    print(f"Credits used so far (tasks submitted): {spent}")
    print("Key found." if api_key() else "No key found yet.")


def main(argv=None):
    p = argparse.ArgumentParser(description="Make the Our Story stills and clips with Runway.")
    p.add_argument("step", choices=["status", "stills", "test-clip", "clips"])
    p.add_argument("version", nargs="?", choices=list(VERSIONS), default="desktop")
    p.add_argument("--approve", type=int, help="the exact number of credits you agree to spend")
    p.add_argument("--redo", type=int, nargs="+", help="numbers of the stills or clips to make again")
    a = p.parse_args(argv)
    if a.step == "status":
        return status()
    if a.step == "test-clip" and a.version != "desktop":
        sys.exit("The test clip is for desktop only.")
    run(a.step, a.version, a.redo, a.approve)


if __name__ == "__main__":
    main()
