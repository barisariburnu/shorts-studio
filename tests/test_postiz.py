"""Loopback contract tests for Postiz. No credentials or external services required."""
import json
import tempfile
import threading
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from engine.postiz import Postiz, PostizError, Rejected


WHEN = datetime.fromisoformat("2030-07-01T05:45:00-04:00")
STAMP = "2030-07-01T09:45:00.000Z"
TITLE = "A prayer for a new day"
MEDIA = {"id": "vid1", "path": "/uploads/video.mp4"}
CHANNEL = {"id": "yt1", "identifier": "youtube", "name": "Morning", "disabled": False}
PAGE = {"id": "fb1", "identifier": "facebook", "name": "Morning", "disabled": False}
POST = {"id": "p1", "publishDate": STAMP, "integration": {"id": "yt1"},
        "settings": {"title": TITLE}, "state": "QUEUE"}


class Handler(BaseHTTPRequestHandler):
    """Capture requests on loopback and replay a response per route."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.server.requests.append((self.command, self.path, self.headers, body))
        route = urlsplit(self.path).path.removeprefix("/api/public/v1")
        code, payload = self.server.routes.get((self.command, route), (404, {}))
        self.send_response(code)
        if code == 307:
            self.send_header("Location", "/api/public/v1/elsewhere")
        self.end_headers()
        self.wfile.write(payload if isinstance(payload, bytes) else json.dumps(payload).encode())

    do_POST = do_GET


class TestPostiz(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, args=(0.05,), daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.server.requests = []
        self.server.routes = {
            ("GET", "/integrations"): (200, [CHANNEL]),
            ("POST", "/upload"): (201, dict(MEDIA, status="ready")),
            ("POST", "/posts"): (200, [{"postId": "p1", "integration": "yt1"}]),
            ("GET", "/posts"): (200, {"posts": [POST]}),
        }
        self.url = f"http://127.0.0.1:{self.server.server_port}/api/public/v1/"
        self.client = Postiz(self.url, "sample-key")

    def schedule(self, **kwargs):
        return self.client.schedule("yt1", MEDIA, TITLE, "One sentence.", WHEN, **kwargs)

    def test_upload_and_create(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local-name.mp4"
            data = bytes(range(256)) * 4200
            path.write_bytes(data)
            self.assertEqual(self.client.upload(path), MEDIA)
        method, path, headers, raw = self.server.requests[0]
        self.assertEqual((method, path), ("POST", "/api/public/v1/upload"))
        self.assertEqual(int(headers["Content-Length"]), len(raw))
        self.assertEqual(headers["Authorization"], "sample-key")
        self.assertIn(b'name="file"; filename="short.mp4"', raw)
        self.assertIn(b"Content-Type: video/mp4\r\n\r\n" + data, raw)
        self.assertTrue(raw.endswith(b"--" + headers.get_boundary().encode() + b"--\r\n"))
        self.assertEqual(self.schedule(visibility="unlisted", made_with_ai=True), "p1")
        _, path, headers, raw = self.server.requests[-1]
        self.assertEqual(path, "/api/public/v1/posts")
        self.assertEqual(headers["Authorization"], "sample-key")
        payload = json.loads(raw)
        self.assertEqual((payload["type"], payload["date"]), ("schedule", STAMP))
        post, = payload["posts"]
        self.assertEqual(post["integration"], {"id": "yt1"})
        self.assertEqual(post["value"], [{"content": "One sentence.", "image": [MEDIA]}])
        self.assertEqual(post["settings"], {"__type": "youtube", "title": TITLE,
                         "type": "unlisted", "tags": [], "selfDeclaredMadeForKids": "no",
                         "made_with_ai": True})
        self.assertEqual(self.client.get("p1")["state"], "QUEUE")

    def test_unambiguous_youtube_id_required(self):
        self.assertEqual(self.client.require_youtube("yt1")["provider"], "youtube")
        for channels in [[], [dict(CHANNEL, id="yt2")], [dict(CHANNEL, disabled=True)],
                         [dict(CHANNEL, refreshNeeded=True)], [dict(CHANNEL, identifier="x")],
                         [CHANNEL, CHANNEL]]:
            self.server.routes["GET", "/integrations"] = (200, channels)
            with self.assertRaises(Rejected):
                self.schedule()
        self.assertTrue(all(r[0] == "GET" for r in self.server.requests))

    def test_facebook_page_video_reuses_the_upload_and_has_separate_receipt(self):
        self.server.routes["GET", "/integrations"] = (200, [CHANNEL, PAGE])
        self.assertEqual(self.client.require_facebook("fb1")["provider"], "facebook")
        self.assertEqual(self.schedule(), "p1")
        self.server.routes["POST", "/posts"] = (201, [{"postId": "p2", "integration": "fb1"}])
        self.assertEqual(self.client.schedule_facebook("fb1", MEDIA, TITLE, "Morning.", WHEN), "p2")
        posted = [json.loads(req[3]) for req in self.server.requests if req[0] == "POST"]
        self.assertEqual(len(posted), 2)
        target, = posted[-1]["posts"]
        self.assertEqual(posted[-1]["date"], STAMP)
        self.assertEqual(target["integration"], {"id": "fb1"})
        self.assertEqual(target["settings"], {"__type": "facebook", "post_type": "post",
                                              "title": TITLE, "made_with_ai": True})
        self.assertEqual(target["value"], [{"content": TITLE + "\n\nMorning.", "image": [MEDIA]}])
        self.assertEqual(target["value"][0]["image"], posted[0]["posts"][0]["value"][0]["image"])

    def test_no_facebook_submission_to_other_types_or_inactive_pages(self):
        for item in [CHANNEL, dict(PAGE, disabled=True), dict(PAGE, refreshNeeded=True),
                     dict(PAGE, identifier="facebook-group"), dict(PAGE, identifier="instagram")]:
            self.server.routes["GET", "/integrations"] = (200, [item])
            with self.assertRaises(Rejected):
                self.client.schedule_facebook(item["id"], MEDIA, TITLE, "Caption", WHEN)
        self.assertTrue(all(req[0] == "GET" for req in self.server.requests))

    def test_no_facebook_video_post_for_bad_media_or_title(self):
        for src in ["/uploads/test.jpg", "/uploads/test.mp4.png", "http://localhost/video.mp4",
                    "https://127.0.0.1/video.mp4", "https://postiz.internal/file.mp4",
                    "https://10.0.0.2/file.mp4", "https://u:p@cdn.example.org/clip.mp4"]:
            with self.assertRaises(Rejected):
                self.client.schedule_facebook("fb1", dict(MEDIA, path=src), TITLE, "Caption", WHEN)
        with self.assertRaises(Rejected):
            self.client.schedule_facebook("fb1", MEDIA, "split\nheader", "Caption", WHEN)
        self.assertEqual(self.server.requests, [])

    def test_facebook_recovery_by_exact_caption_first_line_when_title_missing(self):
        post = dict(POST, integration={"id": "fb1", "identifier": "facebook"},
                    settings={}, content=TITLE + "\n\nMorning", state="PUBLISHED",
                    releaseURL="https://www.facebook.com/reel/151515")
        self.server.routes["GET", "/posts"] = (200, {"posts": [
            post, dict(post, id="p2", content=TITLE + " extra"),
            dict(post, id="p3", content="Different\n" + TITLE),
            dict(post, id="p4", content=TITLE, settings={"title": "Different"}),
            dict(post, id="p5", integration={"id":"yt1","identifier":"youtube"}),
            dict(post, id="p6", publishDate="2030-07-01T09:49:00Z"),
        ]})
        self.assertEqual([x["id"] for x in self.client.find("fb1", WHEN, TITLE)], ["p1"])
        self.assertEqual(self.client.find("yt1", WHEN, TITLE), [])
        self.assertEqual(self.client.get("p1")["releaseURL"], post["releaseURL"])

    def test_facebook_ambiguous_submission_never_auto_repeats(self):
        self.server.routes["GET", "/integrations"] = (200, [PAGE])
        self.server.routes["POST", "/posts"] = (503, {})
        signed = dict(MEDIA, path="https://cdn.example.org/short.mp4?token=secret-parameter")
        with self.assertRaises(PostizError) as error:
            self.client.schedule_facebook("fb1", signed, TITLE, "Morning.", WHEN)
        self.assertTrue(type(error.exception) is PostizError)
        self.assertNotIn("secret-parameter", str(error.exception))
        self.assertEqual([req[0] for req in self.server.requests], ["GET", "POST"])

    def test_invalid_input_never_reaches_server(self):
        for url in ["http://other.example/public/v1", "https://key@site.example/public/v1",
                    self.url + "?key=abc", "http://localhost:4007"]:
            with self.assertRaises(PostizError):
                Postiz(url, "sample-key")
        with self.assertRaises(Rejected):
            self.schedule(visibility="typo")
        with self.assertRaises(Rejected):
            self.client.schedule("yt1", MEDIA, TITLE, "Body", WHEN.replace(tzinfo=None))
        with self.assertRaises(Rejected):
            self.client.analytics("../accounts")
        self.assertEqual(self.server.requests, [])

    def test_single_attempt_and_no_secret_in_errors(self):
        for code, body, error in [(403, {"error": "sample-key"}, Rejected), (429, {}, Rejected),
                                  (307, {}, PostizError), (503, {}, PostizError),
                                  (200, b"sample-key", PostizError), (201, [], PostizError),
                                  (200, [{"postId": "p1", "integration": "yt2"}], PostizError)]:
            self.server.requests.clear()
            self.server.routes["POST", "/posts"] = (code, body)
            with self.assertRaises(PostizError) as caught:
                self.schedule()
            self.assertIs(type(caught.exception), error)
            self.assertNotIn("sample-key", str(caught.exception))
            self.assertEqual([r[0] for r in self.server.requests], ["GET", "POST"])

    def test_exact_match_and_duplicate_detection(self):
        self.server.routes["GET", "/posts"] = (200, {"posts": [
            POST, dict(POST, id="p2", publishDate="2030-07-01T05:42:00-04:00",
                       settings=json.dumps(POST["settings"])),
            dict(POST, id="p3", publishDate="2030-07-01T09:48:01Z"),
            dict(POST, id="p4", integration={"id": "yt2"}),
            dict(POST, id="p5", settings={"title": TITLE.lower()}),
        ]})
        self.assertEqual([x["id"] for x in self.client.find("yt1", WHEN, TITLE)], ["p1", "p2"])
        query = parse_qs(urlsplit(self.server.requests[-1][1]).query)
        self.assertEqual(query["startDate"], ["2030-07-01T09:41:00.000Z"])
        self.assertEqual(query["endDate"], ["2030-07-01T09:49:00.000Z"])
        with self.assertRaises(PostizError):
            self.client.get("missing", WHEN)

    def test_release_and_metrics(self):
        post = dict(POST, state="PUBLISHED", releaseURL="https://youtube.com/shorts/Abcde_9-123")
        self.server.routes["GET", "/posts"] = (200, {"posts": [post]})
        self.assertEqual(self.client.get("p1", WHEN)["releaseId"], "Abcde_9-123")
        metrics = [{"label": "Likes", "data": [{"total": "7", "date": "2030-07-01"}]}]
        self.server.routes["GET", "/analytics/post/p1"] = (200, metrics)
        self.assertEqual(self.client.analytics("p1"), metrics)
        self.assertEqual(self.server.requests[-1][1], "/api/public/v1/analytics/post/p1?date=7")
