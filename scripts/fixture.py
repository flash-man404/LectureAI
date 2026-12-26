"""Optional synthetic Russian test set. Writes a test WAV only to stdout."""

import io
import struct
import sys
import wave
from piper import PiperVoice

TEXTS = [
    "Задано шестьдесят градусов.",
    "Датчик показывает пятьдесят два.",
    "Поправка, пятьдесят шесть.",
    "Мощность пока не меняем.",
    "Ошибка равна четырём градусам.",
    "Сейчас рассмотрим обратную связь.",
    "Регулятор получает сигнал.",
    "Температура воды растёт.",
    "Рассмотрим график температуры.",
    "По горизонтали отложим время.",
    "Перейдём к следующей теме.",
    "Пружина растягивается.",
    "Измерим длину пружины.",
    "На тело действует сила.",
    "Как найти жёсткость пружины?",
    "Продолжим работу с графиком.",
]
if __name__ == "__main__":
    voice = PiperVoice.load(sys.argv[1])
    out = io.BytesIO()
    rate = voice.config.sample_rate
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        for sentence in TEXTS:
            pcm = b"".join(chunk.audio_int16_bytes for chunk in voice.synthesize(sentence))
            # Mark acoustic onset at first sample above ~1.5% full scale.
            pos = next(i for i, (v,) in enumerate(struct.iter_unpack("<h", pcm)) if abs(v) > 480)
            print(round((w.tell() + pos) / rate, 4), file=sys.stderr)
            w.writeframes(pcm + bytes(2 * rate))
    sys.stdout.buffer.write(out.getvalue())
