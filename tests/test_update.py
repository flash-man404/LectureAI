"""1.1 • local model selection, connectivity safeguards and read-only viewer."""

import asyncio
import json
import unittest
from unittest.mock import patch, AsyncMock

import httpx
from fastapi.testclient import TestClient
from app import room
from app.main import app, ORIGIN
from app.notes import CLOUD, MODELS, ONLINE_URL, generate
from tests.test_core import batch, CONTROL


class NotesUpdate(unittest.TestCase):
    def setUp(self):
        self.api = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
        self.payload = batch(CONTROL).model_dump()

    def test_long_and_short(self):
        text = ["Начало лекции."] + [f"Условие {i} имеет значение." for i in range(10)]
        b = batch(text)
        b.model = "extract"
        for detail, limit in [(True, 7), (False, 3)]:
            b.detail = detail
            with patch(
                "app.notes.httpx.AsyncClient", side_effect=AssertionError("no net")
            ):
                v = asyncio.run(generate(b))
            self.assertEqual(len(v.past), limit)
            for item in v.past:
                self.assertEqual(text[item.ids[0] - 1], item.text)

    def test_model_receives_detailed_contract(self):
        b = batch([f"Факт {i}." for i in range(9)])
        b.detail = True

        async def handler(req):
            obj = json.loads(req.content)
            self.assertEqual(obj["format"]["properties"]["past"]["maxItems"], 7)
            self.assertIn("семи", obj["messages"][0]["content"])
            return httpx.Response(
                200,
                json={
                    "done_reason": "stop",
                    "message": {
                        "content": json.dumps(
                            {"topic": 1, "now": 9, "past": list(range(2, 9))}
                        )
                    },
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch("app.notes.httpx.AsyncClient", return_value=client):
            result = asyncio.run(generate(b))
        self.assertEqual([x.ids[0] for x in result.past], list(range(2, 9)))

    def test_extract_needs_no_model(self):
        r = self.api.post(
            "/api/notes", json={**self.payload, "model": "extract", "detail": True}
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("56", r.text)
        self.assertNotIn("52", r.text)
        self.assertIn("не меняем", r.text)

    def test_catalog_allowlist(self):
        for model in ["cloud", "qwen2.5:latest", "https://example.test", "abc"]:
            self.assertEqual(
                self.api.post(
                    "/api/notes", json={**self.payload, "model": model}
                ).status_code,
                400,
            )
            self.assertEqual(
                self.api.post("/api/warm", params={"model": model}).status_code, 400
            )
            self.assertEqual(
                self.api.post("/api/release", params={"model": model}).status_code, 400
            )
        self.assertEqual(
            self.api.post("/api/install", params={"model": MODELS[0]}).status_code, 403
        )
        self.assertEqual(
            self.api.post(
                "/api/install",
                params={"model": CLOUD},
                headers={"x-download": "confirm"},
            ).status_code,
            403,
        )

    def test_network_off_without_consent(self):
        with patch(
            "app.main.generate", AsyncMock(side_effect=AssertionError("no net"))
        ):
            for headers in [
                {},
                {"x-online-consent": "text-only"},
                {"x-lecture-key": "test-token-for-simulation"},
            ]:
                r = self.api.post(
                    "/api/notes", headers=headers, json={**self.payload, "model": CLOUD}
                )
                self.assertEqual(r.status_code, 403)

    def test_cloud_contract(self):
        # No external request. The mock sees only text and a synthetic key.
        key = "example-secret-for-simulation"

        async def handler(req):
            self.assertEqual(str(req.url), ONLINE_URL)
            self.assertEqual(req.headers["Authorization"], "Bearer " + key)
            self.assertNotIn(key, req.content.decode())
            self.assertNotIn("audio", req.content.decode())
            obj = json.loads(req.content)
            self.assertFalse(obj["store"])
            self.assertEqual(obj["model"], CLOUD)
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "content": json.dumps(
                                    {"topic": 1, "now": 3, "past": [2]}
                                )
                            },
                        }
                    ]
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch("app.notes.httpx.AsyncClient", return_value=client):
            r = self.api.post(
                "/api/notes",
                headers={"x-online-consent": "text-only", "x-lecture-key": key},
                json={**self.payload, "model": CLOUD},
            )
        self.assertEqual(r.status_code, 200)
        self.assertIn("56", r.text)
        self.assertNotIn(key, r.text)

    def test_ollama_user_choice(self):
        b = batch(CONTROL)
        b.model = MODELS[0]

        async def handler(req):
            self.assertEqual(req.url.host, "127.0.0.1")
            self.assertEqual(json.loads(req.content)["model"], MODELS[0])
            return httpx.Response(
                200,
                json={
                    "done_reason": "stop",
                    "message": {
                        "content": json.dumps({"topic": 1, "now": 3, "past": [2]})
                    },
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch("app.notes.httpx.AsyncClient", return_value=client):
            self.assertIn("56", str(asyncio.run(generate(b))))


class ReaderTests(unittest.TestCase):
    def test_bound_host(self):
        with patch("app.room.addresses", return_value=["192.168.10.2"]):
            control = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
            for ip in ["0.0.0.0", "127.0.0.1", "192.168.2.3"]:
                self.assertEqual(
                    control.post("/api/room/open", params={"address": ip}).status_code,
                    400,
                )

    def test_reader_permissions(self):
        r = room.Room("192.168.10.2")
        api = TestClient(r.viewer, base_url="http://" + r.host)
        for url in [
            "/api/status",
            "/api/notes",
            "/main.js",
            "/pcm.js",
            "/audio",
            "/api/room/open",
        ]:
            self.assertEqual(api.get(url).status_code, 404)
        self.assertEqual(api.post("/frame").status_code, 403)
        self.assertEqual(api.get("/", headers={"host": "untrusted"}).status_code, 403)
        self.assertEqual(api.get("/frame").status_code, 204)
        r.publish(b"x" * 50)
        self.assertEqual(api.get("/frame").content, b"x" * 50)
        self.assertEqual(api.get("/frame").headers["cache-control"], "no-store")
        self.assertIn("microphone=()", api.get("/").headers["permissions-policy"])

    def test_owner(self):
        c = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
        r = room.Room("192.168.10.2")
        with patch.object(room, "active", r):
            for url in ["/api/room/close", "/api/room/send"]:
                self.assertEqual(
                    c.post(url, headers={"x-owner": "invalid"}).status_code, 403
                )
            self.assertEqual(
                c.post(
                    "/api/room/send", headers={"x-owner": r.owner}, content=bytes(32769)
                ).status_code,
                413,
            )
            self.assertEqual(
                c.post(
                    "/api/room/send", headers={"x-owner": r.owner}, content=b"x" * 50
                ).status_code,
                204,
            )
            self.assertEqual(
                c.post("/api/room/close", headers={"x-owner": r.owner}).status_code, 204
            )
            self.assertEqual(r.chunk, b"")


class SpeechUpgrade(unittest.TestCase):
    def test_confidence_follows_the_original_token(self):
        from app.speech import uncertain_words

        words = [dict(word="слово", conf=0.85), dict(word="пример", conf=0.35)]
        self.assertEqual(uncertain_words("слово пример", words), [1])
        self.assertEqual(uncertain_words("пример", words), [0])
        self.assertEqual(uncertain_words("МГТУ", words), [])

    def test_download_gate(self):
        api = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
        self.assertEqual(api.post("/api/install-speech").status_code, 403)
        with patch("app.install_speech.shutil.disk_usage") as disk:
            disk.return_value.free = 0
            self.assertEqual(
                api.post("/api/install-speech", headers={"x-download": "confirm"}).text,
                "space\n",
            )

    def test_zip_fixture(self):
        import io
        import hashlib
        import tempfile
        import zipfile
        from pathlib import Path
        from app import install_speech as install

        async def sample():
            return [row async for row in install.download()]

        for safe in [True, False]:
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w") as z:
                for file in ("am/final.mdl", "conf/model.conf", "conf/mfcc.conf"):
                    z.writestr("vosk-model-ru-0.42/" + file, b"example")
                if not safe:
                    z.writestr("vosk-model-ru-0.42/../../escaped", "blocked")
            payload = out.getvalue()
            fake = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, content=payload)
                )
            )
            with tempfile.TemporaryDirectory() as work:
                dest = Path(work) / "vosk-model-ru-0.42"
                with (
                    patch.multiple(
                        install,
                        LARGE_MODEL=dest,
                        SIZE=len(payload),
                        CHECKSUM=hashlib.md5(
                            payload, usedforsecurity=False
                        ).hexdigest(),
                    ),
                    patch("app.install_speech.shutil.disk_usage") as disk,
                    patch("app.install_speech.httpx.AsyncClient", return_value=fake),
                ):
                    disk.return_value.free = 10**10
                    result = asyncio.run(sample())
                    self.assertEqual(result[-1], b"done\n" if safe else b"error\n")
                    self.assertEqual(dest.exists(), safe)
                    self.assertFalse((Path(work) / "escaped").exists())
