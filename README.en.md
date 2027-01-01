# LectureAI

[По-русски](README.md) · [Demo](LectureAI-1.1-Demo.html) · [Report a problem](https://github.com/flash-man404/LectureAI/issues/new)

LectureAI turns a lecturer’s microphone feed into live Russian captions for a classroom display and students’ phones. It is designed for deaf and hard-of-hearing students, including cochlear implant users.

A student may miss a technical term while looking down at their notes. They can scroll back through recent captions, then jump to the live line. The lecturer can add course terms, adjust the text for a projector and route the same microphone to speakers. Students can choose their own type size and spacing on a phone.

![LectureAI classroom display and student view](LectureAI-1.1.png)

## Try the example without installing anything

Download the [standalone HTML demo](LectureAI-1.1-Demo.html) using **Download raw file** and open it in a browser. It plays a prepared physics lesson. Choose **На телефоне** for the student view. The demo shows the interface and requires neither audio capture nor a network connection.

## Start a live session on Windows

1. Download the [source ZIP](https://github.com/flash-man404/LectureAI/archive/refs/heads/main.zip) and extract it. Use Windows 10 or 11 on x64, [Python 3.12 x64](https://www.python.org/downloads/release/python-31210/) with the Python launcher, and Chrome or Edge. Install [Ollama](https://ollama.com/download/windows) for local AI notes.
2. Run **install.cmd** beside this README. The installer downloads Python dependencies, the small Russian Vosk model and, if Ollama is installed, Qwen2.5 for notes.
3. Run **start.cmd** in the same folder. Keep the console open. If necessary, open [the local app](http://127.0.0.1:8765/).
4. Choose **Проверить речь** to test the microphone. Then choose **Начать лекцию** and wait for **В эфире**. If the microphone already feeds a PA system, leave computer monitoring off to prevent feedback.
5. To share captions on a trusted local network, choose **QR-код** and **Открыть доступ**. Keep the code private. Phones receive text, while the presenter’s PC runs recognition. End the session with **Завершить**.

## How speech and notes work

Choose **Распознавание речи** before class to install Vosk Streaming RU 0.56 or add Qwen3-ASR 0.6B. Vosk displays the first words immediately as it recognizes them. A separate process can check short phrases while captions continue. If the check takes too long, the app keeps the Vosk result.

Local recognition and notes work offline after setup. The optional online notes mode requires explicit consent to send text and a separate API key. The application does not write classroom audio or transcripts to disk. Treat notes and captions as fallible, especially for numbers and formulas.

## Evidence and limitations

In a Chromium test with 16 synthetic Russian utterances, Vosk 0.56 with Qwen3-ASR and local Qwen2.5 notes showed initial text within two seconds for all 16 utterances. The 95th percentile was 0.859 seconds. This measures time to first visible text. Classroom acoustics, sustained device temperatures and accuracy on live lectures still need field testing.

See the [test protocol and earlier results](PROTOCOL.md) and [model and dependency notices](LectureAI/system/COMPONENTS.txt). To run the test suite from the project root in a Python 3.12 virtual environment, use

```sh
python -m pip install -r requirements-test.txt
python -m unittest -q
```

## Maintenance and feedback

[@flash-man404](https://github.com/flash-man404) maintains LectureAI. [Open an issue](https://github.com/flash-man404/LectureAI/issues/new) with the app version, browser, recognition model, steps to reproduce and expected behavior. For caption errors, use an invented example. Keep classroom recordings, personal data and API keys out of public issues.

## License

LectureAI's original code is licensed under the [Apache License 2.0](LICENSE). Third-party software, fonts, models and other assets retain their respective licenses. See the [component notices](LectureAI/system/COMPONENTS.txt).
