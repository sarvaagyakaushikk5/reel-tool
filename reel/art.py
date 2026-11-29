"""Generate the artwork for an illustrated script with OpenAI's image API."""
import base64, io, json, os
from pathlib import Path
import requests
from PIL import Image, ImageDraw
from .render import ROOT, face_for, load_faces, pictures_by_scene, validate
from .write import load_env, parse

API = "https://api.openai.com/v1/images"
STYLE = ("2D cartoon illustration for an educational short: clean dark outlines, rich flat colours "
         "with soft cel shading, detailed and textured, friendly and a little funny. Original design. "
         "No text, letters, logos or watermarks. ")
KINDS = {
    "scene": ("1024x1536", "opaque",
              "One complete vertical scene with the characters drawn into it as part of the "
              "environment: touching or rooted in their surroundings, with the same lighting, "
              "shading and line weight as everything else. The characters are large. None of them "
              "has a face: no eyes, eyebrows, nose or mouth, only a large smooth blank area facing "
              "the viewer where a face will be added later. Keep the characters between 30% and 70% "
              "from the top and inside the middle 70% of the width. Keep the top fifth and bottom "
              "quarter calm and uncluttered. "),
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
    if spec.get("from") and spec["type"] == "scene":
        text += ("Edit the reference image. Keep the composition, camera, positions, sizes and blank "
                 "face areas exactly as they are. Change only this: ")
    elif spec.get("from"):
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


def find_faces(path, actors, config):
    """Ask Claude where each blank face area is. Returns fractions of the picture."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is needed to place faces. Add it to .env.")
    picture = Image.open(path).convert("RGB")
    picture.thumbnail((1024, 1536))
    w, h = picture.size
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=90)
    who = "\n".join(f'- "{name}": {a["look"]}' for name, a in actors.items())
    question = (f"This cartoon picture is {w}x{h} pixels. These characters were drawn without faces:\n"
                f"{who}\nFor each, find the smooth blank area where its face belongs. Reply with only "
                'JSON like {"name": {"cx": 0, "cy": 0, "w": 0}} in pixels: centre of where the eyes '
                "and mouth should sit (cx, cy is the eye line) and the width of the blank area.")
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
        json={"model": config["llm_model"]["anthropic"], "max_tokens": 8000, "messages": [{
            "role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.b64encode(buffer.getvalue()).decode()}},
                {"type": "text", "text": question}]}]}, timeout=180)
    if not r.ok:
        raise SystemExit(f"Anthropic error {r.status_code}: {r.text[:600]}")
    found = parse("".join(b.get("text", "") for b in r.json()["content"]))
    result = {}
    for name in actors:
        spot = found.get(name) or {}
        try:
            x, y, fw = spot["cx"] / w, spot["cy"] / h, spot["w"] / w
        except (KeyError, TypeError):
            raise SystemExit(f"Claude could not find a face area for {name!r} in {path.name}. "
                             "Delete that picture and run art again.")
        if not (0 < x < 1 and 0 < y < 1 and 0.03 < fw < 0.9):
            raise SystemExit(f"Odd face position for {name!r} in {path.name}: {spot}. Run art again.")
        result[name] = {"x": round(x, 4), "y": round(y, 4), "w": round(fw, 4)}
    return result


def check_picture(path, spots, out):
    """Save a copy with simple eyes and mouths marked, so placement can be checked by eye."""
    picture = Image.open(path).convert("RGB")
    draw = ImageDraw.Draw(picture)
    for spot in spots.values():
        x, y, u = spot["x"] * picture.width, spot["y"] * picture.height, spot["w"] * picture.width / 4
        for side in (-1, 1):
            ex, r = x + side * u * 0.95, u * 0.66
            draw.ellipse((ex - r, y - r, ex + r, y + r), fill="white", outline="black", width=5)
            draw.ellipse((ex - r * 0.4, y - r * 0.4, ex + r * 0.4, y + r * 0.4), fill="black")
        draw.arc((x - u * 0.6, y + u * 0.7, x + u * 0.6, y + u * 1.7), 20, 160, fill="black", width=7)
    picture.save(out)


def place_faces(script, config):
    out, faces = folder(script), load_faces(script)
    for scene, names in pictures_by_scene(script).items():
        actors = script["art"]["scenes"][scene]["actors"]
        for name in names:
            unknown = {who: a for who, a in actors.items() if not face_for(faces, name, who, a)}
            if unknown:
                print(f"  finding faces in {name} ...", flush=True)
                faces.setdefault(name, {}).update(find_faces(out / f"{name}.png", unknown, config))
                (out / "faces.json").write_text(json.dumps(faces, indent=1) + "\n", encoding="utf-8")
            spots = {who: face_for(faces, name, who, a) for who, a in actors.items()}
            check_picture(out / f"{name}.png", spots, out / f"check_{name}.png")
            print(f"  face check: {out / f'check_{name}.png'}")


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
        place_faces(script, config)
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
        if spec["type"] not in ("background", "scene"):
            box = picture.getchannel("A").point(lambda a: 255 if a > 20 else 0).getbbox()
            if box:
                picture = picture.crop(box)
        picture.save(out / f"{name}.png")
        faces = load_faces(script)
        if faces.pop(name, None):  # a redrawn picture needs its faces found again
            (out / "faces.json").write_text(json.dumps(faces, indent=1) + "\n", encoding="utf-8")
    place_faces(script, config)
    print(f"Saved to {out}. Open the images and delete any you want redrawn.")
