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

## Single-picture episodes (characters drawn into the scene)
    .venv\Scripts\python reel.py art stomach-scene       # draws pictures, then Claude places faces
    .venv\Scripts\python reel.py preview stomach-scene
`art` needs both OPENAI_API_KEY and ANTHROPIC_API_KEY. Open `art\stomach-scene\check_*.png`
to see where faces will go. To move one, add `"face_at": {"x": 0.3, "y": 0.5, "w": 0.2}` to that
actor in the script (fractions of the picture), or delete `faces.json` to have them found again.
Delete a picture to redraw it; redraw its edited versions too.

## Find topics that are already working
    .venv\Scripts\python reel.py topics          # writes out\topic_ideas.md
    .venv\Scripts\python reel.py topics --add    # also puts them first in topics.txt
Needs `YOUTUBE_API_KEY` in `.env`: Google Cloud console, same project, APIs & Services,
Credentials, Create credentials, API key; restrict it to YouTube Data API v3.
It reads only titles and view counts and turns them into neutral questions. It never fetches
transcripts or footage. Check each topic and every script before approving.
Change what it searches with `"finder"` in `config.json`: `queries`, `min_views`,
`published_within_days`. Each query uses one of the 100 searches YouTube allows per day.

## Voices
`"voice_engine": "gemini"` in `config.json` uses Gemini speech, which acts each line from its mood.
It needs `GEMINI_API_KEY` in `.env` (from aistudio.google.com). `preview` makes the clips and saves
them in `voices\`; commit that folder, so the posting job uses the same takes without a key.
- Direct a line with `"delivery": "terrified whisper"`; add sounds with
  `"say": "<gasp> Slime? That's your whole plan?"` (same words as `text`).
- A character can have `"gemini_voice": "Charon"` and `"style": "gruff old guard"`.
- For a new take, delete `voices\<id>` and preview again.
- `"voice_engine": "kokoro"` goes back to the free local voices.

## Weekly routine
1. Sunday: the "Write this week's drafts" action creates drafts and preview videos.
2. You download the previews, open each script, **check every fact against its sources**,
   fix wording, and change `"status": "draft"` to `"status": "approved"`.
3. The daily action posts one approved reel. It skips days before `start_date` (config.json).

## One-time setup
1. **GitHub**: create a repository and upload this folder (including `.github`).
   A private repository also works for YouTube (GitHub limits free minutes for private ones).
   Never put keys in files other than your local `.env`.
2. **Gemini key** (or Anthropic key): add as repository secret `GEMINI_API_KEY`
   (Settings → Secrets and variables → Actions). For Anthropic, add `ANTHROPIC_API_KEY`
   and set `llm_provider` to `anthropic` in config.json.
3. **YouTube**: at console.cloud.google.com create a project, enable "YouTube Data API v3",
   set up the OAuth consent screen (External) and **publish it to "In production"** (in "Testing"
   the sign-in expires after 7 days). Create an OAuth client of type **Desktop app**.
4. Add `YOUTUBE_CLIENT_ID` and `YOUTUBE_CLIENT_SECRET` to `.env`, then run
   `.venv\\Scripts\\python reel.py auth`. It saves `YOUTUBE_REFRESH_TOKEN` to `.env`.
5. Add the same three names as GitHub repository secrets.

config.json: `privacy` (public, unlisted, private), `made_for_kids` and
`contains_synthetic_media` are declarations you are responsible for.

## First live test
Set `start_date` to today and `privacy` to `private`, approve one script, and run
`reel.py post`. Check it in YouTube Studio, then set `privacy` back to `public` and restore
`start_date`.

## If a script is stuck in "posting"
The upload failed part-way. Look in YouTube Studio: if the video is there, set the status to
`posted`; if not, set it back to `approved`.

## Not yet verified
Uploading has only been tested against fake replies. Caption word timing is estimated from
word length.

Font: Anton (SIL Open Font License, assets/OFL.txt). Voices: Kokoro (check its licence terms).
