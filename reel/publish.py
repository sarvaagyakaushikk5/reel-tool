"""Upload a rendered reel to YouTube as a Short (YouTube Data API v3)."""
import base64, hashlib, http.server, os, secrets, urllib.parse, webbrowser
import requests
from .render import ROOT
from .write import load_env

TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"


def need(name):
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is not set. Add it to .env (local) or repository secrets (GitHub).")
    return value


def check(response, doing):
    if not response.ok:
        raise RuntimeError(f"YouTube {doing}: {response.status_code} {response.text[:600]}")
    return response


def access_token():
    load_env()
    data = {"client_id": need("YOUTUBE_CLIENT_ID"), "client_secret": need("YOUTUBE_CLIENT_SECRET"),
            "refresh_token": need("YOUTUBE_REFRESH_TOKEN"), "grant_type": "refresh_token"}
    return check(requests.post(TOKEN_URL, data=data, timeout=60), "sign-in").json()["access_token"]


def metadata(script, config):
    clean = lambda s: s.replace("<", "").replace(">", "")
    tags = [h.lstrip("#") for h in script.get("hashtags", [])]
    description = (script["caption"] + "\n\n" + " ".join("#" + t for t in tags)
                   + "\n\nSources:\n" + "\n".join(script.get("sources", [])))
    return {
        "snippet": {"title": clean(script["title"])[:100], "description": clean(description)[:4900],
                    "tags": tags, "categoryId": "27", "defaultLanguage": "en"},
        "status": {"privacyStatus": config["privacy"],
                   "selfDeclaredMadeForKids": bool(config["made_for_kids"]),
                   "containsSyntheticMedia": bool(config["contains_synthetic_media"])},
    }


def upload(video, body, token):
    """Resumable upload in one piece. Returns (video id, privacy YouTube actually applied)."""
    size = video.stat().st_size
    start = check(requests.post(
        UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"},
        headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Type": "video/mp4",
                 "X-Upload-Content-Length": str(size)}, json=body, timeout=60), "start upload")
    with open(video, "rb") as f:
        done = check(requests.put(start.headers["Location"], data=f, timeout=900,
                                  headers={"Authorization": f"Bearer {token}",
                                           "Content-Type": "video/mp4"}), "upload").json()
    return done["id"], done.get("status", {}).get("privacyStatus")


def save_env(key, value, path=None):
    path = path or ROOT / ".env"
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    lines = [l for l in lines if l.partition("=")[0].strip() != key] + [f"{key}={value}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def authorize():
    """One-time sign-in on your own computer. Saves the refresh token into .env."""
    load_env()
    client_id, client_secret = need("YOUTUBE_CLIENT_ID"), need("YOUTUBE_CLIENT_SECRET")
    state, verifier = secrets.token_urlsafe(16), secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    got = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if query.get("state") == state:
                got.update(query)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Done. You can close this tab and return to VS Code.")

        def log_message(self, *args):
            pass

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        redirect = f"http://127.0.0.1:{server.server_port}"
        url = AUTH_URL + "?" + urllib.parse.urlencode({
            "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
            "access_type": "offline", "prompt": "consent", "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256"})
        print("Opening your browser. Pick the Google account / channel to post to.\n" + url)
        webbrowser.open(url)
        while not got:
            server.handle_request()
    if "code" not in got:
        raise SystemExit(f"sign-in failed: {got.get('error')}")
    reply = check(requests.post(TOKEN_URL, timeout=60, data={
        "client_id": client_id, "client_secret": client_secret, "code": got["code"],
        "code_verifier": verifier, "redirect_uri": redirect, "grant_type": "authorization_code"}),
        "sign-in").json()
    save_env("YOUTUBE_REFRESH_TOKEN", reply["refresh_token"])
    print("Saved YOUTUBE_REFRESH_TOKEN to .env")
