# Reel tool

Cartoon reels from a script file, with a human approval step before anything is posted.

    bash setup.sh                         # once; also needs ffmpeg installed
    python reel.py write 7                # LLM writes 7 drafts into scripts/
    python reel.py preview                # renders all drafts into out/
    python reel.py approve venus-birthday # only approved scripts can be posted
    python reel.py post --dry-run         # renders the next one, posts nothing
    python reel.py status

## Windows setup (VS Code)
1. Open this folder in VS Code (File > Open Folder), then Terminal > New Terminal.
2. Run `winget install Python.Python.3.12` and `winget install Gyan.FFmpeg`, then restart VS Code.
3. Run `.\setup.bat` (downloads about 350 MB of voice files, plus a browser).
4. Try it: `.venv\Scripts\python reel.py post --dry-run` after approving a script with
   `.venv\Scripts\python reel.py approve venus-birthday`.
   Use `.venv\Scripts\python` wherever this file says `python`.

## Illustrated episodes (OpenAI images)
1. Add a line to `.env`: `OPENAI_API_KEY=your-key` (never share or upload this file).
2. Install the one new library: `.venv\Scripts\python -m pip install -r requirements.txt`
3. Draw the sample: `.venv\Scripts\python reel.py art stomach-self`  (paid API calls)
4. Look at the pictures in `art\stomach-self`. Delete any you dislike and run step 3 again.
5. Make the video: `.venv\Scripts\python reel.py preview stomach-self`  (free)

If eyes and mouth sit in the wrong place on a character, add to that image in the script:
`"face_at": {"x": 0.5, "y": 0.4, "w": 0.5}` (centre across, centre down, width; all 0 to 1)
and run preview again.

`config.json`: `style` is `illustrated` or `shapes`; `image_model` and `image_quality`
(low, medium, high) control cost and detail. The `art` folder must be uploaded to GitHub,
and the automated runs need the repository secret `OPENAI_API_KEY`.

## Weekly routine
1. Sunday: the "Write this week's drafts" action creates drafts and preview videos.
2. You download the previews, open each script, **check every fact against its sources**,
   fix wording, and change `"status": "draft"` to `"status": "approved"`.
3. The daily action posts one approved reel. It skips days before `start_date` (config.json).

## One-time setup
1. **GitHub**: create a **public** repository and upload this folder (including `.github`).
   Public is needed because Instagram downloads the video from a release link.
   Anyone can then see your code, scripts and videos. Never put keys in files.
2. **Gemini key** (or Anthropic key): add as repository secret `GEMINI_API_KEY`
   (Settings → Secrets and variables → Actions). For Anthropic, add `ANTHROPIC_API_KEY`
   and set `llm_provider` to `anthropic` in config.json.
3. **Instagram**: switch the account to Creator or Business. At developers.facebook.com create
   an app, add Instagram "API setup with Instagram login", add your account, and generate a
   token with `instagram_business_basic` and `instagram_business_content_publish`.
   Add secrets `IG_USER_ID` and `IG_ACCESS_TOKEN`.
4. **Token refresh**: add secret `GH_SECRETS_TOKEN` (see refresh-token.yml).

## First live test
Set `start_date` to today and `trial_reels` to true (if your account has trial reels),
approve one script, and run "Post today's reel" by hand from the Actions tab.

## If a reel is stuck in "posting"
The publish call failed part-way. Look at Instagram: if it is there, set the status to
`posted`; if not, set it back to `approved`.

## Not yet verified
Posting has only been tested against fake replies. In particular, whether Instagram accepts a
GitHub release link as `video_url` is unknown until the first live test. If it does not,
swap `host_on_github` in reel/publish.py for another public host (for example Cloudflare R2).
Caption word timing is estimated from word length, not measured from the audio.

Font: Anton (SIL Open Font License, assets/OFL.txt). Voices: Kokoro (check its licence terms).
