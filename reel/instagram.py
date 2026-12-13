"""Publish a finished film to Instagram as a Reel (Instagram Graph API, Unified Login).

Meta does not accept an upload. It fetches the file itself from a URL that must be
reachable from the public internet at the moment of the call, so the film goes onto a
GitHub release first and the release is deleted afterwards. That works because the
repository is public; on a private repository release assets are not public either and
this would need S3 or R2 instead.

Credentials, both repository secrets:
  INSTAGRAM_ACCESS_TOKEN   system-user token from the Unified Login configuration
  INSTAGRAM_USER_ID        the Instagram account id that token is scoped to
A system-user token does not expire, so there is no refresh step.
"""
import os
import subprocess
import time

import requests

GRAPH = "https://graph.facebook.com/v21.0"
CAPTION_LIMIT = 2200
# Instagram caps tags at five, ignores the rest, and treats a wall of generic ones as spam.
TAG_LIMIT = 5


def need(name):
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is not set. Add it to .env (local) or repository secrets.")
    return value


def check(response, doing):
    if not response.ok:
        raise RuntimeError(f"Instagram {doing}: {response.status_code} {response.text[:600]}")
    return response


def caption(data):
    """Title, caption and hashtags in one block, inside Instagram's limits.

    The hashtags are reserved first and the prose is trimmed to fit around them.
    Trimming the whole string instead drops the tags, which are the part that
    actually earns reach.
    """
    tags = [t.lstrip("#") for t in data.get("hashtags", [])][:TAG_LIMIT]
    tail = ("\n\n" + " ".join("#" + t for t in tags)) if tags else ""
    body = "\n\n".join(p for p in (data.get("title", "").strip(),
                                   data.get("caption", "").strip()) if p)
    room = CAPTION_LIMIT - len(tail)
    if room < 0:                       # absurdly long tags: keep them, drop the prose
        return tail[:CAPTION_LIMIT]
    if len(body) > room:
        body = body[:max(0, room - 1)].rstrip() + "\u2026"
    return body + tail


def run(args, must_work=True):
    done = subprocess.run(args, capture_output=True, text=True, timeout=600)
    if must_work and done.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:3])} failed: "
                           f"{(done.stderr or done.stdout)[:400]}")
    return done


def host(paths, tag):
    """Put files on a public GitHub release and return {filename: direct URL}."""
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        raise SystemExit(
            "GITHUB_REPOSITORY is not set, so the film cannot be put somewhere Meta can "
            "fetch it. Instagram needs a public URL; run this from the workflow, or set "
            "GITHUB_REPOSITORY and GH_TOKEN yourself.")
    if not os.environ.get("GH_TOKEN") and not os.environ.get("GITHUB_TOKEN"):
        raise SystemExit("GH_TOKEN is not set, so the release cannot be created.")
    run(["gh", "release", "create", tag, *[str(x) for x in paths],
         "--title", tag, "--notes", "Temporary host for an Instagram upload. Safe to delete."])
    urls = {x.name: f"https://github.com/{repo}/releases/download/{tag}/{x.name}" for x in paths}
    for name in urls:
        print(f"  hosted {name}")
    return urls


def unhost(tag):
    """Best effort: a leftover release is untidy, not broken."""
    done = run(["gh", "release", "delete", tag, "--yes", "--cleanup-tag"], must_work=False)
    print("  release removed" if done.returncode == 0
          else f"  could not remove release {tag}; delete it by hand")


def make_cover(video, at_seconds):
    """A still for the profile grid. Without one, Meta picks a frame itself.

    -ss before -i so ffmpeg seeks rather than decoding up to the timestamp.
    """
    cover = video.with_name(f"{video.stem}-cover.jpg")
    done = run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at_seconds}",
                "-i", str(video), "-frames:v", "1", "-q:v", "2", str(cover)], must_work=False)
    if done.returncode != 0 or not cover.exists() or not cover.stat().st_size:
        print("  no cover frame could be made; Instagram will choose one")
        return None
    print(f"  cover frame at {at_seconds}s ({cover.stat().st_size / 1e3:.0f} KB)")
    return cover


def wait_for_container(container_id, token, seconds):
    """Publishing before Meta has finished processing fails, so poll first."""
    deadline = time.time() + seconds
    last = None
    while time.time() < deadline:
        time.sleep(10)
        status = check(requests.get(
            f"{GRAPH}/{container_id}",
            params={"fields": "status_code,status", "access_token": token},
            timeout=60), "status check").json()
        code = status.get("status_code")
        if code != last:
            print(f"  container {container_id}: {code}")
            last = code
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram rejected the video: {status.get('status')}")
    raise RuntimeError(f"Instagram was still processing after {seconds}s "
                       f"(last status {last}). Nothing was published.")


def post(video, data, film):
    """Upload and publish. Returns the Instagram media id."""
    token, user = need("INSTAGRAM_ACCESS_TOKEN"), need("INSTAGRAM_USER_ID")
    tag = f"film-{data['id']}"
    cover = make_cover(video, film.get("cover_seconds", 2.0))
    urls = host([video] + ([cover] if cover else []), tag)
    try:
        body = {
            "media_type": "REELS",
            "video_url": urls[video.name],
            "caption": caption(data),
            "share_to_feed": "true" if film.get("share_to_feed", True) else "false",
            "access_token": token,
        }
        if cover:
            body["cover_url"] = urls[cover.name]
        container = check(requests.post(f"{GRAPH}/{user}/media", timeout=120,
                                        data=body), "container create").json()
        container_id = container["id"]
        wait_for_container(container_id, token, film.get("poll_seconds", 600))
        published = check(requests.post(f"{GRAPH}/{user}/media_publish", timeout=120, data={
            "creation_id": container_id, "access_token": token,
        }), "publish").json()
        media_id = published["id"]
        # The media id is not the shortcode, so ask for the real link rather than build one.
        link = requests.get(f"{GRAPH}/{media_id}",
                            params={"fields": "permalink", "access_token": token}, timeout=60)
        return media_id, (link.json().get("permalink") if link.ok else None)
    finally:
        unhost(tag)  # take the file down whether or not the post worked
