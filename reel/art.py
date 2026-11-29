"""Generate the artwork for an illustrated script with OpenAI's image API."""
import base64, io, json, os
from pathlib import Path
import requests
from PIL import Image
from .render import ROOT, validate
from .write import load_env

API = "https://api.openai.com/v1/images"
STYLE = ("2D cartoon illustration for an educational short: clean dark outlines, rich flat colours "
         "with soft cel shading, detailed and textured, friendly and a little funny. Original design. "
         "No text, letters, logos or watermarks. ")
KINDS = {
    "background": ("1024x1536", "opaque",
                   "A full background scene, vertical. No characters. Keep the lower fifth uncluttered. "),
    "character": ("1024x1024", "transparent",
                  "One single character, whole body, centred, on a transparent background. "),
    "prop": ("1024x1024", "transparent", "One single object, centred, on a transparent background. "),
}
NO_FACE = ("It has NO face: no eyes, eyebrows, nose or mouth. Leave a large smooth area in the upper "
           "middle, because a face is added later. ")


def folder(script):
    return ROOT / "art" / script["id"]


def missing(script):
    return [n for n in script.get("art", {}).get("images", {}) if not (folder(script) / f"{n}.png").exists()]


def full_prompt(spec):
    text = STYLE + KINDS[spec["type"]][2]
    if spec["type"] == "character" and spec.get("face", True):
        text += NO_FACE
    if spec.get("from"):
        text += "Keep the same design, colours, size and framing as the reference image, except: "
    return text + spec["prompt"]


def request_image(spec, reference, config):
    size, background, _ = KINDS[spec["type"]]
    fields = {"model": config["image_model"], "prompt": full_prompt(spec), "size": size,
              "quality": config["image_quality"], "background": background, "output_format": "png"}
    head = {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"}
    if reference:
        with open(reference, "rb") as f:
            r = requests.post(f"{API}/edits", headers=head, data=fields,
                              files=[("image[]", (reference.name, f, "image/png"))], timeout=600)
    else:
        r = requests.post(f"{API}/generations", headers=head, json=fields, timeout=600)
    if not r.ok:
        raise SystemExit(f"OpenAI error {r.status_code}: {r.text[:600]}")
    return base64.b64decode(r.json()["data"][0]["b64_json"])


def make(script_path):
    """Create only the images that don't exist yet. Delete a PNG to have it redrawn."""
    load_env()
    script = json.loads(Path(script_path).read_text(encoding="utf-8"))
    validate(script)
    if not script.get("art"):
        print(f"{script['id']}: no 'art' section (old shapes style), nothing to draw")
        return
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    todo = missing(script)
    if not todo:
        print(f"{script['id']}: all images already exist")
        return
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY is not set. Add it as a line in the .env file.")
    images = script["art"]["images"]
    todo.sort(key=lambda n: bool(images[n].get("from")))  # originals before variants
    out = folder(script)
    out.mkdir(parents=True, exist_ok=True)
    print(f"{script['id']}: generating {len(todo)} image(s) with {config['image_model']} (paid API calls)")
    for n, name in enumerate(todo, 1):
        spec = images[name]
        print(f"  {n}/{len(todo)} {name} ...", flush=True)
        reference = out / f"{spec['from']}.png" if spec.get("from") else None
        data = request_image(spec, reference, config)
        picture = Image.open(io.BytesIO(data)).convert("RGBA")
        # Cut away empty margins so positions and sizes are predictable.
        if spec["type"] != "background":
            box = picture.getchannel("A").point(lambda a: 255 if a > 20 else 0).getbbox()
            if box:
                picture = picture.crop(box)
        picture.save(out / f"{name}.png")
    print(f"Saved to {out}. Open the images and delete any you want redrawn.")
