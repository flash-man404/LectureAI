"""Exercise the actual Python child process with Windows-style stdout on any OS."""
import asyncio
import struct
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import ORIGIN, app
from app.speech import FRAME, MODEL


class WorkerStartup(unittest.TestCase):
    def connect(self, program, expected):
        launch = asyncio.create_subprocess_exec

        async def run_child(exe, *args, **kwargs):
            return await launch(exe, "-c", program, **kwargs)

        client = TestClient(app, base_url=ORIGIN)
        headers = {"origin": ORIGIN, "host": "127.0.0.1:8765"}
        with patch("app.main.asyncio.create_subprocess_exec", side_effect=run_child):
            with client.websocket_connect("/audio", headers=headers) as ws:
                ws.send_json({"sid": "test"})
                message = ws.receive_json()
                if expected != "ready":
                    self.assertEqual(message, {"type": "fault", "reason": expected})
                    return
                self.assertEqual(message, {"type": "ready", "sid": "test"})
                ws.send_bytes(struct.pack(">II", 1, 100) + bytes(FRAME))
                response = ws.receive_json()
                self.assertEqual((response["type"], response["seq"]), ("ack", 1))
                # Wait until the ASGI app has reaped the worker before closing the test loop.
                ws.send_bytes(b"")
                self.assertEqual(ws.receive_json()["reason"], "protocol")

    @unittest.skipUnless((MODEL / "am/final.mdl").is_file(), "Vosk не установлен")
    def test_windows_newline(self):
        self.connect(
            r'import sys; sys.stdout.reconfigure(newline="\r\n"); from app.worker import main; main()',
            "ready",
        )

    def test_startup_faults(self):
        for status in ("library", "model_load", "unexpected"):
            with self.subTest(status=status), patch("app.main.MODEL") as path:
                (path / "am/final.mdl").is_file.return_value = True
                self.connect(
                    f"import sys; sys.stdin.buffer.readline(); print({status!r})",
                    status if status != "unexpected" else "startup",
                )
