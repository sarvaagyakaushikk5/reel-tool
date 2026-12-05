"""Make a short film with Claude Code and the lemo-opuscar skill, then post it unlisted.

Two commands, both run by .github/workflows/film.yml:

  reel.py film-brief   decide whether today is a film day; pick the next topic and a style;
                       ask OpenAI for the brief and the YouTube metadata; write the prompt
                       that the Claude Code action feeds to the skill.
  reel.py film-post    find the mp4 Claude produced and upload it to YouTube.

Nothing here touches the illustrated-reel pipeline. Films keep their own state in films/
so that `reel.py status`, scripts/ and post.yml carry on exactly as before.
"""
import datetime as dt, json, os, re, shutil
from pathlib import Path

import requests

from .write import load_env

ROOT = Path(__file__).resolve().parent.parent
FILMS = ROOT / "films"
PENDING = FILMS / "pending.json"
PROMPT_FILE = ROOT / "out" / "film_prompt.txt"

# Styles that render from flat 2D canvas work: no WebGL scenes, no point clouds, no physics,
# and none of the three styles that need an image generator we do not have. Staying inside
# this list is what keeps a render near 30 minutes instead of 60+.
CURATED = [
    ("swiss-motion", "Swiss Motion Graphics"),
    ("bauhaus-shapes", "Bauhaus Shapes"),
    ("pictogram-motion", "Pictogram Motion"),
    ("whiteboard", "Whiteboard Explainer"),
    ("chalkboard", "Chalkboard"),
    ("sketchnote", "Sketchnote"),
    ("stick-explainer", "Stick-figure Explainer"),
    ("marker-paper", "Marker on Paper"),
    ("one-line", "One-line Drawing"),
    ("blueprint", "Blueprint"),
    ("iso-infographic", "Isometric Infographic"),
    ("dataviz", "Data Storytelling"),
    ("transit-map", "Transit Map"),
    ("caption-news", "Caption News"),
    ("silhouette-rhythm", "Silhouette Rhythm"),
]
NAMES = dict(CURATED)

DEFAULTS = {
    "enabled": False,
    "every_days": 2,
    "seconds": 30,
    "width": 720,
    "height": 1280,
    "narration": False,
    "privacy": "unlisted",
    "brief_model": "gpt-6.2-sol",
    "styles": [slug for slug, _ in CURATED],
}

BRIEF_PROMPT = """You are briefing an agent that makes a short film entirely in code, frame by frame.

Topic: {topic}
Style (use exactly this name): {style}
Length: about {seconds} seconds
Frame: {width}x{height}, vertical, for YouTube Shorts
Sound: {sound}

Write a one-paragraph brief the agent can act on without asking a single question. It must name
the style exactly as given, state the length and the frame size, open on one concrete image, and
land a payoff by the end. Keep it to what fits in {seconds} seconds: one idea, not three.

Every factual claim must be true and checkable in a reputable source (agency, university,
encyclopedia, journal). If the topic's premise is false or disputed, say so in the film itself.
Original artwork only: no brands, no famous characters, no real people.

Then write the YouTube metadata.

Reply with only JSON, and keep "brief" on a single line:
{{"id": "lowercase-hyphen-slug",
  "title": "under 100 characters, no clickbait",
  "caption": "two or three sentences",
  "hashtags": ["five", "tags", "without", "hash", "signs"],
  "sources": ["https://...", "https://..."],
  "brief": "the one-paragraph brief"}}"""


def now():
    return dt.datetime.now(dt.timezone.utc)


def rel(path):
    """Path relative to the repo for printing, whatever we were handed."""
    try:
        return Path(path).resolve().relative_to(ROOT)
    except ValueError:
        return Path(path)


