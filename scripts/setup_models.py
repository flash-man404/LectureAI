"""Network use is confined to this explicit installation step."""

import hashlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile

from app.runtime import env, executable, start_ollama, stop_ollama
from app.speech import MODEL

URL = "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"
SHA = "961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4"


def speech():
    if (MODEL / "am/final.mdl").is_file() and (MODEL / "conf/model.conf").is_file():
        print("Русская модель Vosk установлена.")
        return
    archive = MODEL.parent / (MODEL.name + ".zip")
    MODEL.parent.mkdir(exist_ok=True)
    if not archive.exists():
        print("Загрузка русской модели Vosk (46 МБ)…", flush=True)
        part = archive.with_suffix(".part")
        with urllib.request.urlopen(URL, timeout=90) as response, part.open("wb") as file:
            shutil.copyfileobj(response, file)
        if hashlib.sha256(part.read_bytes()).hexdigest() != SHA:
            sys.exit("Контрольная сумма загрузки Vosk не совпала. Повторите установку.")
        part.replace(archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA:
        sys.exit("Проверьте архив Vosk в models. Контрольная сумма не совпала.")
    with zipfile.ZipFile(archive) as source:
        source.extractall(MODEL.parent)
    print("Vosk установлен.")


def summary():
    binary = executable()
    if not binary:
        print("Ollama не найдена. Для конспекта установите её и повторите установку.")
        return False
    process = start_ollama()
    if not process:
        print("Не удалось запустить Ollama. Проверьте порт 11435.")
        return False
    try:
        model = "qwen2.5:1.5b"
        if subprocess.run([binary, "show", model], env=env(), capture_output=True).returncode == 0:
            print("Модель Qwen2.5 уже установлена.")
            return True
        print("Загрузка модели Qwen2.5 1.5B (986 МБ)…", flush=True)
        return subprocess.run([binary, "pull", model], env=env()).returncode == 0
    finally:
        stop_ollama(process)


if __name__ == "__main__":
    speech()
    if "--speech-only" not in sys.argv and not summary():
        print("Конспект пока недоступен. Субтитры и демо можно запускать.")
    print("Запустите start.cmd.")
