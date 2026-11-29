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
        shutil.copy(rnd.ROOT / "config.json", self.root)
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

    def test_post_once_per_day(self):
        cli.main(["approve", "venus-birthday"])
        day = dt.date(2027, 1, 11)
        with mock.patch.object(cli, "render", return_value=Path("x.mp4")), \
             mock.patch.object(pub, "host_on_github", return_value="https://x/v.mp4"), \
             mock.patch.object(pub, "publish", return_value="123") as p:
            cli.post(today=day); cli.post(today=day)
        self.assertEqual(p.call_count, 1); self.assertEqual(self.status(), "posted")

    def test_failed_publish_blocks_a_repeat(self):
        cli.main(["approve", "venus-birthday"])
        with mock.patch.object(cli, "render", return_value=Path("x.mp4")), \
             mock.patch.object(pub, "host_on_github", return_value="u"), \
             mock.patch.object(pub, "publish", side_effect=RuntimeError("timeout")):
            with self.assertRaises(RuntimeError): cli.post(today=dt.date(2027, 1, 11))
            with self.assertRaises(SystemExit): cli.post(today=dt.date(2027, 1, 12))
        self.assertEqual(self.status(), "posting")

    def test_publish_calls(self):
        replies = [Fake({"id": "box"}), Fake({"status_code": "IN_PROGRESS"}),
                   Fake({"status_code": "FINISHED"}), Fake({"id": "media"})]
        env = {"IG_USER_ID": "42", "IG_ACCESS_TOKEN": "test"}
        with mock.patch.dict(os.environ, env), mock.patch.object(pub.requests, "request", side_effect=replies) as r:
            got = pub.publish("https://x/v.mp4", "hi", {"graph_api_version": "v25.0"}, sleep=lambda s: None)
        self.assertEqual(got, "media")
        first = r.call_args_list[0].kwargs["data"]
        self.assertEqual((first["media_type"], first["is_ai_generated"]), ("REELS", "true"))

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


if __name__ == "__main__":
    unittest.main()
