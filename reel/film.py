"""Make a short film with Claude Code and the lemo-opuscar skill, then post it unlisted.

Two commands, both run by .github/workflows/film.yml:

  reel.py film-brief   decide whether today is a film day; pick the next topic and a style;
                       ask OpenAI for the brief and the YouTube metadata; write the prompt
                       that the Claude Code action feeds to the skill.
  reel.py film-post    find the mp4 Claude produced and upload it to YouTube.

Nothing here touches the illustrated-reel pipeline. Films keep their own state in films/
so that `reel.py status`, scripts/ and post.yml carry on exactly as before.
"""
import datetime as dt, json, os, re, shutil, subprocess
from pathlib import Path

import requests

from .write import load_env

ROOT = Path(__file__).resolve().parent.parent
FILMS = ROOT / "films"
PENDING = FILMS / "pending.json"
PROMPT_FILE = ROOT / "out" / "film_prompt.txt"

# What GPT chooses from. Only styles that suit a short science explainer drawn purely in
# code: no footage, no photographs, no dataset, no image generator. Four earlier picks were
# dropped after reading their style prompts - caption-news needs real footage and is 16:9,
# dataviz and pen-plotter need a real traceable dataset, transit-map and silhouette-rhythm
# are a network-map and a music-video style, not explainers.
STYLES = {
    "whiteboard": ("Whiteboard Explainer",
        "a hand drawing on a whiteboard, built up stroke by stroke; for an idea that needs "
        "a few linked steps rather than one image"),
    "chalkboard": ("Chalkboard",
        "chalk written and wiped on a blackboard; strongest for myth-busting, where a common "
        "belief is written up and then corrected"),
    "marker-paper": ("Marker on Paper",
        "a felt-tip marker working a problem out on white paper; for a result you reason your "
        "way to, with a number or comparison at the end"),
    "sketchnote": ("Sketchnote",
        "hand-lettered visual notes that fill a page, arrows linking parts; for an idea that "
        "resolves into one summarising picture"),
    "stick-explainer": ("Stick-figure Explainer",
        "stick figures acting the idea out; for anything involving people, scale comparisons "
        "or a chain of cause and effect"),
    "flat-space-explainer": ("Scale Zoom Explainer",
        "a continuous zoom between wildly different scales; for a topic that only makes sense "
        "when you move between the very large and the very small"),
    "hardcore-info": ("Line-Art Cutaway",
        "a clean line-art cutaway opening an object up; for 'what is going on inside this "
        "thing' when the thing has a physical interior"),
    "precise-mechanism": ("Color-Coded Mechanism",
        "a mechanism drawn with each system dyed its own colour; for how a machine or a "
        "multi-part physical system works"),
    "assembly-line-diagram": ("Assembly-Line Diagram",
        "a process drawn as a factory line, station by station; for a sequence with distinct "
        "stages, including biological ones"),
    "iso-infographic": ("Isometric Infographic",
        "one isometric world a subject travels across; for a journey or a path from one place "
        "or state to another"),
    "bauhaus-shapes": ("Bauhaus Shapes",
        "pure circles, triangles and squares in primary colours; for an abstract principle or "
        "mechanism with no literal picture"),
    "blueprint": ("Blueprint",
        "white engineering lines on blue, drawing and exploding a design; for engineered "
        "things, structures and hardware"),
    "pictogram-motion": ("Pictogram Motion",
        "sign-style pictograms of objects and vehicles; for public-life subjects told through "
        "simple recognisable symbols"),
    "swiss-motion": ("Swiss Motion Graphics",
        "a flat grid with bold type on the beat, one accent colour; type-led, so best when the "
        "payoff is a short counterintuitive statement rather than a process"),
}
NAMES = {slug: name for slug, (name, _) in STYLES.items()}


def catalogue():
    return "\n".join(f"  {slug} - {name}: {hint}" for slug, (name, hint) in STYLES.items())


DEFAULTS = {
    "enabled": False,
    "every_days": 2,
    "seconds_min": 30,
    "seconds_max": 45,
    "width": 720,
    "height": 1280,
    "narration": False,
    "privacy": "unlisted",
    "brief_model": "gpt-6.2-sol",
    "require_audio": True,
    "platforms": ["youtube"],
    "share_to_feed": True,
    "poll_seconds": 600,
    "styles": list(STYLES),
}