def settings():
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    film = dict(DEFAULTS, **config.get("film", {}))
    flag = os.environ.get("FILM_ENABLED")
    if flag is not None:  # repository variable / local .env wins over config.json
        film["enabled"] = flag.strip().lower() not in ("", "0", "false", "no")
    return config, film


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def records():
    """Every film we have already made, oldest first."""
    found = [read_json(p) for p in sorted(FILMS.glob("*.json")) if p.name != "pending.json"]
    return sorted((r for r in found if r), key=lambda r: r.get("posted_at", ""))


def next_topic(done):
    """The first line of topics.txt that has neither a film nor an illustrated script."""
    used = {r.get("topic") for r in done}
    for path in (ROOT / "scripts").glob("*.json"):
        script = read_json(path)
        if script:
            used.add(script.get("topic"))
    for line in (ROOT / "topics.txt").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line not in used:
            return line
    return None


def pick_style(done, allowed):
    """Least recently used style, so a run of films does not repeat itself."""
    history = [r.get("style") for r in done]
    fresh = [s for s in allowed if s not in history]
    if fresh:
        return fresh[0]
    for style in history:  # oldest first
        if style in allowed:
            return style
    return allowed[0]


def due(film, done, force):
    if force:
        return True, "forced"
    if not film["enabled"]:
        return False, "film mode is off (set the ENABLE_CLAUDE_FILM variable or film.enabled)"
    stamps = [r["posted_at"] for r in done if r.get("posted_at")]
    if not stamps:
        return True, "no films yet"
    try:
        last = dt.datetime.fromisoformat(max(stamps))
    except ValueError:
        return True, "unreadable last timestamp, going ahead"
    age = (now() - last).total_seconds() / 86400
    # 0.25 of slack, because GitHub starts scheduled jobs late and the gap would otherwise drift.
    if age < film["every_days"] - 0.25:
        return False, f"last film was {age:.1f} days ago, interval is {film['every_days']}"
    return True, f"last film was {age:.1f} days ago"


def emit(go, prompt=None):
    """Hand the decision to the workflow."""
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"go={'1' if go else '0'}\n")
        if prompt:
            f.write(f"prompt={prompt}\n")


