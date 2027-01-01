import json
import threading
import time
import unittest
import urllib.error
import urllib.request

from picar.car import Controller
from picar.server import make_server


class FakeCar:
    name = "fake"

    def __init__(self):
        self.calls = []

    def drive(self, speed, angle):
        self.calls.append((speed, angle))

    def stop(self):
        self.calls.append("stop")


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.car = FakeCar()
        self.controller = Controller(self.car, timeout=0.2)
        self.addCleanup(self.controller.close)

    def test_limits_speed_and_angle(self):
        self.controller.drive(500, -90)
        self.assertEqual(self.car.calls, [(100, -30)])

    def test_rejects_nan(self):
        with self.assertRaises(ValueError):
            self.controller.drive(float("nan"), 0)
        self.assertEqual(self.car.calls, [])

    def test_stops_when_commands_cease(self):
        self.controller.drive(50, 0)
        time.sleep(0.5)
        self.assertEqual(self.car.calls, [(50, 0), "stop"])

    def test_repeated_commands_keep_it_moving(self):
        for _ in range(10):
            self.controller.drive(50, 0)
            time.sleep(0.05)
        self.assertEqual(self.car.calls, [(50, 0)])

    def test_close_stops_and_ignores_later_commands(self):
        self.controller.close()
        self.controller.drive(50, 0)
        self.assertEqual(self.car.calls, ["stop"])


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.car = FakeCar()
        controller = Controller(self.car, timeout=5)
        self.addCleanup(controller.close)
        server = make_server(controller, "127.0.0.1", 0)
        self.url = f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, path, body=None, content_type="application/json"):
        request = urllib.request.Request(
            self.url + path, data=body, headers={"Content-Type": content_type}
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read()

    def test_page_and_status(self):
        self.assertEqual(self.request("/")[0], 200)
        code, body = self.request("/api/status")
        self.assertEqual((code, json.loads(body)["car"]), (200, "fake"))

    def test_drive_and_stop(self):
        code, body = self.request("/api/drive", b'{"speed": 40, "angle": 10}')
        self.assertEqual((code, json.loads(body)["speed"]), (200, 40))
        self.assertEqual(self.request("/api/stop", b"{}")[0], 200)
        self.assertEqual(self.car.calls, [(40, 10), "stop"])

    def test_bad_requests_do_not_move_the_car(self):
        for body in (b"", b"nope", b"[]", b"{}", b'{"speed": NaN, "angle": 0}'):
            self.assertEqual(self.request("/api/drive", body)[0], 400, body)
        good = b'{"speed": 40, "angle": 0}'
        self.assertEqual(self.request("/api/drive", good, "text/plain")[0], 415)
        self.assertEqual(self.car.calls, [])


if __name__ == "__main__":
    unittest.main()
