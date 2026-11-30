"""Line audio. Gemini voices act each line; every clip is saved and reused, so the posted video
sounds exactly like the preview. Kokoro (local, flat) stays available with "voice_engine": "kokoro"."""
import base64, hashlib, io, json, os, time
from pathlib import Path
import numpy as np
import requests
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODEL = "gemini-3.8-flash-tts"
# Scripts name a local voice; this is the Gemini voice used in its place.
VOICES = {"am_puck": "Puck", "af_bella": "Leda", "bm_george": "Algenib", "bf_emma": "Kore"}
MOODS = {"neutral": "lively and conversational", "curious": "curious, leaning in, rising pitch",
         "shocked": "shocked and loud, almost gasping", "grumpy": "grumpy, annoyed, biting",
         "happy": "delighted, grinning, playful"}


def direction(line, member):
    """What to say, with which voice, and how."""
    voice = member.get("gemini_voice") or VOICES.get(member.get("voice"), "Puck")
    delivery = line.get("delivery") or MOODS[line.get("mood", "neutral")]
    style = "; ".join(s for s in (member.get("style"), delivery) if s)
    return line.get("say") or line["text"], voice, style


def clip_path(script, line, member, config):
    key = json.dumps([config.get("tts_model", MODEL), *direction(line, member)])
    return ROOT / "voices" / script["id"] / (hashlib.sha1(key.encode()).hexdigest()[:16] + ".wav")


def request_speech(text, voice, style, model):
    body = {"model": model, "response_format": {"type": "audio"},
            "input": [{"type": "user_input", "content": [{
                "type": "text", "text": text,
                "annotations": [{"type": "speech_metadata", "style": style}]}]}],
            "generation_config": {"speech_config": [{"voice": voice}]}}
    for attempt in range(6):
        r = requests.post(URL, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
                          json=body, timeout=180)
        daily = r.status_code == 429 and "per day" in r.text
        if daily or r.status_code not in (429, 500, 503) or attempt == 5:
            break
        print(f"  voice service busy ({r.status_code}), waiting 30 s ...", flush=True)
        time.sleep(30)
    if daily:  # ValueError lets preview skip this video and carry on; finished clips stay saved
        raise ValueError("Gemini's daily voice limit is used up. Clips made so far are saved: run "
                         "preview again after the reset, or enable billing in Google AI Studio")
    if not r.ok:
        raise SystemExit(f"Gemini voice error {r.status_code}: {r.text[:600]}")
    for step in r.json().get("steps", []):
        for part in step.get("content", []):
            if part.get("type") == "audio" and part.get("data"):
                return base64.b64decode(part["data"])
    raise SystemExit(f"Gemini returned no audio: {r.text[:600]}")


def gemini_line(script, line, member, config):
    path = clip_path(script, line, member, config)
    if not path.exists():
        from .write import load_env
        load_env()
        if not os.environ.get("GEMINI_API_KEY"):
            raise ValueError("voice clips missing. Add GEMINI_API_KEY to .env and run preview, "
                             'or set "voice_engine": "kokoro" in config.json')
        data = request_speech(*direction(line, member), config.get("tts_model", MODEL))
        sf.read(io.BytesIO(data))  # never save something that is not audio
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    audio, rate = sf.read(path, dtype="float32")
    return (audio.mean(axis=1) if audio.ndim > 1 else audio), rate


def trim(audio):
    """Cut silence at both ends so lines snap together."""
    loud = np.flatnonzero(np.abs(audio) > 0.01)
    return audio[max(0, loud[0] - 400): loud[-1] + 1200] if loud.size else audio
