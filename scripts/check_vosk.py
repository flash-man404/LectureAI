"""Local end-to-end startup probe with silence only. Requires the running app."""

import json
import struct
import sys

import httpx
from websockets.sync.client import connect

ORIGIN = "http://127.0.0.1:8765"
MESSAGES = {
    "model": "Отсутствует русская модель. Проверьте папку models.",
    "library": "Не удалось подключить распознаватель или одну из DLL.",
    "stream_model": "Проверьте файлы Vosk 0.56 в папке models.",
    "model_load": "Библиотека Vosk не смогла прочитать модель.",
    "startup_timeout": "Превышено время запуска модели.",
    "startup": "Дочерний процесс Vosk завершился при запуске.",
    "busy": "Уже запущено распознавание в другой вкладке.",
}


def check():
    status = httpx.get(ORIGIN + "/api/status", trust_env=False, timeout=5).json()
    if status.get("version") != "1.2.0":
        sys.exit("Запущен старый сервер. Закройте его окно и повторите обновление.")
    speech = "stream" if status.get("stream") else "small"
    with connect(
        "ws://127.0.0.1:8765/audio", origin=ORIGIN, proxy=None, open_timeout=5
    ) as ws:
        ws.send(json.dumps({"sid": "startup-check", "speech": speech}))
        reply = json.loads(ws.recv(timeout=68))
        if reply.get("type") != "ready":
            reason = reply.get("reason", "unknown")
            sys.exit(
                f"Сбой [{reason}]. " + MESSAGES.get(reason, "Проверьте запуск сервера.")
            )
        ws.send(struct.pack(">II", 1, 100) + bytes(3200))
        result = json.loads(ws.recv(timeout=6))
        if result.get("type") != "ack" or result.get("seq") != 1:
            sys.exit("Сбой при обработке тестового пакета звука.")
    label = "Vosk 0.56" if speech == "stream" else "Vosk 0.22"
    print(f"{label} готов. Сервер 1.2.0 обработал тестовый пакет.", flush=True)


if __name__ == "__main__":
    check()
