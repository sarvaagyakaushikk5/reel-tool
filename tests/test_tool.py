import datetime as dt, json, os, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import importlib.util
from reel import publish as pub, render as rnd, write as wr

spec = importlib.util.spec_from_file_location("cli", Path(__file__).resolve().parent.parent / "reel.py")
cli = importlib.util.module_from_spec(spec); spec.loader.exec_module(cli)
SAMPLE = {**json.loads((rnd.ROOT / "scripts/venus-birthday.json").read_text()), "status": "draft"}


class Fake:
    def __init__(self, data, ok=True): self.data, self.ok, self.status_code, self.text = data, ok, 200, str(data)
    def json(self): return self.data
    def raise_for_status(self): pass


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "scripts").mkdir()
        config = json.loads((rnd.ROOT / "config.json").read_text())
        config.update(voice_engine="kokoro", start_date="2027-01-11")  # tests do not depend on local settings
        (self.root / "config.json").write_text(json.dumps(config))
        self.patch = mock.patch.object(cli, "ROOT", self.root); self.patch.start()
        self.path = self.root / "scripts/venus-birthday.json"
        cli.save(self.path, SAMPLE)

    def tearDown(self):
        self.patch.stop(); shutil.rmtree(self.root)

    def status(self): return json.loads(self.path.read_text())["status"]

    def test_validation(self):
        rnd.validate(SAMPLE)
        for bad in ({**SAMPLE, "sources": []}, {**SAMPLE, "guest": {"color": '"><x'}},
                    {**SAMPLE, "lines": SAMPLE["lines"][:2]}):
            with self.assertRaises(ValueError): rnd.validate(bad)

    def test_word_times_cover_the_line(self):
        words = rnd.word_times("Why so different?", 1.0, 2.0)
        self.assertEqual(words[0][0], 1.0); self.assertAlmostEqual(words[-1][1], 3.0)

    def test_parse_model_reply(self):
        self.assertEqual(wr.parse('```json\n{"a":1}\n```'), {"a": 1})

    def test_drafts_are_never_posted(self):
        with self.assertRaises(SystemExit): cli.post(today=dt.date(2027, 2, 1))

    def test_nothing_before_start_date(self):
        cli.main(["approve", "venus-birthday"])
        with mock.patch.object(cli, "render") as r:
            cli.post(today=dt.date(2026, 12, 1)); r.assert_not_called()

    def post_mocks(self, **up):
        return (mock.patch.object(cli, "render", return_value=Path("x.mp4")),
                mock.patch.object(pub, "access_token", return_value="t"),
                mock.patch.object(pub, "upload", **up))

    def test_post_once_per_day(self):
        cli.main(["approve", "venus-birthday"])
        day = dt.date(2027, 1, 11)
        r, t, u = self.post_mocks(return_value=("vid", "public"))
        with r, t, u as up:
            cli.post(today=day); cli.post(today=day)
        self.assertEqual(up.call_count, 1); self.assertEqual(self.status(), "posted")

    def test_failed_upload_blocks_a_repeat(self):
        cli.main(["approve", "venus-birthday"])
        r, t, u = self.post_mocks(side_effect=RuntimeError("timeout"))
        with r, t, u:
            with self.assertRaises(RuntimeError): cli.post(today=dt.date(2027, 1, 11))
            with self.assertRaises(SystemExit): cli.post(today=dt.date(2027, 1, 12))
        self.assertEqual(self.status(), "posting")

    def test_upload_calls(self):
        video = self.root / "v.mp4"; video.write_bytes(b"1234")
        config = json.loads((self.root / "config.json").read_text())
        body = pub.metadata(SAMPLE, config)
        self.assertEqual(body["status"]["privacyStatus"], "public")
        start = Fake({}); start.headers = {"Location": "https://upload.example/session"}
        done = Fake({"id": "vid", "status": {"privacyStatus": "public"}})
        with mock.patch.object(pub.requests, "post", return_value=start) as p, \
             mock.patch.object(pub.requests, "put", return_value=done) as put:
            self.assertEqual(pub.upload(video, body, "t"), ("vid", "public"))
        self.assertEqual(p.call_args.kwargs["params"]["uploadType"], "resumable")
        self.assertEqual(put.call_args.args[0], "https://upload.example/session")

    def test_save_env_replaces_only_its_line(self):
        env = self.root / ".env"; env.write_text("A=1\nYOUTUBE_REFRESH_TOKEN=old\n")
        pub.save_env("YOUTUBE_REFRESH_TOKEN", "new", env)
        self.assertEqual(env.read_text(), "A=1\nYOUTUBE_REFRESH_TOKEN=new\n")

    def test_illustrated_validation(self):
        art = json.loads((rnd.ROOT / "scripts/stomach-self.json").read_text())
        rnd.validate(art)
        bad = json.loads(json.dumps(art))
        bad["art"]["images"]["../x"] = {"type": "prop", "prompt": "p"}
        with self.assertRaises(ValueError): rnd.validate(bad)

    def test_art_calls_and_skips_existing(self):
        from reel import art as artmod
        import base64, io
        from PIL import Image
        buf = io.BytesIO(); Image.new("RGBA", (64, 64), (200, 80, 80, 255)).save(buf, "PNG")
        reply = Fake({"data": [{"b64_json": base64.b64encode(buf.getvalue()).decode()}]})
        sample = rnd.ROOT / "scripts/stomach-self.json"
        with mock.patch.object(artmod, "folder", return_value=self.root / "art"), \
             mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test"}), \
             mock.patch.object(artmod.requests, "post", return_value=reply) as post:
            artmod.make(sample); artmod.make(sample)
        self.assertEqual(post.call_count, 5)
        edits = [c for c in post.call_args_list if c.args[0].endswith("/edits")]
        self.assertEqual(len(edits), 1)

    def test_scene_pictures_and_faces(self):
        from reel import art as artmod
        import base64, io
        from PIL import Image
        sample = rnd.ROOT / "scripts/stomach-scene.json"
        script = json.loads(sample.read_text())
        rnd.validate(script)
        self.assertEqual(rnd.pictures_by_scene(script), {"inside": ["main", "main_shield"]})
        buf = io.BytesIO(); Image.new("RGBA", (1024, 1536), (200, 80, 80, 255)).save(buf, "PNG")
        drawn = Fake({"data": [{"b64_json": base64.b64encode(buf.getvalue()).decode()}]})
        spots = '{"wall":{"cx":300,"cy":700,"w":200},"acid":{"cx":720,"cy":800,"w":180}}'
        seen = Fake({"content": [{"type": "text", "text": spots}]})
        reply = lambda url, **kw: seen if "anthropic" in url else drawn
        out = self.root / "art"
        with mock.patch.object(artmod, "folder", return_value=out), \
             mock.patch.object(artmod, "load_faces", side_effect=lambda s: json.loads((out / "faces.json").read_text()) if (out / "faces.json").exists() else {}), \
             mock.patch.dict(os.environ, {"OPENAI_API_KEY": "t", "ANTHROPIC_API_KEY": "t"}), \
             mock.patch.object(artmod.requests, "post", side_effect=reply) as post:
            artmod.make(sample); artmod.make(sample)
        self.assertEqual(post.call_count, 5)  # 3 images + 2 face searches, nothing the second time
        faces = json.loads((out / "faces.json").read_text())
        self.assertAlmostEqual(faces["main"]["wall"]["x"], 300 / 1024, places=3)
        self.assertTrue((out / "check_main_shield.png").exists())

    def test_topic_finder(self):
        from reel import topics as tp
        (self.root / "topics.txt").write_text("# header\nWhy ice floats on water\n", encoding="utf-8")
        video = lambda i, views, length: {"id": i, "statistics": {"viewCount": str(views)},
            "snippet": {"title": f"Title {i}"}, "contentDetails": {"duration": length}}
        def fake_get(url, params, headers, timeout):
            self.assertNotIn("key", params)
            if url.endswith("/search"):
                return Fake({"items": [{"id": {"videoId": i}} for i in ("a", "b", "c")]})
            return Fake({"items": [video("a", 5_000_000, "PT45S"), video("b", 900, "PT30S"),
                                   video("c", 9_000_000, "PT3M40S")]})
        reply = json.dumps({"topics": [{"topic": "Why ice floats on water", "from": 1},
            {"topic": "Why cats purr when relaxed", "from": 1}, {"topic": "Out of range topic", "from": 7}]})
        with mock.patch.object(tp, "ROOT", self.root), mock.patch.object(tp, "load_env"), \
             mock.patch.object(tp.requests, "get", side_effect=fake_get), \
             mock.patch.object(tp, "ask", return_value=reply) as ask, \
             mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "k", "ANTHROPIC_API_KEY": "k"}):
            picked = tp.find(add=True)
        self.assertEqual([p["topic"] for p in picked], ["Why cats purr when relaxed"])
        self.assertIn("1. Title a", ask.call_args[0][0])
        self.assertNotIn("Title b", ask.call_args[0][0])  # too few views
        self.assertNotIn("Title c", ask.call_args[0][0])  # too long to be a Short
        self.assertEqual((self.root / "topics.txt").read_text().splitlines(),
                         ["# header", "Why cats purr when relaxed", "Why ice floats on water"])

    def test_gemini_voice_is_saved_and_reused(self):
        from reel import voice
        import base64, io
        import numpy as np
        import soundfile as sf
        buf = io.BytesIO(); sf.write(buf, np.full(2400, 0.2, dtype="float32"), 24000, format="WAV")
        reply = Fake({"steps": [{"type": "model_output", "content": [
            {"type": "audio", "data": base64.b64encode(buf.getvalue()).decode()}]}]})
        script, line = {"id": "x"}, {"who": "wall", "text": "Watch this.", "mood": "grumpy"}
        member, config = {"voice": "bm_george", "style": "gruff"}, {}
        with mock.patch.object(voice, "ROOT", self.root), mock.patch("reel.write.load_env"), \
             mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), \
             mock.patch.object(voice.requests, "post", return_value=reply) as post:
            voice.gemini_line(script, line, member, config)
            audio, rate = voice.gemini_line(script, line, member, config)
        self.assertEqual((post.call_count, rate), (1, 24000))
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["generation_config"]["speech_config"], [{"voice": "Algenib"}])
        self.assertIn("gruff; grumpy", sent["input"][0]["content"][0]["annotations"][0]["style"])
        with mock.patch.object(voice, "ROOT", self.root), mock.patch("reel.write.load_env"), \
             mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                voice.gemini_line(script, dict(line, delivery="calm"), member, config)

    def test_daily_voice_limit_skips_without_waiting(self):
        from reel import voice
        reply = mock.Mock(status_code=429, ok=False, text="limit: 10 requests per day on Free Tier")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), \
             mock.patch.object(voice.requests, "post", return_value=reply) as post, \
             mock.patch.object(voice.time, "sleep") as sleep:
            with self.assertRaises(ValueError):
                voice.request_speech("Hi.", "Puck", "calm", "m")
        self.assertEqual((post.call_count, sleep.call_count), (1, 0))

    def test_say_must_match_text(self):
        rnd.validate_acting({"lines": [{"text": "Nice try.", "say": "<chuckle> NICE try."}]})
        with self.assertRaises(ValueError):
            rnd.validate_acting({"lines": [{"text": "Nice try.", "say": "Bad try."}]})


if __name__ == "__main__":
    unittest.main()
