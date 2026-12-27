"""One disposable recognizer per connection. Only pipes carry session data."""

import json
import os
import sys

from .speech import FRAME, VoskStream, MODEL, LARGE_MODEL


def review():
    from .streaming import QwenASR

    if hasattr(os, "nice"):
        try:
            os.nice(10)
        except OSError:
            pass
    model = QwenASR()
    print("ready", flush=True)
    source = sys.stdin.buffer
    while header := source.read(4):
        size = int.from_bytes(header, "big")
        if not 0 < size <= 120 * FRAME or size % FRAME:
            return
        pcm = source.read(size)
        if len(pcm) != size:
            return
        print(json.dumps(model.decode(pcm)), flush=True)
        del pcm


def main():
    source = sys.stdin.buffer
    config = json.loads(source.readline().decode("utf-8"))
    try:
        if config.get("speech") in ("stream", "qwen"):
            from .streaming import ZipformerStream

            recognizer = ZipformerStream(config["terms"])
        else:
            recognizer = VoskStream(
                config["terms"], LARGE_MODEL if config["large"] else MODEL
            )
    except (ImportError, OSError):
        print("library", flush=True)
        return
    except Exception:
        # Vosk reports invalid model data with a generic Exception.
        print("model_load", flush=True)
        return
    print("ready", flush=True)
    while True:
        audio = source.read(FRAME)
        if len(audio) != FRAME:
            return
        print(json.dumps(recognizer.feed(audio)), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--review"]:
        review()
    else:
        main()
