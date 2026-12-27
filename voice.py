"""Microphone -> speech detection -> text, all on this computer. Speaking interrupts the agent at once."""

import collections
import queue
import sys
import threading
import types

import numpy as np

RATE, CHUNK = 16000, 512  # 32 ms, what the speech detector takes
START, END, QUIET = 0.6, 0.35, 20  # probabilities, and 0.64 s of silence that ends a sentence


class Voice(threading.Thread):
    """on_start() when speech begins, on_text(text) after it ends ('' when nothing was understood)."""

    def __init__(self, on_start, on_text, on_error):
        super().__init__(daemon=True)
        self.on_start, self.on_text, self.on_error = on_start, on_text, on_error
        self.stopped = threading.Event()
        self.level = 0.0  # loudness, for the panel

    def run(self) -> None:
        try:
            # faster-whisper wants av only to read media files. Its codecs are GPL, so the package leaves it out.
            sys.modules.setdefault("av", types.ModuleType("av"))
            import sounddevice
            from faster_whisper import WhisperModel
            from faster_whisper.vad import get_vad_model

            self.detector = get_vad_model()
            self.whisper = WhisperModel("base", device="cpu", compute_type="int8")
            chunks: queue.Queue = queue.Queue()
            with sounddevice.InputStream(samplerate=RATE, blocksize=CHUNK, channels=1, dtype="float32",
                                         callback=lambda data, *_: chunks.put(data[:, 0].copy())):
                self.listen(chunks)
        except Exception as exc:
            self.on_error(f"microphone: {exc}")

    def listen(self, chunks: queue.Queue) -> None:
        recent, speech, quiet, sure = collections.deque(maxlen=16), None, 0, 0
        while not self.stopped.is_set():
            try:
                recent.append(chunks.get(timeout=0.5))
            except queue.Empty:
                continue
            self.level = float(np.sqrt(np.mean(recent[-1] ** 2)))
            p = float(np.ravel(self.detector(np.concatenate(recent)))[-1])
            if speech is None:
                sure = sure + 1 if p > START else 0
                if sure == 3:  # 0.1 s: not a click or a cough
                    self.on_start()
                    speech, quiet = list(recent), 0
                continue
            speech.append(recent[-1])
            quiet = quiet + 1 if p < END else 0
            if quiet == QUIET or len(speech) > 30 * RATE // CHUNK:
                self.on_text(self.text_of(np.concatenate(speech)))
                speech, sure = None, 0

    def text_of(self, audio: np.ndarray) -> str:
        parts, _ = self.whisper.transcribe(audio, beam_size=1)
        return " ".join(p.text.strip() for p in parts if p.no_speech_prob < 0.6).strip()  # it invents words for noise
