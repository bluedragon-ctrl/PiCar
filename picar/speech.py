"""Speech in Czech and English, with the Piper program and the HAT speaker."""

import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

VOICES = {"cs": "cs_CZ-jirka-medium", "en": "en_US-ryan-medium"}
VOICE_DIR = Path.home() / ".piper_models"  # the same as in SunFounder's library
MAX_LENGTH = 300  # characters
AMPLIFIER_PIN = "20"  # Robot HAT V4


class Busy(Exception):
    """The car is already speaking."""


class Speech:
    def __init__(self):
        self._speaking = threading.Lock()
        self._starting = threading.Lock()
        self._process = None
        self._closed = False

    def say(self, text, language):
        """Speak, and return when finished. OSError if that is not possible."""
        voice = VOICES[language]
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_LENGTH:
            raise ValueError(f"expected 1 to {MAX_LENGTH} characters")
        if not self._speaking.acquire(blocking=False):
            raise Busy
        try:
            with tempfile.TemporaryDirectory() as folder:
                sound = os.path.join(folder, "speech.wav")
                model = str(VOICE_DIR / f"{voice}.onnx")
                line = " ".join(text.split()) + "\n"
                self._run(["piper", "-m", model, "-f", sound], line, timeout=60)
                self._play(sound)
        finally:
            self._speaking.release()

    def close(self):
        """Stop speaking, and wait until the amplifier is off."""
        with self._starting:
            self._closed = True
            if self._process is not None:
                self._process.kill()
        if self._speaking.acquire(timeout=5):
            self._speaking.release()

    def _play(self, sound):
        try:
            self._amplifier(True)
            self._run(["pw-play", sound], timeout=120)
            time.sleep(0.2)  # let the last sound leave the buffers
        finally:
            # The speaker can heat up while the amplifier is on but silent.
            self._amplifier(False)

    def _amplifier(self, on):
        # Not through _run: it must also switch off after close().
        command = ["pinctrl", "set", AMPLIFIER_PIN, "op", "dh" if on else "dl"]
        if subprocess.run(command, timeout=5).returncode:
            raise OSError("cannot switch the amplifier")

    def _run(self, command, text=None, timeout=None):
        # A system service does not get this variable, and PipeWire needs it.
        env = dict(os.environ)
        if hasattr(os, "getuid"):
            env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        with self._starting:
            if self._closed:
                raise OSError("closed")
            process = self._process = subprocess.Popen(
                command, stdin=subprocess.PIPE, env=env, encoding="utf-8"
            )
        try:
            process.communicate(text, timeout)
        except subprocess.TimeoutExpired as error:
            raise OSError(f"{command[0]} takes too long") from error
        finally:
            process.kill()  # does nothing if it has finished
            process.wait()
        if process.returncode:
            raise OSError(f"{command[0]} failed")