BRIEF_PROMPT = """You are briefing an agent that makes a short film entirely in code, frame by frame.

Topic: {topic}
Length: between {seconds_min} and {seconds_max} seconds
Frame: {width}x{height}, vertical, for YouTube Shorts
Sound: {sound}

First pick the style that suits this topic best, from this list and no other:

{catalogue}

Used recently, so prefer a different one unless another is clearly worse for this topic:
{recent}

Everything is drawn in code. There is no footage, no photographs, no dataset and no image
generator, so do not pick a style whose strength this topic cannot use, and never pick one
because it sounds impressive.

Then write a one-paragraph brief the agent can act on without asking a single question. It must
name the style exactly as given, state the length and the frame size.

Choose the length within that range to fit the subject. Use the shorter end when one image
carries the idea, the longer end when the explanation genuinely needs more steps. A rushed
film is worse than a slightly longer one; padding is worse than both. State the length you
chose, in seconds.

The opening 1.5 seconds decide whether anyone sees the rest. Open on a question or a
contradiction, not a title card, not a slow build, not a definition: something that makes the
viewer need the answer. Withhold that answer until the end. Say in the brief what is on screen
in the first second and what question it raises.

Still one idea, not three, and it must land a payoff.

End on one fact a viewer would send to a particular person. Not a call to action and not a
sign-off: the single most surprising true thing in the film, placed last so it is what they
leave with.

Every factual claim must be true and checkable in a reputable source (agency, university,
encyclopedia, journal). If the topic's premise is false or disputed, say so in the film itself.
Original artwork only: no brands, no famous characters, no real people.

Then write the YouTube metadata.

Give three to five hashtags, each specific to this topic. No generic reach tags (fyp, viral,
explore, reels, shorts, foryou): Instagram caps tags at five, ignores the rest, and a wall of
generic ones reads as spam.

Reply with only JSON, and keep "brief" on a single line:
{{"style": "one slug copied exactly from the list above",
  "style_reason": "one short sentence on why that style suits this topic",
  "id": "lowercase-hyphen-slug",
  "title": "under 100 characters, written as the hook: a question or a contradiction, not a description. No clickbait, nothing the film does not deliver",
  "caption": "two or three sentences",
  "hashtags": ["three", "to", "five", "specific", "topical"],
  "seconds": 38,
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


def sound_note(film):
    """What to ask for on the soundtrack.

    Asking only for "a narrator" once produced narration over digital silence, with a
    4-second dead tail. Music is named explicitly in both cases, and so is the
    requirement that it run to the last frame.
    """
    if film["narration"]:
        return ("a narrator reading the script, carried over the style's own music; the music "
                "holds the gaps between spoken lines and plays through to the final frame, so "
                "no part of the film is silent")
    return ("music and on-screen type only, no narration; the music plays through to the final "
            "frame, so no part of the film is silent")


def claude_prompt(data, film):
    """One line, because the workflow passes it through a step output."""
    sound = sound_note(film)
    text = (
        f"/lemo-opuscar:lemo-opuscar Make this film in the {data['style_name']} style "
        f"(the library's '{data['style']}' folder). {data['brief']} "
        f"Sound: {sound}. "
        f"Render {film['width']}x{film['height']} vertical, about {data.get('seconds') or film['seconds_max']} seconds. "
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

    allowed = [x for x in film["styles"] if x in STYLES] or list(STYLES)
    recent = [r["style"] for r in done[-3:] if r.get("style") in STYLES]
    print(f"topic: {topic}")

    data = ask_openai(BRIEF_PROMPT.format(
        topic=topic, seconds_min=film["seconds_min"], seconds_max=film["seconds_max"],
        width=film["width"], height=film["height"],
        sound=sound_note(film),
        catalogue=catalogue(),
        recent=", ".join(f"{NAMES[x]} ({x})" for x in recent) or "  nothing yet",
    ), film["brief_model"])

    missing = [k for k in ("id", "title", "caption", "brief") if not data.get(k)]
    if missing:
        raise SystemExit(f"OpenAI left out {missing}. Nothing was started.")

    # Never trust the model with the folder name the library has to find.
    style = data.get("style", "")
    if style not in allowed:
        style = pick_style(done, allowed)
        print(f"style: {data.get('style')!r} is not in the pool, falling back to {style}")
    print(f"style: {style} ({NAMES[style]}) - {data.get('style_reason', 'no reason given')}")

    data["id"] = re.sub(r"[^a-z0-9-]+", "-", data["id"].lower()).strip("-")[:60] or "film"

    # The model chooses the length; keep it inside the range it was given.
    try:
        chosen = int(round(float(data.get("seconds") or film["seconds_max"])))
    except (TypeError, ValueError):
        chosen = film["seconds_max"]
    data["seconds"] = min(max(chosen, film["seconds_min"]), film["seconds_max"])
    if data["seconds"] != chosen:
        print(f"length: {chosen}s asked for, clamped to {data['seconds']}s")
    else:
        print(f"length: {data['seconds']}s")
    data.update(topic=topic, style=style, style_name=NAMES[style],
                width=film["width"], height=film["height"],
                narration=film["narration"], status="briefed", briefed_at=now().isoformat())

    prompt = claude_prompt(data, film)
    PENDING.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    PROMPT_FILE.write_text(prompt + "\n", encoding="utf-8")
    print(f"\nbrief written for {data['id']}\n\n{prompt}\n")
    emit(True, prompt)


def probe(path):
    """(has_audio, has_video, seconds) from ffprobe. (None, None, None) if it cannot be read."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration",
             "-of", "json", str(path)], capture_output=True, text=True, timeout=120)
        data = json.loads(out.stdout or "{}")
        kinds = {st.get("codec_type") for st in data.get("streams", [])}
        seconds = float(data.get("format", {}).get("duration") or 0)
        return "audio" in kinds, "video" in kinds, seconds
    except Exception:
        return None, None, None


