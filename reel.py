#!/usr/bin/env python3
"""Commands: topics [--add] | write [n] | art <id> | preview [file] | approve <id>... | auth |
post [--dry-run] | status | film-brief [--force] | film-post [--dry-run]"""
import datetime as dt, json, sys
from pathlib import Path
from reel.render import ROOT, face_for, load_faces, pictures_by_scene, render, speaker, validate
from reel.voice import clip_path


def scripts(status):
    found = [(p, json.loads(p.read_text(encoding="utf-8"))) for p in (ROOT / "scripts").glob("*.json")]
    return sorted([(p, s) for p, s in found if s.get("status") == status],
                  key=lambda x: (x[1].get("approved_on", ""), x[0].name))


def save(path, script):
    path.write_text(json.dumps(script, indent=1) + "\n")


def post(dry_run=False, today=None):
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    today = today or dt.datetime.now(dt.timezone.utc).date()
    if not dry_run:
        if today < dt.date.fromisoformat(config["start_date"]):
            print(f"not posting before {config['start_date']}")
            return
        if any(s.get("posted_on") == today.isoformat() for _, s in scripts("posted")):
            print("already posted today")
            return
        stuck = scripts("posting")
        if stuck:
            raise SystemExit(f"{stuck[0][0].name} is stuck in 'posting'. Check YouTube Studio, then set "
                             "its status to 'posted' or 'approved'.")
    queue = scripts("approved")
    if not queue:
        raise SystemExit("nothing approved to post")
    path, script = queue[0]
    video = render(path)
    from reel.publish import access_token, metadata, upload
    body = metadata(script, config)
    if dry_run:
        print("DRY RUN, nothing posted:", script["id"])
        print(body["snippet"]["title"] + "\n\n" + body["snippet"]["description"])
        return
    token = access_token()  # fails here, before anything changes, if sign-in is broken
    script["status"] = "posting"  # stops a second upload if anything below fails
    save(path, script)
    video_id, privacy = upload(video, body, token)
    script.update(status="posted", posted_on=today.isoformat(), video_id=video_id)
    save(path, script)
    print("posted", script["id"], f"https://youtube.com/shorts/{video_id}")
    if privacy != config["privacy"]:
        print(f"WARNING: asked for {config['privacy']} but YouTube set {privacy}. Check YouTube Studio.")


def main(args):
    cmd, rest = (args[0], args[1:]) if args else ("status", [])
    if cmd == "topics":
        from reel.topics import find
        find(add="--add" in rest)
    elif cmd == "write":
        from reel.write import write
        write(int(rest[0]) if rest else 7)
    elif cmd == "art":
        from reel.art import make
        targets = [str(p) for p, _ in scripts("draft")] if rest == ["--all-drafts"] else rest
        if not rest:
            raise SystemExit("say which script: reel.py art <id>   (or --all-drafts)")
        for name in targets:
            path = Path(name) if name.endswith(".json") else ROOT / "scripts" / f"{name}.json"
            try:
                make(path)
            except ValueError as e:  # one refused or broken script must not stop the others
                print(f"skipped {path.stem}: {e}")
    elif cmd == "preview":
        for p in rest or [str(p) for p, _ in scripts("draft")]:
            if not p.endswith(".json"):
                p = str(ROOT / "scripts" / f"{p}.json")
            try:
                render(p)
            except ValueError as e:
                print(f"skipped {Path(p).stem}: {e}")
    elif cmd == "approve":
        for ident in rest:
            path = ROOT / "scripts" / f"{ident}.json"
            script = json.loads(path.read_text(encoding="utf-8"))
            if script.get("status") != "draft":
                raise SystemExit(f"{ident} is '{script.get('status')}', not a draft")
            validate(script)
            absent = [n for n in script.get("art", {}).get("images", {})
                      if not (ROOT / "art" / ident / f"{n}.png").exists()]
            if absent:
                raise SystemExit(f"{ident} has no artwork yet. Run art and preview first.")
            if script.get("art"):
                faces = load_faces(script)
                for scene, names in pictures_by_scene(script).items():
                    actors = script["art"]["scenes"][scene]["actors"]
                    if not all(face_for(faces, n, who, a) for n in names for who, a in actors.items()):
                        raise SystemExit(f"{ident} has no face positions yet. Run art and preview first.")
            config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
            if config.get("voice_engine") == "gemini" and not all(
                    clip_path(script, line, speaker(script, line["who"]), config).exists()
                    for line in script["lines"]):
                raise SystemExit(f"{ident} has no voice clips yet. Run preview and listen first.")
            script.update(status="approved", approved_on=dt.datetime.now(dt.timezone.utc).isoformat())
            save(path, script)
            print("approved", ident)
    elif cmd == "auth":
        from reel.publish import authorize
        authorize()
    elif cmd == "post":
        post("--dry-run" in rest)
    elif cmd == "film-brief":
        from reel.film import brief
        brief(force="--force" in rest)
    elif cmd == "film-post":
        from reel.film import film_post
        film_post("--dry-run" in rest)
    elif cmd == "status":
        for status in ("draft", "approved", "posting", "posted"):
            print(f"{status:9}", [s["id"] for _, s in scripts(status)])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
