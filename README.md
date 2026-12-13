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

## Claude films (lemo-opuscar)

A second, independent way to make a short: Claude Code directs and renders a film in code using
the [lemo-opuscar](https://github.com/lemomo-ai/lemo-opuscar) skill. It shares `topics.txt` and
`reel/publish.py` with the illustrated pipeline and nothing else. `scripts/`, `post.yml` and
`write.yml` are untouched; films keep their own state in `films/`.

Off by default. To turn it on, set the repository **variable** `ENABLE_CLAUDE_FILM` to `1`
(Settings -> Secrets and variables -> Actions -> Variables). Unset it and the job stops running.

One-time setup:

1. `claude setup-token` on your own machine, then save the result as the repository **secret**
   `CLAUDE_CODE_OAUTH_TOKEN`. This bills to your Claude subscription, not the Anthropic API.
   The token belongs to whoever ran the command.
2. Check that `film.brief_model` in `config.json` (`gpt-6.2-sol`) is reachable with your key.
3. `ENABLE_CLAUDE_FILM=1`, then run the workflow by hand once (Actions -> Post a Claude film ->
   Run workflow -> tick "force") before trusting the schedule.

How a run goes:

- `python reel.py film-brief` decides whether today is a film day (`film.every_days`) and takes
  the next unused line of `topics.txt`. It sends OpenAI the topic, the style catalogue and the
  styles used recently, and OpenAI picks the style and writes the brief and YouTube metadata.
  A style it returns that is not in the pool is rejected and the least recently used one is taken
  instead, so the library is never handed a folder it does not have. Writes `films/pending.json`
  and `out/film_prompt.txt`.
- `claude-code-action` installs the plugin and runs `/lemo-opuscar:lemo-opuscar` with that brief.
- `python reel.py film-post` finds the finished film and uploads it as **unlisted**, so you
  review it and make it public yourself. It picks by stream, not by size: a project folder holds
  per-scene clips and sometimes a silent video-only render alongside the real film, and the
  biggest file is not the finished one. It takes the longest mp4 that has both an audio and a
  video stream, and stops rather than publishing a silent short.

`config.json` -> `film`:

| key | default | what it does |
| --- | --- | --- |
| `enabled` | `false` | local switch; the `ENABLE_CLAUDE_FILM` variable overrides it |
| `every_days` | `2` | the cron runs daily, this decides which days make a film |
| `seconds_min` / `seconds_max` | `30` / `45` | the range; the model picks a length to suit the topic |
| `width` / `height` | `720` / `1280` | vertical, for Shorts |
| `narration` | `false` | `true` adds a narrator, and a good deal of render time |
| `privacy` | `"unlisted"` | `"public"` posts straight to the channel |
| `brief_model` | `"gpt-6.2-sol"` | the OpenAI model that writes the brief |
| `require_audio` | `true` | refuse to upload a film with no audio stream |
| `platforms` | `["youtube"]` | where to publish; add `"instagram"` once its secrets exist |
| `share_to_feed` | `true` | Instagram: also show the Reel on the profile grid |
| `cover_seconds` | `2.0` | Instagram: which frame becomes the grid thumbnail |
| `poll_seconds` | `600` | Instagram: how long to wait for Meta to process the video |
| `styles` | 14 explainer styles | the pool OpenAI chooses from |

Why 14 of the library's 99 styles: the rest either need something this pipeline cannot supply or
are not explainers. Out go the three that need an image generator, the WebGL and point-cloud
styles that push a render past an hour, `caption-news` (needs real footage, and is 16:9),
`dataviz` and `pen-plotter` (need a real traceable dataset, so the failure mode is invented
numbers), and `transit-map` and `silhouette-rhythm` (a network-map style and a music-video
style). Each entry in `STYLES` in `reel/film.py` carries a line on what that style is for, and
that is what OpenAI chooses from. Add one by putting its folder name and a description there.

Costs and limits, roughly: 30-60 minutes of Actions time per film (free and unlimited on a public
repo; 2,000 minutes/month free on a private one), plus a long agentic run against your Claude
plan. On Pro, every other day with Sonnet is about the ceiling; daily will hit rate limits.

### Written for reach

The brief asks for specific things because of how the two platforms rank short video. None of
this is styling; each line targets a signal.

- **The opening 1.5 seconds** must pose a question or a contradiction, with the answer withheld.
  Hook retention is the gate on YouTube Shorts: nothing in the title, description or posting time
  compensates for viewers leaving in the first two seconds.
- **Length is a range, not a number.** 30-45 seconds. Shorts under 15 seconds lost reach because
  they cannot clear the watch-time bar even at full retention, and a rushed explanation reads
  worse than a slightly longer one. The model picks a length to suit the topic and `film-brief`
  clamps it into range.
- **The last beat is the most surprising true thing**, placed so the viewer leaves with it. Sends
  (sharing by DM) is one of the three signals Instagram's head has named publicly, and it is
  weighted most for viewers who do not follow you.
- **The title is the hook**, a question or contradiction rather than a description.
- **Three to five specific hashtags, never generic ones.** Instagram caps tags at five, ignores
  the rest, and a wall of generic tags (fyp, viral, explore) reads as spam. Hashtags do not
  expand reach at all; they only tell the platform what the film is about.

Two things deliberately not done. Trending audio cannot be attached through the publishing API,
which accepts a video file only, so a Reel's music must be inside the mp4; chasing it would mean
posting by hand. And the tag spam above is counterproductive, not merely useless.

### Instagram

Off until `film.platforms` includes `"instagram"`. Two repository secrets:
`INSTAGRAM_ACCESS_TOKEN` and `INSTAGRAM_USER_ID`, both from the Meta app's
**API setup with Unified login** configuration. Use a **system-user token**: it never
expires, so unlike a long-lived user token there is no refresh to build and nothing that
quietly stops working after sixty days. Grant the configuration `instagram_basic` and
`instagram_content_publish` only.

Meta does not accept an upload. It fetches the file from a URL that must be reachable from
the public internet when the call is made, so `film-post` puts the mp4 on a GitHub release,
posts, and deletes the release in a `finally` block whether or not the post worked. That
works because this repository is public; on a private one, release assets are not public
either and this would need S3 or R2 instead.

Publishing is three calls: create a container, poll `status_code` until `FINISHED`, then
`media_publish`. Publishing before processing finishes fails, which is what the poll is for.

Each platform is attempted on its own and the result is written to `films/pending.json`
after every one, so a platform that fails never costs you the ones that worked: the record
is saved as `partly posted`, `pending.json` stays, and re-running `film-post` skips what
already succeeded rather than posting it twice.

Licence: films you make with the library are yours, commercial use included. Third-party material
inside them, such as sample-library music, keeps its own terms, so `film-post` copies any
`CREDITS` file the library writes to `films/<id>-CREDITS.txt`.

Fragile bit: the skill is written for a person who answers one round of questions. The generated
brief tells it to ask nothing and assume defaults. If a run stalls or produces no mp4, read
`out/film_prompt.txt` in the run's artifact first.

## Not yet verified
Uploading has only been tested against fake replies. Caption word timing is estimated from
word length.

Font: Anton (SIL Open Font License, assets/OFL.txt). Voices: Kokoro (check its licence terms).