def find_video(folder, require_audio=True):
    """The finished film, not an intermediate.

    Size alone picked a silent video-only render once, so look at the streams: a real
    film has both, and the finished one is the longest. Returns (path, had_audio).
    """
    if not folder.is_dir():
        return None, False
    clips = [c for c in folder.resolve().rglob("*.mp4") if c.is_file() and c.stat().st_size > 0]
    if not clips:
        return None, False

    rows = []
    for clip in clips:
        audio, video, seconds = probe(clip)
        rows.append((clip, audio, video, seconds))
    for clip, audio, video, seconds in sorted(rows, key=lambda r: -(r[3] or 0)):
        mark = "?" if audio is None else ("audio+video" if audio and video
                                          else "VIDEO ONLY" if video else "no video")
        print(f"  {rel(clip)}  {clip.stat().st_size / 1e6:.1f} MB  "
              f"{seconds or 0:.1f}s  {mark}")

    # No ffprobe at all (a local run on a machine without it) is not evidence of silence.
    if not any(r[1] is not None for r in rows):
        best = max(rows, key=lambda r: (r[0].stat().st_size, r[3] or 0))
        print("  ffprobe unavailable, so audio could not be checked; took the largest mp4")
        return best[0], None

    playable = [r for r in rows if r[2] is not False]          # has a video stream
    with_audio = [r for r in playable if r[1]]
    if require_audio and not with_audio:
        return None, False
    pool = with_audio or playable or rows
    # Longest wins: per-scene clips are short, and a silent twin is usually the same
    # length, so audio is what separates them and length is what separates the clips.
    best = max(pool, key=lambda r: ((r[3] or 0), r[0].stat().st_size))
    return best[0], bool(best[1])


