"""Streaming speech adapter. No grammar restriction and no files per session."""

import json
import re
from collections import deque
from pathlib import Path

MODEL = Path(__file__).resolve().parents[1] / "models" / "vosk-model-small-ru-0.22"
LARGE_MODEL = MODEL.with_name("vosk-model-ru-0.42")
RATE = 16000
FRAME = 3200  # 100 ms of mono PCM16


class Glossary:
    """Only explicit, literal multi-word aliases. Leave ambiguous words alone."""

    def __init__(self, source=""):
        self.rules = []
        for line in source[:3000].splitlines()[:80]:
            phrase, _, label = line.partition("=")
            parts = phrase.split()
            if 2 <= len(parts) <= 10 and 0 < len(label.strip()) <= 60:
                pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, parts)) + r"(?!\w)"
                self.rules.append((re.compile(pattern, re.I), label.strip()))

    def apply(self, text):
        for pattern, label in self.rules:
            text = pattern.sub(lambda _: label, text)
        return text


class Segmenter:
    """Commit a stable prefix without resetting Vosk in the middle of a word."""

    def __init__(self, glossary):
        self.glossary = glossary
        self.history = deque(maxlen=12)
        self.sent = []
        self.last = ""
        self.ticks = 0

    def update(self, text, final):
        self.ticks += 1
        words = text.split()
        out = []
        # Align the already committed prefix even if a later decoding merged words.
        offset = len(self.sent)
        if self.sent and words[:offset] != self.sent:
            for n in (3, 2):
                anchor = self.sent[-n:]
                matches = [
                    i
                    for i in range(max(n, offset - 3), min(len(words), offset + 3) + 1)
                    if words[i - n : i] == anchor
                ]
                if matches:
                    offset = min(matches, key=lambda x: abs(x - offset))
                    break
        tail = words[offset:]
        self.history.append(tail)
        if not final and self.ticks >= 80 and len(tail) >= 5:
            count = 0
            for column in zip(*self.history):
                if len(set(column)) > 1 or count >= len(tail) - 3:
                    break
                count += 1
            if count:
                out.append((self.glossary.apply(" ".join(tail[:count])), True))
                self.sent = words[: offset + count]
                tail = tail[count:]
                self.history.clear()
                self.ticks = 0
                self.last = ""
        value = self.glossary.apply(" ".join(tail))
        if final:
            if value or self.last:
                out.append((value, True))
            self.__init__(self.glossary)
        elif value and value != self.last:
            out.append((value, False))
            self.last = value
        return out


class VoskStream:
    def __init__(self, terms="", path=MODEL):
        from vosk import Model, KaldiRecognizer, SetLogLevel

        SetLogLevel(-1)
        # A relative path keeps non-ASCII Windows user folder names out of the native API.
        local = (
            path.relative_to(Path.cwd())
            if isinstance(path, Path) and path.is_relative_to(Path.cwd())
            else path
        )
        self.model = Model(str(local))
        self.recognizer = KaldiRecognizer(self.model, RATE)
        self.recognizer.SetWords(True)
        self.split = Segmenter(Glossary(terms))

    def feed(self, pcm):
        final = bool(self.recognizer.AcceptWaveform(pcm))
        result = self.recognizer.Result() if final else self.recognizer.PartialResult()
        obj = json.loads(result)
        text = obj.get("text" if final else "partial", "")
        parts = self.split.update(text, final)
        return [
            (
                value,
                done,
                uncertain_words(value, obj.get("result", [])) if final else [],
            )
            for value, done in parts
        ]

    def flush(self):
        return self.split.update(
            json.loads(self.recognizer.FinalResult())["text"], True
        )


def uncertain_words(text, words):
    # Skip aliases or mismatches: confidence belongs to original tokens only.
    tokens = text.split()
    if not tokens or len(tokens) > len(words):
        return []
    tail = words[-len(tokens) :]
    if tokens != [w.get("word") for w in tail]:
        return []
    return [i for i, w in enumerate(tail) if w.get("conf", 1.0) < 0.62]
