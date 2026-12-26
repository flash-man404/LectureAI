"""Small, local extractive summarizer. The model may only refer to supplied evidence."""

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

PROMPT = Path(__file__).with_name("prompt.txt").read_text(encoding="utf-8")
DETAILED_PROMPT = (
    Path(__file__).with_name("prompt_detailed.txt").read_text(encoding="utf-8")
)
MODEL = "qwen2.5:1.5b"
MODELS = ("qwen2.5:0.5b", MODEL, "qwen2.5:7b")
CLOUD = "gpt-4.1-mini"
ONLINE_URL = "https://api.openai.com/v1/chat/completions"
MODE = os.environ.get("LECTURE_OLLAMA", "external")
BASE = "http://127.0.0.1:" + ("11435" if MODE == "managed" else "11434")
ENDPOINT = BASE + "/api/chat"
TIMEOUT = 25
Positive = Annotated[int, Field(gt=0, le=2**31)]
Millis = Annotated[int, Field(ge=0, le=2**32 - 1)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Phrase(Strict):
    id: Positive
    ms: Millis
    text: str = Field(min_length=1, max_length=700)


class Claim(Strict):
    text: str = Field(min_length=1, max_length=145)
    ids: list[Positive] = Field(min_length=1, max_length=4)


class Summary(Strict):
    topic: Claim
    now: Claim
    past: list[Claim] = Field(max_length=7)
    ms: Millis


class Batch(Strict):
    sid: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    phrases: list[Phrase] = Field(min_length=1, max_length=32)
    previous: Summary | None = None
    model: Literal[
        "qwen2.5:0.5b", "qwen2.5:1.5b", "qwen2.5:7b", "gpt-4.1-mini", "extract"
    ] = MODEL
    detail: bool = False
    eco: bool = False

    @model_validator(mode="after")
    def ordered(self):
        if sum(len(f.text) for f in self.phrases) > 2300:
            raise ValueError("size")
        for a, b in zip(self.phrases, self.phrases[1:]):
            if b.id <= a.id or b.ms < a.ms:
                raise ValueError("order")
        if self.previous:
            old = self.previous
            if old.ms > self.phrases[0].ms or any(
                max(c.ids) >= self.phrases[0].id
                for c in [old.topic, *old.past, old.now]
            ):
                raise ValueError("stale")
        return self


class Selection(Strict):
    topic: Positive
    now: Positive
    past: list[Positive] = Field(max_length=3)


class DetailedSelection(Selection):
    past: list[Positive] = Field(max_length=7)


# Resolve only an explicit replacement of the immediately preceding final number.
# Never infer a measurement, compute a value, or modify the transcript.
DIGIT = r"[+−-]?\d+(?:[.,]\d+)?"
WORD = r"(?:ноль|один|два|три|четыре|пять|шесть|семь|восемь|девять|десять|одиннадцать|двенадцать|тринадцать|четырнадцать|пятнадцать|шестнадцать|семнадцать|восемнадцать|девятнадцать|двадцать|тридцать|сорок|пятьдесят|шестьдесят|семьдесят|восемьдесят|девяносто|сто)"
NUMBER = rf"(?:{DIGIT}|{WORD}(?:\s+{WORD}){{0,2}})"
FIX = re.compile(rf"^поправка[,:\s]+({NUMBER})[.!]?$", re.I)
ENDING = re.compile(rf"(?<!\w){NUMBER}([.!]?)$", re.I)


def short(text):
    if len(text) <= 145:
        return text
    # Prefer the end for continuous speech that has no punctuation.
    return "…" + text[-143:].split(" ", 1)[-1]


def evidence(batch):
    previous = batch.previous
    rows = []
    if previous:
        for c in [previous.topic, *previous.past, previous.now]:
            if c not in rows:
                rows.append(c)
    old_count = len(rows)
    for phrase in batch.phrases:
        # Split complete sentences, but leave decimals and formulas intact.
        for value in re.split(
            r"(?<=[.!?])\s+|\s+(?=поправка\b)", phrase.text, flags=re.I
        ):
            value = " ".join(value.split())
            if not value:
                continue
            fix = FIX.fullmatch(value)
            if fix and rows and ENDING.search(rows[-1].text):
                before = rows[-1]
                updated = ENDING.sub(lambda m: fix[1] + m[1], before.text)
                refs = list(dict.fromkeys([*before.ids, phrase.id]))[-4:]
                rows[-1] = Claim(text=short(updated), ids=refs)
                old_count = min(old_count, len(rows) - 1)
            else:
                while len(value) > 145:
                    idx = value.rfind(" ", 0, 146)
                    if idx < 1:
                        idx = 145
                    rows.append(Claim(text=value[:idx], ids=[phrase.id]))
                    value = value[idx:].strip()
                if value:
                    rows.append(Claim(text=value, ids=[phrase.id]))
    if len(rows) <= old_count or len(rows) > 64:
        raise ValueError("no usable candidates")
    return rows, old_count


class Ollama:
    def __init__(self, batch, key=None):
        self.batch = batch
        self.key = key

    async def choose(self, rows, old_count):
        cloud = self.batch.model == CLOUD
        detailed = self.batch.detail
        selected = DetailedSelection if detailed else Selection
        if not cloud and MODE == "disabled":
            raise httpx.ConnectError("unavailable")
        # Each candidate has a local ID mapped to one or more immutable phrase IDs.
        ids = list(range(1, len(rows) + 1))
        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "topic": {"type": "integer", "enum": ids if not old_count else [1]},
                "now": {"type": "integer", "enum": [len(rows)]},
                "past": {
                    "type": "array",
                    "maxItems": 7 if detailed else 3,
                    "items": {"type": "integer", "enum": ids[:-1] or ids},
                },
            },
            "required": ["topic", "now", "past"],
        }
        data = {
            "состояние": old_count,
            "фразы": [[i, r.text] for i, r in enumerate(rows, 1)],
        }
        body = {
            "model": self.batch.model,
            "stream": False,
            "format": schema,
            "keep_alive": "90s",
            "messages": [
                {"role": "system", "content": DETAILED_PROMPT if detailed else PROMPT},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ],
            "options": {
                "num_ctx": 3072,
                "num_predict": 85,
                "num_thread": 1,
                "temperature": 0,
                "seed": 7,
            },
        }
        headers = {}
        url = ENDPOINT
        if cloud:
            if not self.key:
                raise ValueError("online disabled")
            # No redirects or user-provided hosts. Never include the API key in model input.
            headers = {"Authorization": "Bearer " + self.key}
            url = ONLINE_URL
            body = {
                "model": CLOUD,
                "messages": body["messages"],
                "store": False,
                "temperature": 0,
                "max_completion_tokens": 180,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "selected_evidence",
                        "strict": True,
                        "schema": schema,
                    },
                },
            }
        async with httpx.AsyncClient(trust_env=False, timeout=TIMEOUT) as client:
            response = await client.post(url, json=body, headers=headers)
            response.raise_for_status()
            if len(response.content) > 16384:
                raise ValueError("size")
            obj = response.json()
            if cloud:
                reply = obj["choices"][0]
                if reply.get("finish_reason") != "stop":
                    raise ValueError("incomplete")
                return selected.model_validate_json(reply["message"]["content"])
            if obj.get("done_reason") != "stop":
                raise ValueError("truncated")
            return selected.model_validate_json(obj["message"]["content"])


