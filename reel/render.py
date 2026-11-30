"""Turn a script file into a 9:16 reel: voices -> timeline -> frames -> MP4."""
import base64, json, re, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
import soundfile as sf
from . import voice as voices

ROOT = Path(__file__).resolve().parent.parent
FPS, GAP = 30, 0.16
HOSTS = {"pip": ("af_bella", 1.08), "moss": ("bm_george", 0.98), "zap": ("am_puck", 1.12)}
MOODS = {"neutral", "curious", "shocked", "grumpy", "happy"}
PROPS = {None, "sun", "spin", "orbit", "sunrise", "question", "bang"}
_tts = None


def validate_art(script):
    """Checks for illustrated scripts (ones with an 'art' section)."""
    art, errors = script["art"], []
    images, scenes, cast = art.get("images", {}), art.get("scenes", {}), script.get("cast", {})
    slug = re.compile(r"[a-z0-9_-]+")
    if not 1 <= len(images) <= 14:
        errors.append("use 1-14 images")
    for name, spec in images.items():
        if not slug.fullmatch(name):
            errors.append(f"image name {name!r}: lowercase letters, digits, _ and - only")
        if spec.get("type") not in ("background", "character", "prop", "scene") or not spec.get("prompt"):
            errors.append(f"image {name}: needs a type (scene/background/character/prop) and a prompt")
        source = spec.get("from")
        if source and (source not in images or images[source].get("from")):
            errors.append(f"image {name}: 'from' must name an image that has no 'from' of its own")

    def placed(item, where):
        if item.get("image") not in images:
            errors.append(f"{where}: unknown image {item.get('image')!r}")
        for key in ("x", "y", "h"):
            if not isinstance(item.get(key), (int, float)) or not 0 <= item[key] <= 1:
                errors.append(f"{where}: {key} must be a number from 0 to 1")

    if not scenes:
        errors.append("needs at least one scene")
    def is_picture(name):
        return images.get(name, {}).get("type") == "scene"

    for sname, scene in scenes.items():
        if "picture" in scene:  # characters are drawn into one picture; only faces move
            if not is_picture(scene["picture"]):
                errors.append(f"scene {sname}: 'picture' must name an image of type scene")
            for who, actor in scene.get("actors", {}).items():
                if who not in cast:
                    errors.append(f"scene {sname}: {who!r} is not in 'cast'")
                if not actor.get("look"):
                    errors.append(f"scene {sname}, {who}: needs 'look' (how to spot it in the picture)")
            continue
        if images.get(scene.get("background"), {}).get("type") != "background":
            errors.append(f"scene {sname}: 'background' must name a background image")
        for who, actor in scene.get("actors", {}).items():
            if who not in cast:
                errors.append(f"scene {sname}: {who!r} is not in 'cast'")
            placed(actor, f"scene {sname}, {who}")
    current = None
    for n, line in enumerate(script.get("lines", []), 1):
        current = line.get("scene", current)
        if current not in scenes:
            errors.append(f"line {n}: set 'scene' to one of {list(scenes)}")
            break
        if line.get("who") not in scenes[current].get("actors", {}):
            errors.append(f"line {n}: {line.get('who')!r} is not in scene {current}")
        if not str(line.get("text", "")).strip():
            errors.append(f"line {n}: empty text")
        if line.get("mood", "neutral") not in MOODS:
            errors.append(f"line {n}: unknown mood {line.get('mood')!r}")
        if "picture" in line and not ("picture" in scenes[current] and is_picture(line["picture"])):
            errors.append(f"line {n}: 'picture' needs a picture scene and an image of type scene")
        for prop in line.get("show", []):
            placed(prop, f"line {n} show")
        for who, image in line.get("swap", {}).items():
            if who not in cast or image not in images:
                errors.append(f"line {n}: bad swap {who} -> {image}")
    return errors


def spoken_words(text):
    return re.findall(r"[a-z0-9']+", re.sub(r"<[^<>]*>", " ", text).lower())


def validate_acting(script):
    errors = []
    for n, line in enumerate(script.get("lines", []), 1):
        if "say" in line and spoken_words(str(line["say"])) != spoken_words(str(line.get("text", ""))):
            errors.append(f"line {n}: 'say' must use the same words as 'text' (only <tags> and capitals differ)")
        if len(str(line.get("delivery", ""))) > 120:
            errors.append(f"line {n}: 'delivery' is too long")
    if errors:
        raise ValueError("; ".join(errors))


