"""Live pictures from the Raspberry Pi camera, through the `rpicam-vid` program."""

import subprocess
import threading
import time

COMMAND = (
    "rpicam-vid --nopreview --verbose 0 --timeout 0 --codec mjpeg --flush"
    " --width 640 --height 480 --framerate 15 --output -"
).split()
JPEG_END = b"\xff\xd9"  # cannot occur inside the picture data


class Camera:
    """Runs the camera only while somebody asks for pictures."""

    def __init__(self, command=COMMAND, idle=5.0):
        self._command = command
        self._idle = idle  # seconds without a request before the camera stops
        self._changed = threading.Condition()
        self._process = None
        self._picture = None
        self._count = 0
        self._wanted = 0.0
        self._closed = False

    def picture(self, timeout=4.0):
        """Wait for the next picture (JPEG). None if the camera gives none."""
        with self._changed:
            self._wanted = time.monotonic()
            if self._process is None and not self._start():
                return None
            process, count = self._process, self._count
            self._changed.wait_for(
                lambda: self._count != count or self._process is not process, timeout
            )
            if self._count != count:
                return self._picture
            process.kill()  # stuck or already gone: the next request starts it again
            return None

    def close(self):
        with self._changed:
            self._closed = True
            if self._process is not None:
                self._process.kill()

    def _start(self):
        if self._closed:
            return False
        try:
            self._process = subprocess.Popen(self._command, stdout=subprocess.PIPE)
        except OSError:  # not a Raspberry Pi
            return False
        threading.Thread(target=self._read, args=(self._process,), daemon=True).start()
        return True

    def _read(self, process):
        data = b""
        while chunk := process.stdout.read1(65536):
            *pictures, data = (data + chunk).split(JPEG_END)
            if not pictures:
                continue
            with self._changed:
                self._picture = pictures[-1] + JPEG_END
                self._count += 1
                self._changed.notify_all()
                if time.monotonic() - self._wanted > self._idle:
                    break
        process.kill()
        process.wait()  # the camera must be free before it can start again
        process.stdout.close()
        with self._changed:
            self._process = None
            self._changed.notify_all()
