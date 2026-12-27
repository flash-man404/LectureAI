"""Russian Vosk Streaming (Zipformer2) and local Qwen3-ASR inference."""

from pathlib import Path
from .asr_models import folder
from .speech import RATE, Glossary, Segmenter


def local(name):
    path = folder(name)
    return path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path


def samples(pcm):
    return [v / 32768 for v in memoryview(pcm).cast("h")]


def audible(pcm):
    # Evaluate 20 ms windows, so a consonant needn't fill an entire 100 ms packet.
    data = memoryview(pcm).cast("h")
    return any(
        sum(v * v for v in data[k : k + 320]) > 160**2 * 320
        for k in range(0, len(data), 320)
    )


class ZipformerStream:
    def __init__(self, terms=""):
        import sherpa_onnx as sh

        path = local("stream")
        am = path / "am-onnx"
        self.model = sh.OnlineRecognizer.from_transducer(
            tokens=str(path / "lang/tokens.txt"),
            encoder=str(am / "encoder.int8.onnx"),
            decoder=str(am / "decoder.int8.onnx"),
            joiner=str(am / "joiner.int8.onnx"),
            num_threads=1,
            enable_endpoint_detection=True,
            rule1_min_trailing_silence=2.4,
            rule2_min_trailing_silence=1.2,
            rule3_min_utterance_length=60,
            dither=3e-5,
            decoding_method="modified_beam_search",
            max_active_paths=6,
        )
        self.split = Segmenter(Glossary(terms))
        self.reset()

    def reset(self):
        self.channel = self.model.create_stream()
        self.quiet = self.count = 0
        self.previous = None

    def feed(self, pcm):
        loud = audible(pcm)
        if not loud and not self.count:
            self.previous = pcm
            return []
        s = self.channel
        if self.previous is not None:
            s.accept_waveform(RATE, samples(self.previous))
            self.previous = None
            self.count += 1
        self.count += 1
        self.quiet = 0 if loud else self.quiet + 1
        s.accept_waveform(RATE, samples(pcm))
        while self.model.is_ready(s):
            self.model.decode_stream(s)
        # Native endpointing also works when steady room noise exceeds the gate.
        done = self.quiet >= 8 or self.model.is_endpoint(s)
        if done:
            s.accept_waveform(RATE, [0.0] * 10400)
            s.input_finished()
            while self.model.is_ready(s):
                self.model.decode_stream(s)
        text = self.model.get_result(s)
        # A long phrase can already have a committed prefix. Never revise it.
        frames = self.count if done and not self.split.sent else 0
        parts = self.split.update(text, done)
        if done:
            self.reset()
        return [(value, final, [], frames) for value, final in parts]


class QwenASR:
    def __init__(self):
        import sherpa_onnx as sh

        path = local("qwen")
        self.model = sh.OfflineRecognizer.from_qwen3_asr(
            conv_frontend=str(path / "conv_frontend.onnx"),
            encoder=str(path / "encoder.int8.onnx"),
            decoder=str(path / "decoder.int8.onnx"),
            tokenizer=str(path / "tokenizer"),
            num_threads=1,
            max_new_tokens=96,
        )

    def decode(self, pcm):
        stream = self.model.create_stream()
        stream.accept_waveform(RATE, samples(pcm))
        self.model.decode_stream(stream)
        return stream.result.text