def validate(script):
    validate_acting(script)
    errors = []
    for key in ("id", "title", "caption", "lines", "sources"):
        if not script.get(key):
            errors.append(f"missing '{key}'")
    if script.get("id") and not re.fullmatch(r"[a-z0-9-]+", script["id"]):
        errors.append("id must be lowercase letters, digits and hyphens")
    illustrated = bool(script.get("art"))
    if illustrated:
        errors += validate_art(script)
    speakers = set()
    for n, line in enumerate([] if illustrated else script.get("lines", []), 1):
        who = line.get("who")
        speakers.add(who)
        if who not in HOSTS and not (who == "guest" and script.get("guest")):
            errors.append(f"line {n}: unknown speaker {who!r}")
        if not str(line.get("text", "")).strip():
            errors.append(f"line {n}: empty text")
        if line.get("mood", "neutral") not in MOODS:
            errors.append(f"line {n}: unknown mood {line.get('mood')!r}")
        if line.get("prop") not in PROPS:
            errors.append(f"line {n}: unknown prop {line.get('prop')!r}")
    if len(speakers) > 3 or len(speakers - {"guest"}) > 2:
        errors.append("use at most two hosts plus the guest")
    guest = script.get("guest") or {}
    if guest and not re.fullmatch(r"#[0-9a-fA-F]{6}", guest.get("color", "#f2b45a")):
        errors.append("guest color must look like #rrggbb")
    if guest and guest.get("kind", "blob") not in ("planet", "blob"):
        errors.append("guest kind must be 'planet' or 'blob'")
    words = sum(len(str(l.get("text", "")).split()) for l in script.get("lines", []))
    if not 40 <= words <= 110:
        errors.append(f"{words} words; aim for 40-110 (about 20-45 s)")
    if errors:
        raise ValueError("bad script:\n  " + "\n  ".join(errors))


def speak(text, voice, speed):
    global _tts
    if _tts is None:
        from kokoro_onnx import Kokoro
        _tts = Kokoro(str(ROOT / "models/kokoro-v1.0.onnx"), str(ROOT / "models/voices-v1.0.bin"))
    audio, rate = _tts.create(text, voice=voice, speed=speed, lang="en-us")
    return voices.trim(audio), rate


def word_times(text, start, length):
    """Estimate when each word is said, weighted by length and punctuation pauses."""
    words = text.split()
    weight = [len(re.sub(r"\W", "", w)) + 2 + (4 if w[-1] in ".?!" else 2 if w[-1] in ",;:" else 0) for w in words]
    t, out = start, []
    for w, k in zip(words, weight):
        d = length * k / sum(weight)
        out.append((t, t + d, w.strip(",;:\"")))
        t += d
    return out


def speaker(script, who):
    """Voice settings for one character."""
    if script.get("art"):
        member = script.get("cast", {}).get(who, {})
        return {"voice": "am_puck", "speed": 1.05, **member}
    voice, speed = HOSTS.get(who) or (script["guest"].get("voice", "bf_emma"), 1.05)
    return {"voice": voice, "speed": speed}


def build_timeline(script):
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    chunks, lines, rate, t = [], [], 24000, 0.0
    for line in script["lines"]:
        member = speaker(script, line["who"])
        if config.get("voice_engine") == "gemini":
            audio, rate = voices.gemini_line(script, line, member, config)
            audio = voices.trim(audio)
        else:
            audio, rate = speak(line["text"], member["voice"], float(member["speed"]))
        pop_t = np.arange(int(rate * 0.07)) / rate  # soft pop on each new speaker
        pop = 0.12 * np.sin(2 * np.pi * (500 * pop_t + 3000 * pop_t**2)) * np.exp(-pop_t * 45)
        audio = audio.copy()
        audio[: len(pop)] += pop[: len(audio)]
        length = len(audio) / rate
        lines.append(dict(line, start=t, end=t + length, words=word_times(line["text"], t, length)))
        pause = GAP + float(line.get("pause", 0))
        chunks += [audio, np.zeros(int(rate * pause))]
        t += len(audio) / rate + int(rate * pause) / rate
    chunks.append(np.zeros(int(rate * 0.5)))
    return np.concatenate(chunks), rate, lines


def make_cast(script, speakers):
    hosts = [s for s in speakers if s != "guest"]
    cast = []
    spots = [(290, 1.0, 1), (790, 1.0, -1)] if len(hosts) > 1 else [(540, 1.15, 0)]
    for i, (name, (x, scale, look)) in enumerate(zip(hosts, spots)):
        cast.append(dict(id=name, kind=name, x=x, y=1170, scale=scale, look=look, phase=i * 1.3))
    if "guest" in speakers:
        g = script["guest"]
        cast.insert(0, dict(id="guest", kind=g.get("kind", "blob"), color=g.get("color", "#f2b45a"),
                            x=540, y=640, scale=1.2, look=0, phase=2.1))
    return cast


