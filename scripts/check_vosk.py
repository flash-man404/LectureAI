"""Local end-to-end startup probe with silence only. Requires the running app."""
import json
import struct
import sys

import httpx
from websockets.sync.client import connect

ORIGIN = "http://127.0.0.1:8765"
MESSAGES = {
    "model": "Отсутствует русская модель. Проверьте папку models.",
    "library": "Не удалось подключить Vosk или одну из DLL.",
    "model_load": "Библиотека Vosk не смогла прочитать модель.",
    "startup_timeout": "Модель загружалась больше 25 секунд.",
    "startup": "Дочерний процесс Vosk завершился при запуске.",
    "busy": "Уже запущено распознавание в другой вкладке.",
}


def check():
    status = httpx.get(ORIGIN + "/api/status", trust_env=False, timeout=5).json()
    if status.get("version") != "1.1.0":
        sys.exit("Запущен старый сервер. Закройте его окно и повторите обновление.")
    with connect("ws://127.0.0.1:8765/audio", origin=ORIGIN, proxy=None, open_timeout=5) as ws:
        ws.send(json.dumps({"sid": "startup-check"}))
        reply = json.loads(ws.recv(timeout=33))
        if reply.get("type") != "ready":
            reason = reply.get("reason", "unknown")
            sys.exit(f"Сбой [{reason}]. " + MESSAGES.get(reason, "Проверьте запуск сервера."))
        ws.send(struct.pack(">II", 1, 100) + bytes(3200))
        result = json.loads(ws.recv(timeout=6))
        if result.get("type") != "ack" or result.get("seq") != 1:
            sys.exit("Сбой при обработке тестового пакета звука.")
    print("Vosk готов. Сервер 1.1.0 обработал тестовый пакет.", flush=True)


if __name__ == "__main__":
    check()
