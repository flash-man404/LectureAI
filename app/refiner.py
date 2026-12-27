"""One optional, low-priority Qwen pass. No backlog and no edits to committed lines."""

import asyncio
import contextlib
import json
import re
import subprocess
import sys
import time
from collections import deque
from difflib import SequenceMatcher
from pathlib import Path

from .speech import Glossary

# Take punctuation/case and small, acoustically plausible corrections only.
# Keep numbers, polarities, units, and unfamiliar technical spellings conservative.
PROTECTED = re.compile(
    r"^(?:не|нет|ни|без|нельзя|да|плюс|минус|нол|нул|один|одн|перв|два|две|дву|втор|три|тр[её]|чет|пят|шест|сем|вос|дев|деся|сто|сот|тысяч|милли|процент|градус|метр|вольт|ватт|ампер|герц|кило|грамм|секунд|минут|боль|мень|равн)"
)
WORD = re.compile(r"[а-яё]+", re.I)


def safe_revision(original, other):
    if not isinstance(other, str) or not 1 <= len(other) <= 480:
        return None
    other = " ".join(other.split())
    if not all(re.fullmatch(r"[а-яё ,.!?…—-]+", v, re.I) for v in (original, other)):
        return None
    a, b = [WORD.findall(v.lower().replace("ё", "е")) for v in (original, other)]
    if not a or len(a) != len(b):
        return None
    changes = [(x, y) for x, y in zip(a, b) if x != y]
    if len(changes) > 1:
        return None
    for x, y in changes:
        if (
            len(a) < 3
            or min(len(x), len(y)) < 5
            or PROTECTED.match(x)
            or PROTECTED.match(y)
            or x[:2] != y[:2]
            or SequenceMatcher(None, x, y).ratio() < 0.8
        ):
            return None
    # Retain the original ё spelling even if the second pass omits dots.
    words = iter(WORD.findall(original))

    def spelling(m):
        old = next(words)
        new = m[0]
        if "ё" in old.lower() and old.lower().replace("ё", "е") == new.lower():
            return old.capitalize() if new[0].isupper() else old
        return new

    return WORD.sub(spelling, other)


class Refiner:
    def __init__(self, terms):
        self.glossary = Glossary(terms)
        self.frames = deque(maxlen=120)
        self.process = self.task = self.pending = None
        self.ready = False
        self.cooldown = 0

    async def start(self, env):
        try:
            self.process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "app.worker",
                "--review",
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
            )
            self.task = asyncio.create_task(self.exchange(None))
        except OSError:
            self.ready = False

    async def exchange(self, clip):
        try:
            async with asyncio.timeout(60 if clip is None else 9):
                if clip is not None:
                    self.process.stdin.write(len(clip).to_bytes(4, "big") + clip)
                    await self.process.stdin.drain()
                line = await self.process.stdout.readline()
                if clip is None:
                    if line.strip() != b"ready":
                        raise ValueError("startup")
                    self.ready = True
                    return
                return json.loads(line)
        except (ValueError, OSError, TimeoutError, RuntimeError):
            self.ready = False
            self.kill()
            return None

    def state(self):
        if self.process and self.process.returncode is not None:
            return "off"
        if not self.ready:
            return "loading" if self.task and not self.task.done() else "off"
        if time.monotonic() < self.cooldown:
            return "slow"
        return "checking" if self.pending else "ready"

    def submit(self, fragment, count):
        if (
            self.state() != "ready"
            or not fragment["text"]
            or not 5 <= count <= len(self.frames)
            or (self.task and not self.task.done())
        ):
            return fragment
        clip = b"".join(list(self.frames)[-count:])
        self.task = asyncio.create_task(self.exchange(clip))
        self.pending = fragment
        self.deadline = time.monotonic() + 4.0
        return dict(fragment, final=False, review=True)

    def poll(self, force=False):
        if self.task and self.task.done():
            value = self.task.result()
            self.task = None
        else:
            value = None
        if not self.pending:
            return []
        now = time.monotonic()
        if self.task and not force and now < self.deadline:
            return []
        fragment, self.pending = self.pending, None
        if now >= self.deadline:
            self.cooldown = now + 15
        elif value:
            new = safe_revision(fragment["text"], value)
            if new:
                fragment = dict(fragment, text=self.glossary.apply(new), source="qwen")
        return [fragment]

    def kill(self):
        if self.process and self.process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                self.process.kill()

    async def close(self):
        self.kill()
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        if self.process:
            await self.process.wait()
        self.pending = None
        self.frames.clear()