def state_at(t, script, cast, lines, env):
    index = max([i for i, l in enumerate(lines) if l["start"] <= t] or [0])
    line = lines[index]
    moods = {a["id"]: "neutral" for a in cast}
    for l in lines[: index + 1]:
        moods[l["who"]] = l.get("mood", "neutral")
    prop_from = index
    while prop_from > 0 and lines[prop_from - 1].get("prop") == line.get("prop"):
        prop_from -= 1
    word, age = "", 0
    for a, b, w in line["words"]:
        if a <= t:
            word, age = w, t - a
    talking = line["start"] <= t < line["end"]
    return dict(background=script.get("background", "space"), cast=cast, who=line["who"] if talking else None,
                moods=moods, since=t - line["start"], open=float(env[min(int(t * FPS), len(env) - 1)]),
                prop=line.get("prop"), propAge=t - lines[prop_from]["start"], word=word, wordAge=age)


def pictures_by_scene(script):
    """Which scene pictures each picture scene uses (its own plus any lines switch to)."""
    scenes, used, current = script["art"]["scenes"], {}, None
    for line in script["lines"]:
        current = line.get("scene", current)
        if "picture" in scenes[current]:
            names = used.setdefault(current, [scenes[current]["picture"]])
            if line.get("picture") and line["picture"] not in names:
                names.append(line["picture"])
    return used


def load_faces(script):
    path = ROOT / "art" / script["id"] / "faces.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def face_for(faces, picture, who, actor):
    return actor.get("face_at") or faces.get(picture, {}).get(who)


def picture_state_at(t, script, lines, env, faces):
    index = max([i for i, l in enumerate(lines) if l["start"] <= t] or [0])
    line, scenes = lines[index], script["art"]["scenes"]
    scene_name, picture, previous, switched, moods, shown_since = None, None, None, 0, {}, 0
    for i, l in enumerate(lines[: index + 1]):
        new_scene = l.get("scene", scene_name)
        new_picture = l.get("picture") or (scenes[new_scene]["picture"] if new_scene != scene_name else picture)
        if new_picture != picture:
            previous = picture if new_scene == scene_name else None  # fade only within a scene
            picture, switched = new_picture, l["start"]
        scene_name = new_scene
        moods[l["who"]] = l.get("mood", "neutral")
        if i == 0 or l.get("show", []) != lines[i - 1].get("show", []):
            shown_since = l["start"]
    actors = scenes[scene_name]["actors"]
    spots = {who: face_for(faces, picture, who, a) for who, a in actors.items()}
    speaker = spots[line["who"]]
    drawn = []
    for n, (who, spot) in enumerate(spots.items()):
        gap = speaker["x"] - spot["x"]  # listeners look at the speaker
        look = 0 if abs(gap) < 0.05 else (1 if gap > 0 else -1)
        drawn.append(dict(spot, id=who, mood=moods.get(who, "neutral"), phase=n * 1.3, look=look))
    before = lines[index - 1] if index and lines[index].get("scene", scene_name) == scene_name else line
    last = spots.get(before["who"], speaker)
    word, age = "", 0
    for a, b, w in line["words"]:
        if a <= t:
            word, age = w, t - a
    talking = line["start"] <= t < line["end"]
    return dict(title=script["title"], picture=picture, previous=previous,
                mix=min(1.0, (t - switched) / 0.4), faces=drawn, focus=speaker, last=last,
                props=line.get("show", []), propAge=t - shown_since, who=line["who"] if talking else None,
                since=t - line["start"], shake=line.get("mood") == "shocked",
                open=float(env[min(int(t * FPS), len(env) - 1)]), word=word, wordAge=age)


