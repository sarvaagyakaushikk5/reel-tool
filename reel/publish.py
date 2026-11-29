"""Publish a rendered reel with the Instagram API (Instagram Login)."""
import os, time
import requests

GRAPH = "https://graph.instagram.com"


def host_on_github(video):
    """Upload the MP4 as a release asset and return its public URL (repo must be public)."""
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    head = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    api = f"https://api.github.com/repos/{repo}/releases"
    r = requests.get(f"{api}/tags/media", headers=head, timeout=60)
    if r.status_code == 404:
        r = requests.post(api, headers=head, json={"tag_name": "media", "name": "media"}, timeout=60)
    r.raise_for_status()
    release = r.json()
    for asset in release.get("assets", []):
        if asset["name"] == video.name:
            requests.delete(asset["url"], headers=head, timeout=60).raise_for_status()
    r = requests.post(release["upload_url"].split("{")[0], params={"name": video.name},
                      headers={**head, "Content-Type": "video/mp4"}, data=video.read_bytes(), timeout=600)
    r.raise_for_status()
    return r.json()["browser_download_url"]


def call(method, path, config, **params):
    r = requests.request(method, f"{GRAPH}/{config['graph_api_version']}/{path}",
                         headers={"Authorization": f"Bearer {os.environ['IG_ACCESS_TOKEN']}"},
                         params=params if method == "GET" else None,
                         data=params if method == "POST" else None, timeout=120)
    if not r.ok:
        raise RuntimeError(f"Instagram {path}: {r.status_code} {r.text[:500]}")
    return r.json()


def publish(video_url, caption, config, sleep=time.sleep):
    user = os.environ["IG_USER_ID"]
    extra = {}
    if config.get("trial_reels"):
        extra["trial_params"] = '{"graduation_strategy":"MANUAL"}'
    box = call("POST", f"{user}/media", config, media_type="REELS", video_url=video_url,
               caption=caption, is_ai_generated="true", **extra)["id"]
    for _ in range(30):
        status = call("GET", box, config, fields="status_code,status")
        if status.get("status_code") == "FINISHED":
            return call("POST", f"{user}/media_publish", config, creation_id=box)["id"]
        if status.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram rejected the video: {status}")
        sleep(20)
    raise RuntimeError("Instagram was still processing after 10 minutes")