def film_post(dry_run=False):
    load_env()
    config, film = settings()
    data = read_json(PENDING)
    if not data:
        raise SystemExit("no films/pending.json. Run film-brief first.")

    folder = ROOT / data["id"]
    print(f"looking for the film in {rel(folder)}/")
    require_audio = film.get("require_audio", True)
    video, has_audio = find_video(folder, require_audio)
    if not video:
        if require_audio and any(folder.rglob("*.mp4")):
            raise SystemExit(
                f"every mp4 under {data['id']}/ is silent. Publishing a short with no sound is "
                f"worse than publishing nothing, so this stopped before uploading. The library "
                f"installs its voice and music packages separately; check the job log for that "
                f"step. Set film.require_audio to false to post anyway.")
        raise SystemExit(f"no mp4 under {data['id']}/. Claude's run did not finish a film; "
                         f"read the job log for where it stopped. Nothing was posted.")
    note = {True: "", False: "  (WARNING: no audio stream)",
            None: "  (audio unchecked: no ffprobe)"}[has_audio]
    print(f"chose {rel(video)}{note}")

    platforms = list(film.get("platforms") or ["youtube"])
    posted = dict(data.get("posted") or {})

    if dry_run:
        print(f"DRY RUN, nothing posted: {rel(video)}")
        print(f"platforms: {', '.join(platforms)}")
        if "youtube" in platforms:
            from .publish import metadata
            body = metadata(data, dict(config, privacy=film["privacy"]))
            print("\n-- YouTube --\n" + body["snippet"]["title"] + "\n\n"
                  + body["snippet"]["description"])
        if "instagram" in platforms:
            from .instagram import caption
            print("\n-- Instagram --\n" + caption(data))
        return

    keep_credits(folder, data["id"])
    data["status"] = "posting"
    save_pending(data)

    failed = []
    for name in platforms:
        if name in posted:
            print(f"{name}: already posted as {posted[name].get('id')}, skipping")
            continue
        print(f"{name}: posting")
        try:
            if name == "youtube":
                posted[name] = post_youtube(video, data, config, film)
            elif name == "instagram":
                posted[name] = post_instagram(video, data, film)
            else:
                raise RuntimeError(f"unknown platform {name!r}; check film.platforms")
        except Exception as error:               # one platform must not cost the others
            failed.append(f"{name}: {error}")
            print(f"{name}: FAILED - {error}")
        data["posted"] = posted
        save_pending(data)   # written after every platform, so a re-run skips what worked

    if not posted:
        raise SystemExit("nothing was posted anywhere:\n  " + "\n  ".join(failed))

    data.update(status="posted" if not failed else "partly posted",
                posted_at=now().isoformat(), video_file=str(rel(video)),
                size_bytes=video.stat().st_size)
    if "youtube" in posted:   # keep the old field names the earlier records use
        data["video_id"] = posted["youtube"].get("id")
        data["privacy_applied"] = posted["youtube"].get("privacy")
    (FILMS / f"{data['id']}.json").write_text(json.dumps(data, indent=1) + "\n",
                                              encoding="utf-8")
    if failed:
        save_pending(data)    # left in place so a re-run can finish the rest
        raise SystemExit(f"posted to {', '.join(posted)} but could not post to:\n  "
                         + "\n  ".join(failed))
    PENDING.unlink(missing_ok=True)
    print(f"posted {data['id']} to {', '.join(posted)}")


def save_pending(data):
    PENDING.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def keep_credits(folder, film_id):
    """The library's CREDITS names third-party material, so it outlives the project folder."""
    credits = next(iter(folder.rglob("CREDITS*")), None)
    if credits and credits.is_file():
        shutil.copyfile(credits, FILMS / f"{film_id}-CREDITS.txt")
        print(f"kept {credits.name} for attribution")


def post_youtube(video, data, config, film):
    from .publish import access_token, metadata, upload
    body = metadata(data, dict(config, privacy=film["privacy"]))
    token = access_token()   # fails here, before anything changes, if sign-in is broken
    video_id, privacy = upload(video, body, token)
    if privacy != film["privacy"]:
        print(f"  WARNING: asked for {film['privacy']} but YouTube set {privacy}")
    url = f"https://youtube.com/shorts/{video_id}"
    print(f"  {url}")
    return {"id": video_id, "privacy": privacy, "url": url}


def post_instagram(video, data, film):
    from . import instagram
    media_id, permalink = instagram.post(video, data, film)
    print(f"  {permalink or media_id}")
    return {"id": media_id, "url": permalink}