def art_state_at(t, script, lines, env):
    index = max([i for i, l in enumerate(lines) if l["start"] <= t] or [0])
    line, art = lines[index], script["art"]
    scene_name, moods, swaps, shown_since = None, {}, {}, 0
    for i, l in enumerate(lines[: index + 1]):
        scene_name = l.get("scene", scene_name)
        moods[l["who"]] = l.get("mood", "neutral")
        swaps.update(l.get("swap", {}))
        if i == 0 or l.get("show", []) != lines[i - 1].get("show", []):
            shown_since = l["start"]
    scene = art["scenes"][scene_name]
    actors = []
    for n, (who, a) in enumerate(scene.get("actors", {}).items()):
        image = swaps.get(who, a["image"])
        spec = art["images"][image]
        face = None
        if spec.get("face", True) and spec["type"] == "character":
            face = {"x": 0.5, "y": 0.38, "w": 0.5, **spec.get("face_at", {})}
        look = 1 if a["x"] < 0.45 else -1 if a["x"] > 0.55 else 0
        actors.append(dict(id=who, image=image, x=a["x"], y=a["y"], h=a["h"], face=face,
                           mood=moods.get(who, "neutral"), phase=n * 1.3, look=look))
    word, age = "", 0
    for a, b, w in line["words"]:
        if a <= t:
            word, age = w, t - a
    talking = line["start"] <= t < line["end"]
    speaker = scene["actors"].get(line["who"], {})
    return dict(title=script["title"], background=scene["background"], actors=actors,
                props=line.get("show", []), propAge=t - shown_since, who=line["who"] if talking else None,
                since=t - line["start"], focus=speaker.get("x", 0.5), shake=line.get("mood") == "shocked",
                open=float(env[min(int(t * FPS), len(env) - 1)]), word=word, wordAge=age)


def data_url(path):
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def render(script_path, out_dir=ROOT / "out"):
    from playwright.sync_api import sync_playwright
    script = json.loads(Path(script_path).read_text(encoding="utf-8"))
    validate(script)
    illustrated = bool(script.get("art"))
    pictures = {}
    if illustrated:
        for name in script["art"]["images"]:
            pictures[name] = ROOT / "art" / script["id"] / f"{name}.png"
        absent = [n for n, p in pictures.items() if not p.exists()]
        if absent:
            raise ValueError(f"artwork missing ({', '.join(absent)}). Run: reel.py art {script['id']}")
    faces = {}
    if illustrated:
        faces = load_faces(script)
        for scene, names in pictures_by_scene(script).items():
            for name in names:
                for who, actor in script["art"]["scenes"][scene]["actors"].items():
                    if not face_for(faces, name, who, actor):
                        raise ValueError(f"no face position for {who} in {name}. Run: reel.py art {script['id']}")
    audio, rate, lines = build_timeline(script)
    total = len(audio) / rate
    hop = rate // FPS
    rms = np.array([np.sqrt(np.mean(audio[i:i + hop] ** 2)) for i in range(0, len(audio), hop)])
    env = np.clip(rms / (np.percentile(rms, 92) + 1e-9), 0, 1)
    cast = [] if illustrated else make_cast(script, list(dict.fromkeys(l["who"] for l in lines)))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{script['id']}.mp4"
    font = base64.b64encode((ROOT / "assets/Anton-Regular.ttf").read_bytes()).decode()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        wav = Path(tmp) / "voice.wav"
        sf.write(wav, audio, rate)
        try:
            browser = p.chromium.launch(channel="chrome")
        except Exception:
            browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920})
        stage = "stage_art.html" if illustrated else "stage.html"
        page.set_content((ROOT / "reel" / stage).read_text(encoding="utf-8"))
        page.add_style_tag(content=f"@font-face{{font-family:Anton;src:url(data:font/ttf;base64,{font})}}")
        page.evaluate("document.fonts.load('100px Anton')")
        if illustrated:
            page.evaluate("u=>load(u)", {n: data_url(p) for n, p in pictures.items()})
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-",
             "-i", str(wav), "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
             "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000", "-c:a", "aac", "-b:a", "128k",
             "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)
        for f in range(int(total * FPS)):
            t = f / FPS
            if not illustrated:
                state = state_at(t, script, cast, lines, env)
            else:
                index = max([i for i, l in enumerate(lines) if l["start"] <= t] or [0])
                scene = next(l["scene"] for l in reversed(lines[: index + 1]) if l.get("scene"))
                if "picture" in script["art"]["scenes"][scene]:
                    state = picture_state_at(t, script, lines, env, faces)
                else:
                    state = art_state_at(t, script, lines, env)
            page.evaluate("([t,s])=>draw(t,s)", [t, state])
            ff.stdin.write(page.screenshot(type="jpeg", quality=92))
        ff.stdin.close()
        if ff.wait():
            raise RuntimeError("ffmpeg failed")
        browser.close()
    print(f"{out}  ({total:.1f} s)")
    return out


if __name__ == "__main__":
    render(sys.argv[1])
