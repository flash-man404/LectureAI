"""Integration with the installed local Ollama. Prints no model text."""

import time
import httpx

from app.main import ORIGIN
from tests.test_core import CONTROL


def main():
    old = None
    number = 0
    with httpx.Client(
        base_url=ORIGIN, trust_env=False, headers={"Origin": ORIGIN}, timeout=30
    ) as client:
        for i, words in enumerate(
            [
                CONTROL,
                ["Ошибка равна четырём градусам."],
                ["Перейдём к механике.", "Обсудим свойства пружины."],
            ]
        ):
            phrases = []
            for text in words:
                number += 1
                phrases.append(dict(text=text, id=number, ms=number * 1000))
            before = time.monotonic()
            response = client.post(
                "/api/notes",
                json=dict(sid="control", phrases=phrases, previous=old, detail=True),
            )
            response.raise_for_status()
            note = response.json()["summary"]
            assert (
                note["ms"] == number * 1000
                and "56" in str(note)
                and "52" not in str(note)
            )
            if i == 0:
                assert "не меняем" in str(note) and "ошибк" not in str(note).lower()
            else:
                assert old["topic"] == note["topic"] and "четырём" in str(note)
            if i == 2:
                assert "пружин" in note["now"]["text"]
            old = note
            print(
                f"Проверка {i + 1}/3 пройдена за {time.monotonic() - before:.2f} с",
                flush=True,
            )


if __name__ == "__main__":
    main()
