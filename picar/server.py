"""HTTP server: the control page and a small JSON API."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .diagnostics import Diagnostics
from .sensors import Sensors
from .speech import Busy

PAGE = Path(__file__).with_name("index.html")
MAX_BODY = 1024
NO_HAT = {"error": "no answer from the HAT"}
BAD_INPUT = (ValueError, KeyError, TypeError, OverflowError)


def make_server(controller, camera, mount, speech, host, port):
    diagnostics = Diagnostics()
    sensors = Sensors()

    class Handler(BaseHTTPRequestHandler):
        timeout = 5  # drop idle connections

        def do_GET(self):
            if self.path == "/":
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/status":
                self._send_status()
            elif self.path == "/api/diagnostics":
                self._send_json(200, diagnostics.read())
            elif self.path == "/api/sensors":
                self._send_json(200, sensors.read())
            elif self.path == "/api/camera":
                picture = camera.picture()
                if picture is None:
                    return self._send_json(503, {"error": "no camera picture"})
                self._send(200, picture, "image/jpeg")
            else:
                self._send_json(404, {"error": "not found"})

        def do_POST(self):
            # Browsers cannot send this type cross-site without permission, so
            # other web pages cannot drive the car.
            if self.headers.get_content_type() != "application/json":
                return self._send_json(415, {"error": "send application/json"})
            if self.path == "/api/stop":
                try:
                    controller.stop()
                except OSError:
                    return self._send_json(503, NO_HAT)
            elif self.path == "/api/drive":
                try:
                    controller.drive(*self._read_numbers("speed", "angle"))
                except BAD_INPUT:
                    message = "expected numeric speed and angle"
                    return self._send_json(400, {"error": message})
                except OSError:
                    return self._send_json(503, NO_HAT)
            elif self.path == "/api/steer":
                try:
                    controller.steer(*self._read_numbers("angle"))
                except BAD_INPUT:
                    return self._send_json(400, {"error": "expected numeric angle"})
                except OSError:
                    return self._send_json(503, NO_HAT)
            elif self.path == "/api/look":
                try:
                    mount.look(*self._read_numbers("pan", "tilt"))
                except BAD_INPUT:
                    message = "expected numeric pan and tilt"
                    return self._send_json(400, {"error": message})
                except OSError:
                    return self._send_json(503, NO_HAT)
            elif self.path == "/api/say":
                try:
                    command = self._read_json()
                    speech.say(command["text"], command["language"])
                except BAD_INPUT:
                    message = "expected a short text and language cs or en"
                    return self._send_json(400, {"error": message})
                except Busy:
                    return self._send_json(409, {"error": "already speaking"})
                except OSError as error:
                    print(f"Speech: {error}")
                    return self._send_json(503, {"error": "cannot speak"})
            else:
                return self._send_json(404, {"error": "not found"})
            self._send_status()

        def _read_json(self):
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= MAX_BODY:
                raise ValueError("missing or oversized body")
            return json.loads(self.rfile.read(length))

        def _read_numbers(self, *names):
            command = self._read_json()
            return [float(command[name]) for name in names]

        def _send_status(self):
            commit = os.environ.get("PICAR_COMMIT", "dev")
            status = {**controller.status(), **mount.status(), "commit": commit}
            self._send_json(200, status)

        def _send_json(self, code, data):
            self._send(code, json.dumps(data).encode(), "application/json")

        def _send(self, code, body, content_type):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_request(self, code="-", size="-"):
            pass  # drive commands arrive several times a second

    return ThreadingHTTPServer((host, port), Handler)
