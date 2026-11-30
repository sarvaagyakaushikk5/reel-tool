"""Write draft scripts for the next topics with an LLM. Drafts always need human approval."""
import json, os, re
from pathlib import Path
import requests
from .render import ROOT, validate

PROMPT = """You write scripts for a 25-40 second English cartoon reel.
Characters: "pip" (curious water droplet, asks what the viewer is thinking), "moss" (grumpy old
pebble, explains), "zap" (excitable spark, makes the wrong guess), and "guest" (the topic itself,
speaking in first person). Use "guest" plus at most two hosts.
Rules: start mid-problem in the first line, no greetings. Short spoken sentences. 60-90 words.
Every factual claim must be true and supported by a reputable source (agency, university,
encyclopedia, journal). If the topic's premise is false or disputed, say so in the script.
End with a payoff or a line that loops back to the start.

Topic: {topic}

Reply with only JSON:
{{"id":"lowercase-hyphen-slug","title":"...","caption":"...","hashtags":["..."],
"sources":["https://..."],"background":"space|sky|ocean|land|night|plum",
"guest":{{"kind":"planet|blob","color":"#rrggbb","voice":"bf_emma"}},
"lines":[{{"who":"guest|pip|moss|zap","text":"...","mood":"neutral|curious|shocked|grumpy|happy",
"prop":null}}]}}
"prop" is null or one of: question, bang, sun, spin, orbit, sunrise. Use sun/spin/orbit/sunrise
only when the line is literally about that."""


def load_env(path=ROOT / ".env"):
    """Read KEY=value lines from .env (local testing). Real environment variables win."""
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            value = value.strip().strip('"').strip("'")
            if sep and value and not key.strip().startswith("#"):
                os.environ.setdefault(key.strip(), value)


ART_PROMPT = """You write and storyboard a 25-40 second English cartoon reel with illustrated art.
The topic's "characters" are the things involved (a cell, an organ, an object), speaking in first
person with attitude. Start mid-problem in the first line. Short spoken sentences, 60-90 words.
Something should visibly change during the reel. Every factual claim must be true and supported by a
reputable source. If the premise is false or disputed, say so in the script. Original characters
only; no brands, famous characters or real people.

Topic: {topic}

How it is drawn: each scene is ONE picture that already contains its characters, drawn as part of
the place (attached to it, sitting in it). Characters are drawn without faces; moving eyes and mouths
are added later, so characters never walk around. Changes are edits of the same picture.

Reply with only JSON in exactly this shape:
{{"id":"lowercase-hyphen-slug","title":"short on-screen title","caption":"...","hashtags":["..."],
"sources":["https://..."],
"cast":{{"name":{{"voice":"am_puck|af_bella|bm_george|bf_emma","speed":1.05,"style":"the character's manner of speaking, a few words"}}}},
"art":{{
 "images":{{
  "main":{{"type":"scene","prompt":"the place in detail, then each character: shape, colour, where it is (left/right) and how it is joined to the place"}},
  "main_changed":{{"type":"scene","from":"main","prompt":"only what changes"}},
  "thing":{{"type":"prop","prompt":"a tool or object that appears"}}}},
 "scenes":{{"main":{{"picture":"main","actors":{{"name":{{"look":"short description to find it: colour, shape, side"}}}}}}}}}},
"lines":[{{"scene":"main","who":"name","text":"...","mood":"neutral|curious|shocked|grumpy|happy",
"delivery":"how this line is acted, 2-8 words","say":"optional","picture":"main_changed","show":[{{"image":"thing","x":0.5,"y":0.35,"h":0.18}}]}}]}}
Rules: at most 6 images and 2 scenes. At most 3 characters per scene, large, side by side, not
overlapping. Write "delivery" for every line and vary the emotion so it sounds acted. "say" is
only for adding at most 3 sounds like <gasp>, <chuckle>, <sigh> or <short pause>, or CAPITALS for
stress; its words must be exactly those of "text". "picture" is optional and switches the scene to an edited version from that line on.
"show" is optional: x, y are the centre and h the height as fractions of the screen. Never describe
a face."""


def ask(prompt, config):
    provider = config["llm_provider"]
    model = config["llm_model"][provider]
    if provider == "gemini":
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
            json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=180)
        r.raise_for_status()
        return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
        json={"model": model, "max_tokens": 8000, "messages": [{"role": "user", "content": prompt}]},
        timeout=180)
    r.raise_for_status()
    return "".join(b.get("text", "") for b in r.json()["content"])


def parse(reply):
    match = re.search(r"\{.*\}", reply, re.S)
    if not match:
        raise ValueError("no JSON in model reply")
    return json.loads(match.group(0))


def write(count=7):
    load_env()
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    folder = ROOT / "scripts"
    done = {json.loads(p.read_text(encoding="utf-8")).get("topic") for p in folder.glob("*.json")}
    topics = [t.strip() for t in (ROOT / "topics.txt").read_text(encoding="utf-8").splitlines()
              if t.strip() and not t.startswith("#") and t.strip() not in done]
    made = []
    for topic in topics[:count]:
        for attempt in (1, 2, 3):
            try:
                script = parse(ask((ART_PROMPT if config.get("style") == "illustrated" else PROMPT).format(topic=topic), config))
                validate(script)
                path = folder / f"{script['id']}.json"
                if path.exists():
                    raise ValueError("id already used")
                break
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                print(f"{topic}: attempt {attempt} failed: {e}")
        else:
            continue
        script = {"id": script.pop("id"), "status": "draft", "topic": topic, **script}
        path.write_text(json.dumps(script, indent=1) + "\n")
        made.append(path)
        print("draft:", path.name)
    if topics and not made:
        raise SystemExit("no drafts could be written")
    return made