def ask_openai(prompt, model):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise SystemExit("OPENAI_API_KEY is not set. Add it to .env (local) or repository secrets.")
    url = "https://api.openai.com/v1/chat/completions"
    head = {"Authorization": f"Bearer {key}"}
    # No temperature or top_p: the GPT-6.2 models reject them on Chat Completions.
    body = {"model": model, "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"}}
    reply = requests.post(url, headers=head, json=body, timeout=240)
    if reply.status_code == 400 and "response_format" in reply.text:
        body.pop("response_format")  # a model that wants its JSON asked for in words instead
        reply = requests.post(url, headers=head, json=body, timeout=240)
    if not reply.ok:
        raise SystemExit(f"OpenAI {reply.status_code}: {reply.text[:500]}\n"
                         f"If the model name is wrong, change film.brief_model in config.json.")
    text = reply.json()["choices"][0]["message"]["content"].strip()
    if text.startswith("```"):  # strip a markdown fence if one slipped through
        text = re.sub(r"^```[a-zA-Z]*\n?|\n?```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise SystemExit(f"OpenAI did not return JSON: {e}\n{text[:500]}")


def claude_prompt(data, film):
    """One line, because the workflow passes it through a step output."""
    sound = ("a narrator reading the script" if film["narration"]
             else "music and on-screen type only, no narration")
    text = (
        f"/lemo-opuscar:lemo-opuscar {data['brief']} "
        f"Sound: {sound}. "
        f"Render {film['width']}x{film['height']} vertical, about {film['seconds']} seconds. "
        f"Work completely unattended: ask no questions at any point. Where the library's workflow "
        f"calls for a round of questions with the user, pick sensible defaults and carry on. "
        f"Node, ffmpeg and Python are already installed, so do not install system software and do "
        f"not report them as missing. Put the project in a folder named '{data['id']}' in the "
        f"directory you started from, and leave the finished mp4 inside it. Keep any CREDITS file "
        f"the library generates. Print the path of the finished mp4 on the last line of your "
        f"final message."
    )
    return " ".join(text.split())


def brief(force=False):
    load_env()
    config, film = settings()
    FILMS.mkdir(exist_ok=True)
    (ROOT / "out").mkdir(exist_ok=True)
    done = records()

    go, why = due(film, done, force)
    print(f"film day: {'yes' if go else 'no'} ({why})")
    if not go:
        return emit(False)

    topic = next_topic(done)
    if not topic:
        print("no unused topic left in topics.txt; add more lines and it will pick up again")
        return emit(False)

    style = pick_style(done, [s for s in film["styles"] if s in NAMES] or DEFAULTS["styles"])
    print(f"topic: {topic}\nstyle: {style} ({NAMES[style]})")

    data = ask_openai(BRIEF_PROMPT.format(
        topic=topic, style=NAMES[style], seconds=film["seconds"],
        width=film["width"], height=film["height"],
        sound="a narrator" if film["narration"] else "music and on-screen type only, no narration",
    ), film["brief_model"])

    missing = [k for k in ("id", "title", "caption", "brief") if not data.get(k)]
    if missing:
        raise SystemExit(f"OpenAI left out {missing}. Nothing was started.")
    data["id"] = re.sub(r"[^a-z0-9-]+", "-", data["id"].lower()).strip("-")[:60] or "film"
    data.update(topic=topic, style=style, style_name=NAMES[style],
                seconds=film["seconds"], width=film["width"], height=film["height"],
                narration=film["narration"], status="briefed", briefed_at=now().isoformat())

    prompt = claude_prompt(data, film)
    PENDING.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    PROMPT_FILE.write_text(prompt + "\n", encoding="utf-8")
    print(f"\nbrief written for {data['id']}\n\n{prompt}\n")
    emit(True, prompt)


def find_video(folder):
    """The finished film is the biggest mp4 in the project folder."""
    if not folder.is_dir():
        return None
    clips = [p for p in folder.resolve().rglob("*.mp4") if p.is_file() and p.stat().st_size > 0]
    if not clips:
        return None
    for clip in sorted(clips, key=lambda p: p.stat().st_size, reverse=True):
        print(f"  found {rel(clip)} ({clip.stat().st_size / 1e6:.1f} MB)")
    return max(clips, key=lambda p: p.stat().st_size)


def film_post(dry_run=False):
    load_env()
    config, film = settings()
    data = read_json(PENDING)
    if not data:
        raise SystemExit("no films/pending.json. Run film-brief first.")

    folder = ROOT / data["id"]
    print(f"looking for the film in {rel(folder)}/")
    video = find_video(folder)
    if not video:
        raise SystemExit(f"no mp4 under {data['id']}/. Claude's run did not finish a film; "
                         f"read the job log for where it stopped. Nothing was posted.")

    from .publish import access_token, metadata, upload
    body = metadata(data, dict(config, privacy=film["privacy"]))

    if dry_run:
        print(f"DRY RUN, nothing posted: {rel(video)}")
        print(body["snippet"]["title"] + "\n\n" + body["snippet"]["description"])
        return

    token = access_token()  # fails here, before anything changes, if sign-in is broken
    data["status"] = "posting"
    PENDING.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    video_id, privacy = upload(video, body, token)

    credits = next(iter(folder.rglob("CREDITS*")), None)
    if credits and credits.is_file():
        shutil.copyfile(credits, FILMS / f"{data['id']}-CREDITS.txt")
        print(f"kept {credits.name} for attribution")

    data.update(status="posted", posted_at=now().isoformat(), video_id=video_id,
                privacy_applied=privacy, video_file=str(rel(video)),
                size_bytes=video.stat().st_size)
    (FILMS / f"{data['id']}.json").write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    PENDING.unlink(missing_ok=True)
    print(f"posted {data['id']} ({privacy}) https://youtube.com/shorts/{video_id}")
    if privacy != film["privacy"]:
        print(f"WARNING: asked for {film['privacy']} but YouTube set {privacy}.")
