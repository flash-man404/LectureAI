"""Model downloads and review protocol, without any model or network dependency."""

import asyncio
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

import httpx
from fastapi.testclient import TestClient

from app import asr_models as packs
from app.main import app, ORIGIN
from app.refiner import Refiner, safe_revision
from app.speech import FRAME
from app.streaming import audible, ZipformerStream


class SpeechFiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(packs, "ROOT", self.root))
        digest = hashlib.sha256(b"model").hexdigest()
        self.enterContext(
            patch.object(
                packs,
                "PACKS",
                {
                    key: (f"demo/{key}", "revision", {"dir/weights": (5, digest)})
                    for key in ["qwen", "stream"]
                },
            )
        )
        self.client = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
        self.url = "/api/install-speech?model="
        self.confirm = {"x-download": "confirm"}

    def fetch(self, model, result=b"model"):
        calls = []

        def body(req):
            calls.append(str(req.url))
            return httpx.Response(200, content=result)

        fake = httpx.AsyncClient(transport=httpx.MockTransport(body))
        with patch.object(packs.httpx, "AsyncClient", return_value=fake):
            r = self.client.post(self.url + model, headers=self.confirm)
        return calls, r.text.splitlines()[-1]

    def test_explicit_download_only(self):
        self.assertEqual(self.client.post(self.url + "qwen").status_code, 403)
        self.assertEqual(
            self.client.post(self.url + "untrusted", headers=self.confirm).status_code,
            400,
        )
        self.assertFalse(self.client.get("/api/status").json()["qwen"])

    def test_install_pair_once(self):
        urls, status = self.fetch("qwen")
        self.assertEqual(status, "done")
        self.assertEqual(
            urls,
            [
                f"https://huggingface.co/demo/{key}/resolve/revision/dir/weights"
                for key in ["stream", "qwen"]
            ],
        )
        self.assertTrue(packs.installed("qwen") and packs.installed("stream"))
        self.assertEqual(self.fetch("qwen"), ([], "done"))

    def test_bad_digest_preserves_stream(self):
        self.assertEqual(self.fetch("stream")[1], "done")
        self.assertEqual(self.fetch("qwen", b"WRONG")[1], "invalid")
        self.assertFalse(packs.installed("qwen"))
        self.assertEqual(list(self.root.iterdir()), [packs.folder("stream")])

    def test_incomplete_files_not_replaced(self):
        packs.folder("stream").mkdir()
        self.assertEqual(self.fetch("stream"), ([], "exists"))
        with self.client.websocket_connect(
            "ws://127.0.0.1:8765/audio", headers={"origin": ORIGIN}
        ) as socket:
            socket.send_json({"speech": "qwen", "sid": "test"})
            self.assertEqual(socket.receive_json()["reason"], "stream_model")


class Accuracy(unittest.TestCase):
    def test_silence_stays_empty(self):
        speech = ZipformerStream.__new__(ZipformerStream)
        speech.count = 0
        self.assertFalse(audible(bytes(FRAME)))
        self.assertTrue(audible(b"\x00\x01" * (FRAME // 2)))
        for _ in range(120):
            self.assertEqual(speech.feed(bytes(FRAME)), [])
        self.assertEqual(len(speech.previous), FRAME)

    def test_reject_unsafe_edits(self):
        for before, after in [
            ("не меняем сигнал", "Меняем сигнал."),
            ("всего пятьдесят метров", "Всего пятьсот метров."),
            ("частота 50 герц", "Частота 60 герц."),
            ("измерим длину пружины", "И измерим гнену пружины."),
            ("на тело действует сила", "Натела действует сила."),
            ("продолжим", "Привет мир"),
            ("мощность пока не меняем", "Мощность пока не меняем <|end|>"),
            ("три", None),
        ]:
            self.assertIsNone(safe_revision(before, after))

    def test_review(self):
        self.assertEqual(
            safe_revision(
                "ошибка равна четырём градусам", "Ошибка равна четырем градусам."
            ),
            "Ошибка равна четырём градусам.",
        )
        self.assertEqual(
            safe_revision("поправправка пятьдесят шесть", "Поправка пятьдесят шесть."),
            "Поправка пятьдесят шесть.",
        )


class Reviews(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.r = Refiner("сила тока = I")
        self.r.ready = True
        self.r.frames.extend([bytes(FRAME)] * 10)
        self.item = {"id": 1, "final": True, "text": "измеряется сила тока", "ms": 2400}
        self.addAsyncCleanup(self.r.close)

    async def test_result_uses_original_id_and_terms(self):
        self.r.exchange = AsyncMock(return_value="Измеряется сила тока.")
        provisional = self.r.submit(self.item, 10)
        self.assertFalse(provisional["final"])
        self.assertTrue(provisional["review"])
        self.assertEqual(self.r.poll(), [])
        await self.r.task
        self.assertEqual(
            self.r.poll(), [{**self.item, "source": "qwen", "text": "Измеряется I."}]
        )
        self.assertEqual(self.r.poll(), [])

    async def test_no_late_correction_or_overtaking(self):
        self.r.exchange = AsyncMock(return_value="Измеряется сила тока.")
        self.r.submit(self.item, 10)
        self.assertEqual(self.r.poll(force=True), [self.item])
        self.assertIs(self.r.submit(self.item, 10), self.item)
        await self.r.task
        self.assertEqual(self.r.poll(), [])

    async def test_stalled_reviewer_is_skipped(self):
        self.r.exchange = lambda _: asyncio.sleep(1000)
        self.r.submit(self.item, 10)
        self.r.deadline = 0
        self.assertEqual(self.r.poll(), [self.item])
        self.assertEqual(self.r.state(), "slow")
        self.assertEqual(self.r.submit(self.item, 10), self.item)

    async def test_failed_or_unavailable_keeps_vosk(self):
        self.r.ready = False
        self.assertIs(self.r.submit(self.item, 10), self.item)
        self.r.ready = True
        self.assertIs(self.r.submit(self.item, 121), self.item)
        self.r.exchange = AsyncMock(return_value=None)
        self.r.submit(self.item, 10)
        await self.r.task
        self.assertEqual(self.r.poll(), [self.item])
