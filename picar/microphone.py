"""Live sound from the USB microphone, through the `arecord` program."""

import subprocess
import threading
from collections import deque

RATE = 16000  # samples per second, also in index.html
COMMAND = (
    f"arecord -q -D plughw:CARD=Device,DEV=0 -t raw -f S16_LE -c 1 -r {RATE}"
    " --period-time=50000 --buffer-time=200000"
).split()
CHUNK = RATE // 20 * 2  # bytes in 0.05 s


class Microphone:
    """Records only while somebody listens. All listeners share one recording."""

    def __init__(self, command=COMMAND, timeout=3.0):
        self._command = command
        self._timeout = timeout  # seconds without sound before giving up
        self._changed = threading.Condition()
        self._process = None
        self._chunks = deque(maxlen=8)  # a slower listener misses some sound
        self._count = 0
        self._listeners = 0
        self._closed = False

    @property
    def on(self):
        return self._process is not None

    def listen(self, send):
        """Call `send` with new sound until it fails. OSError if the sound ends."""
        with self._changed:
            if self._process is None:
                self._start()
            process, seen = self._process, self._count
            self._listeners += 1
        try:
            while True:
                with self._changed:
                    self._changed.wait_for(
                        lambda: self._count != seen or self._process is not process,
                        self._timeout,
                    )
                    if self._process is not process or self._count == seen:
                        raise OSError("no sound from the microphone")
                    sound = b"".join(list(self._chunks)[seen - self._count:])
                    seen = self._count
                send(sound)
        finally:
            with self._changed:
                self._listeners -= 1
                if not self._listeners:
                    self._stop()

    def close(self):
        with self._changed:
            self._closed = True
            self._stop()

    def _start(self):
        if self._closed:
            raise OSError("closed")
        self._process = subprocess.Popen(self._command, stdout=subprocess.PIPE)
        self._chunks.clear()
        threading.Thread(target=self._read, args=(self._process,), daemon=True).start()

    def _stop(self):
        if self._process is not None:
            self._process.kill()
            self._process.wait()  # the microphone must be free for the next start
            self._process = None
            self._changed.notify_all()

    def _read(self, process):
        with process.stdout:
            while len(chunk := process.stdout.read(CHUNK)) == CHUNK:
                with self._changed:
                    if self._process is not process:
                        return
                    self._chunks.append(chunk)
                    self._count += 1
                    self._changed.notify_all()
        with self._changed:
            if self._process is process:  # it ended by itself
                self._stop()
