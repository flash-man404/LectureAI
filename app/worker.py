"""One disposable recognizer per connection. Only pipes carry session data."""

import json
import sys

from .speech import FRAME, VoskStream, MODEL, LARGE_MODEL


def main():
    source = sys.stdin.buffer
    config = json.loads(source.readline().decode("utf-8"))
    try:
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
    main()