def compose(batch, rows, choice):
    count = len(rows)
    if choice.now != count or max([choice.topic, *choice.past]) > count:
        raise ValueError("invalid citation")
    topic = rows[0] if batch.previous else rows[choice.topic - 1]
    now = rows[-1]
    if topic == now and count > 1:
        topic = rows[0]
    # Hold the topic, one early result, and explicit corrections across new topics.
    priority = []
    if batch.previous and batch.previous.past:
        priority.append(batch.previous.past[0])
    priority.extend(r for r in rows[:-1] if len(r.ids) > 1)
    if batch.previous and re.search(
        rf"(?<!\w)(?:{NUMBER}|равн[ао]?|итог|получили|вывод)(?!\w)",
        batch.previous.now.text,
        re.I,
    ):
        priority.append(batch.previous.now)
    priority.extend(rows[i - 1] for i in reversed(choice.past))
    if batch.detail:
        # Keep the definitions, explicit conditions, examples, units and intermediate steps.
        priority.extend(c for c in reversed(rows[:-1]) if IMPORTANT.search(c.text))
    priority.extend(reversed(rows[:-1]))
    past = []
    for c in priority:
        if (
            c in rows
            and c != now
            and c.text != now.text
            and c.text != topic.text
            and all(c.text != p.text for p in past)
        ):
            past.append(c)
        if len(past) == (7 if batch.detail else 3):
            break
    past.sort(key=lambda c: max(c.ids))
    return Summary(topic=topic, now=now, past=past, ms=batch.phrases[-1].ms)


IMPORTANT = re.compile(
    rf"(?<!\w)(?:{NUMBER}|итак|итог|например|поэтому|следовательно|получаем|равн[оа]?|важно|называется|формула|закон|не|нельзя)(?!\w)",
    re.I,
)


def local_selection(rows):
    important = [i for i, c in enumerate(rows[:-1], 1) if IMPORTANT.search(c.text)]
    return Selection(topic=1, now=len(rows), past=important[-3:])


async def generate(batch, model=None, *, key=None):
    rows, old_count = evidence(batch)
    if batch.model == "extract":
        choice = local_selection(rows)
    else:
        choice = await asyncio.wait_for(
            (model or Ollama(batch, key)).choose(rows, old_count), TIMEOUT
        )
    return compose(batch, rows, choice)
