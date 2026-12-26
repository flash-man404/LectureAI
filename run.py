import os
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

from app.runtime import start_ollama, stop_ollama


def open_browser():
    for _ in range(120):
        try:
            with socket.create_connection(("127.0.0.1", 8765), timeout=0.2):
                break
        except OSError:
            time.sleep(0.2)
    else:
        print("Сервер не ответил на порту 8765.", flush=True)
        return
    if "--check-voice" in sys.argv:
        from scripts.check_vosk import check

        print("Проверяю Vosk без микрофона…", flush=True)
        try:
            check()
        except (SystemExit, Exception) as exc:
            print(f"Проверка Vosk завершилась с ошибкой. {exc}", flush=True)
            print("Сохраните снимок этого окна. Остановить сервер — Ctrl+C.", flush=True)
            return
    webbrowser.open("http://127.0.0.1:8765/?v=1.1.0")


if __name__ == "__main__":
    with socket.socket() as check:
        check.settimeout(0.3)
        if check.connect_ex(("127.0.0.1", 8765)) == 0:
            sys.exit("Порт 8765 занят. Проверьте, не запущена ли уже «Лекция ИИ».")
    ollama = None
    try:
        if "--managed" in sys.argv:
            try:
                ollama = start_ollama()
            except OSError:
                pass
            os.environ["LECTURE_OLLAMA"] = "managed" if ollama else "disabled"
            if not ollama:
                print("Локальная Ollama не запущена. Доступны субтитры и демо.")
        if "--no-browser" not in sys.argv:
            threading.Thread(target=open_browser, daemon=True).start()
        print("Лекция ИИ — http://127.0.0.1:8765/   Остановить сервер — Ctrl+C", flush=True)
        uvicorn.run(
            "app.main:app",
            host="127.0.0.1",
            port=8765,
            access_log=False,
            proxy_headers=False,
            ws_max_size=32768,
            ws_max_queue=8,
            ws_per_message_deflate=False,
            log_level="warning",
        )
    finally:
        stop_ollama(ollama)
