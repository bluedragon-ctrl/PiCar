import json
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

from picar import diagnostics, gpio, hat, sensors
from picar.camera import Camera
from picar.car import Controller
from picar.hatcar import HatCar
from picar.microphone import CHUNK, Microphone
from picar.mount import CameraMount
from picar.server import make_server
from picar.speech import Busy, Speech


class FakeCar:
    name = "fake"

    def __init__(self):
        self.calls = []

    def drive(self, speed, angle):
        self.calls.append((speed, angle))

    def steer(self, angle):
        self.calls.append(("steer", angle))

    def stop(self, angle=0):
        self.calls.append(("stop", angle) if angle else "stop")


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


    def test_kept_steering_returns_after_driving(self):
        self.controller.steer(90)
        self.controller.drive(50, -30)
        self.controller.stop()
        self.assertEqual(self.car.calls, [("steer", 30), (50, -30), ("stop", 30)])
        self.assertEqual(self.controller.status()["angle"], 30)
        self.controller.close()
        self.assertEqual(self.car.calls[-1], "stop")

    def test_steering_while_driving_waits_for_the_next_command(self):
        self.controller.drive(50, 0)
        self.controller.steer(10)
        time.sleep(0.5)
        self.assertEqual(self.car.calls, [(50, 0), ("stop", 10)])

    def test_failed_steering_is_not_kept(self):
        with mock.patch.object(self.car, "steer", side_effect=OSError):
            with self.assertRaises(OSError):
                self.controller.steer(10)
        self.assertEqual(self.controller.status()["kept_angle"], 0)

    def test_failed_stop_is_repeated(self):
        self.controller.drive(50, 0)
        answers = [OSError, OSError, None]
        with mock.patch.object(self.car, "stop", side_effect=answers) as stop:
            with mock.patch("builtins.print"):
                with self.assertRaises(OSError):
                    self.controller.stop()
                time.sleep(0.15)  # less than the timeout
        self.assertEqual(stop.call_count, 3)
        self.assertEqual(self.controller.status()["speed"], 0)

    def test_close_repeats_a_failed_stop(self):
        with mock.patch.object(self.car, "stop", side_effect=[OSError, None]) as stop:
            with mock.patch("builtins.print"):
                self.controller.close()
        self.assertEqual(stop.call_count, 2)

    def test_old_command_is_sent_again_after_a_failed_one(self):
        self.controller.drive(30, 0)
        with mock.patch.object(self.car, "drive", side_effect=OSError):
            with self.assertRaises(OSError):
                self.controller.drive(50, 0)
        self.controller.drive(30, 0)
        self.assertEqual(self.car.calls, [(30, 0), (30, 0)])


class HatCarTest(unittest.TestCase):
    LEFT, RIGHT, STEERING = 0x2D, 0x2C, 0x22  # registers of P13, P12, P2

    def setUp(self):
        self.sent = []  # everything in order: (register or GPIO pin, value)
        for target, name, effect in (
            (hat, "exchange", lambda d: self.sent.append((d[0], d[1] << 8 | d[2]))),
            (gpio, "open_pin", lambda pin, flags: f"D{pin}"),
            (gpio, "put", lambda pin, high: self.sent.append((pin, high))),
        ):
            patch = mock.patch.object(target, name, side_effect=effect)
            setattr(self, name, patch.start())
            self.addCleanup(patch.stop)

    def test_start_turns_the_motors_off_and_moves_nothing(self):
        HatCar()
        self.assertEqual(self.sent, [(self.LEFT, 0), (self.RIGHT, 0)])

    def test_starts_without_the_hat(self):
        self.exchange.side_effect = OSError
        with mock.patch("builtins.print"):
            HatCar()

    def test_forward_and_backward(self):
        car = HatCar()
        for speed, left, right in ((30, False, True), (-30, True, False)):
            self.sent.clear()
            car.drive(speed, 0)
            # Off, timer, direction, and only then power: 65 % of 4095.
            self.assertEqual(
                self.sent[:8],
                [(self.LEFT, 0), (self.RIGHT, 0), (0x43, 9), (0x47, 4095)]
                + [("D23", left), ("D24", right)]
                + [(self.LEFT, 2661), (self.RIGHT, 2661)],
            )

    def test_steering_while_driving_does_not_cut_the_power(self):
        car = HatCar()
        car.drive(30, 0)
        self.sent.clear()
        car.drive(30, 30)
        self.assertEqual(self.sent[:2], [(self.LEFT, 2661), (self.RIGHT, 2661)])

    def test_steering_limits(self):
        car = HatCar()
        for angle, pulse in ((-30, 238), (0, 307), (30, 375)):
            car.drive(0, angle)
            self.assertEqual(self.sent[-1], (self.STEERING, pulse))

    def test_stop_cuts_power_first_and_then_centers(self):
        car = HatCar()
        car.drive(100, 30)
        self.sent.clear()
        car.stop()
        self.assertEqual(self.sent[:2], [(self.LEFT, 0), (self.RIGHT, 0)])
        self.assertEqual(self.sent[-1], (self.STEERING, 307))

    def test_keeps_the_steering_without_the_motors(self):
        car = HatCar()
        self.sent.clear()
        car.steer(30)
        self.assertEqual([r for r, _ in self.sent], [0x40, 0x44, self.STEERING])
        car.stop(30)
        self.assertEqual(self.sent[-1], (self.STEERING, 375))

    def test_stop_reaches_the_second_motor_if_the_first_fails(self):
        car = HatCar()
        self.exchange.reset_mock()
        self.exchange.side_effect = [OSError, None]
        with self.assertRaises(OSError):
            car.stop()
        self.assertEqual(self.exchange.call_args.args[0], [self.RIGHT, 0, 0])

    def test_steering_only_never_powers_the_motors(self):
        car = HatCar(motors=False)
        car.drive(100, 30)
        car.drive(-100, -30)
        car.stop()
        self.open_pin.assert_not_called()
        powers = {v for r, v in self.sent if r in (self.LEFT, self.RIGHT)}
        self.assertEqual(powers, {0})


class CameraMountTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        patch = mock.patch.object(hat, "exchange", side_effect=self.sent.append)
        self.exchange = patch.start()
        self.addCleanup(patch.stop)
        self.mount = CameraMount()

    def pulses(self):
        return {reg: high << 8 | low for reg, high, low in self.sent}

    def test_sends_nothing_before_the_first_look(self):
        self.assertEqual(self.sent, [])
        self.assertEqual(self.mount.status(), {"pan": None, "tilt": None})

    def test_center(self):
        self.mount.look(0, 0)
        # 1.5 ms of 20 ms, and only the registers of P0, P1 and their timer
        self.assertEqual(self.pulses(), {0x40: 351, 0x44: 4095, 0x20: 307, 0x21: 307})

    def test_limits(self):
        self.mount.look(500, -500)
        self.assertEqual(self.mount.status(), {"pan": 90, "tilt": -35})
        self.assertEqual(self.pulses()[0x20], 102)  # 0.5 ms
        self.assertEqual(self.pulses()[0x21], 386)  # 1.89 ms

    def test_rejects_nan(self):
        with self.assertRaises(ValueError):
            self.mount.look(0, float("nan"))
        self.assertEqual(self.sent, [])

    def test_sets_the_timer_again_after_an_error(self):
        self.mount.look(0, 0)
        self.exchange.side_effect = OSError
        with self.assertRaises(OSError):
            self.mount.look(10, 0)
        self.assertEqual(self.mount.status(), {"pan": 0, "tilt": 0})
        self.sent.clear()
        self.exchange.side_effect = self.sent.append
        self.mount.look(10, 0)
        self.assertEqual(self.pulses()[0x44], 4095)


class DiagnosticsTest(unittest.TestCase):
    def test_battery(self):
        with mock.patch.object(hat, "exchange", return_value=b"\x0c\x45"):
            self.assertEqual(diagnostics._battery_volts(), 7.59)

    def test_missing_reading_is_none_and_values_are_shared(self):
        broken = mock.Mock(side_effect=FileNotFoundError)
        with mock.patch.dict(
            diagnostics.READINGS, {"a": broken, "b": lambda: 1}, clear=True
        ):
            readings = diagnostics.Diagnostics(max_age=60)
            self.assertEqual(readings.read(), {"a": None, "b": 1})
            readings.read()
        broken.assert_called_once()

    def test_power_flags(self):
        for flags, active in (
            ("0x0", set()),
            ("0x1", {"undervoltage"}),
            ("0x50000", {"undervoltage_since_boot", "slowed_since_boot"}),
        ):
            with mock.patch.object(diagnostics, "_vcgencmd", return_value=flags):
                power = diagnostics._power()
            self.assertEqual({name for name, on in power.items() if on}, active)


class SensorsTest(unittest.TestCase):
    def test_request_has_the_size_that_linux_expects(self):
        self.assertEqual(gpio.REQUEST.size, 592)
        self.assertEqual(sensors.EVENT.size, 48)

    def test_distance(self):
        for seconds, cm in ((0.002, 34.3), (0.038, None), (None, None)):
            with mock.patch.object(sensors, "_echo_seconds", return_value=seconds):
                self.assertEqual(sensors._distance(), {"cm": cm})

    def test_grayscale_reads_a0_to_a2(self):
        with mock.patch.object(hat, "exchange", return_value=b"\x01\x02") as exchange:
            self.assertEqual(sensors._grayscale(), [258] * 3)
        registers = [call.args[0][0] for call in exchange.call_args_list]
        self.assertEqual(registers, [0x17, 0x16, 0x15])

    def test_one_broken_sensor_does_not_hide_the_other(self):
        with mock.patch.object(sensors, "_echo_seconds", side_effect=OSError) as ping:
            with mock.patch.object(hat, "exchange", return_value=b"\x00\x05"):
                shared = sensors.Sensors(max_age=60)
                readings = shared.read()
                self.assertIsNone(readings["distance"])
                self.assertEqual(readings["grayscale"], [5, 5, 5])
                shared.read()
        ping.assert_called_once()

    def test_ground_history(self):
        numbers = iter(range(1000))
        with mock.patch.object(sensors, "_grayscale", side_effect=lambda: next(numbers)):
            ground = sensors.GroundHistory(step=0.02, seconds=0.1, idle=0.3)
            self.assertEqual(ground.read(), [0])
            time.sleep(0.2)
            rows = ground.read()
            self.assertEqual(rows, list(range(rows[0], rows[0] - 5, -1)))
            deadline = time.monotonic() + 5
            while ground._thread is not None and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertIsNone(ground._thread)
            self.assertEqual(len(ground.read()), 1)  # starts again, without old rows

    def test_ground_history_keeps_failed_readings_as_gaps(self):
        with mock.patch.object(sensors, "_grayscale", side_effect=OSError):
            self.assertEqual(sensors.GroundHistory().read(), [None])


# Sends numbered fake pictures, like rpicam-vid does.
FAKE_CAMERA = '''
import sys, time
for n in range(1000):
    sys.stdout.buffer.write(b"\\xff\\xd8%d\\xff\\xd9" % n)
    sys.stdout.flush()
    time.sleep(0.02)
'''


class CameraTest(unittest.TestCase):
    def camera(self, code, **options):
        camera = Camera([sys.executable, "-c", code], **options)
        self.addCleanup(self.wait_until_stopped, camera)
        self.addCleanup(camera.close)
        return camera

    def wait_until_stopped(self, camera):
        deadline = time.monotonic() + 5
        while camera._process is not None and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIsNone(camera._process)

    def test_gives_new_whole_pictures(self):
        camera = self.camera(FAKE_CAMERA)
        first, second = camera.picture(), camera.picture()
        self.assertNotEqual(first, second)
        for picture in (first, second):
            self.assertRegex(picture, rb"^\xff\xd8\d+\xff\xd9$")

    def test_stops_when_nobody_watches_and_starts_again(self):
        camera = self.camera(FAKE_CAMERA, idle=0.2)
        self.assertIsNotNone(camera.picture())
        self.wait_until_stopped(camera)
        self.assertIsNotNone(camera.picture())

    def test_no_picture_when_the_camera_fails(self):
        self.assertIsNone(Camera(["no-such-program"]).picture())
        self.assertIsNone(self.camera("").picture())
        stuck = self.camera("import time; time.sleep(60)")
        self.assertIsNone(stuck.picture(timeout=0.2))
        self.wait_until_stopped(stuck)

    def test_does_not_start_after_close(self):
        camera = self.camera(FAKE_CAMERA)
        camera.close()
        self.assertIsNone(camera.picture())


FAKE_MICROPHONE = f"""
import sys, time
for number in range(1000):
    sys.stdout.buffer.write(bytes([number % 256]) * {CHUNK})
    sys.stdout.buffer.flush()
    time.sleep(0.01)
"""


class MicrophoneTest(unittest.TestCase):
    def microphone(self, code=FAKE_MICROPHONE, **options):
        microphone = Microphone([sys.executable, "-c", code], **options)
        self.addCleanup(microphone.close)
        return microphone

    def record(self, microphone, count):
        """Listen to `count` pieces, then leave like a lost connection."""
        pieces = []

        def send(sound):
            pieces.append(sound)
            if len(pieces) == count:
                raise BrokenPipeError

        with self.assertRaises(BrokenPipeError):
            microphone.listen(send)
        return b"".join(pieces)

    def test_gives_whole_sound_in_order_and_stops(self):
        microphone = self.microphone()
        for _ in range(2):  # it can start again
            sound = self.record(microphone, 5)
            self.assertFalse(microphone.on)
            chunks = [sound[i:i + CHUNK] for i in range(0, len(sound), CHUNK)]
            first = chunks[0][0]
            expected = [bytes([first + i]) * CHUNK for i in range(len(chunks))]
            self.assertEqual(chunks, expected)

    def test_listeners_share_one_recording(self):
        microphone = self.microphone()
        popen = subprocess.Popen
        with mock.patch.object(subprocess, "Popen", side_effect=popen) as start:
            def send(sound):
                if not inner:
                    inner.append(self.record(microphone, 3))
                    self.assertTrue(microphone.on)  # the other one still listens
                    raise BrokenPipeError

            inner = []
            with self.assertRaises(BrokenPipeError):
                microphone.listen(send)
        self.assertEqual(start.call_count, 1)
        self.assertFalse(microphone.on)

    def test_slow_listener_skips_old_sound(self):
        sizes = []

        def send(sound):
            sizes.append(len(sound))
            if len(sizes) == 2:
                raise BrokenPipeError
            time.sleep(0.5)

        with self.assertRaises(BrokenPipeError):
            self.microphone().listen(send)
        self.assertEqual(sizes[1], 8 * CHUNK)

    def test_error_when_the_microphone_fails(self):
        silent = self.microphone("import time; time.sleep(60)", timeout=0.2)
        for broken in (Microphone(["no-such-program"]), self.microphone(""), silent):
            with self.assertRaises(OSError):
                broken.listen(self.fail)
            self.assertFalse(broken.on)

    def test_close_ends_listening_and_refuses_new(self):
        microphone = self.microphone()
        for _ in range(2):
            with self.assertRaises(OSError):
                microphone.listen(lambda sound: microphone.close())
        self.assertFalse(microphone.on)


class SpeechTest(unittest.TestCase):
    def setUp(self):
        self.speech = Speech()
        self.addCleanup(self.speech.close)
        self.amplifier = []
        patch = mock.patch.object(self.speech, "_amplifier", self.amplifier.append)
        patch.start()
        self.addCleanup(patch.stop)

    def test_speaks_one_line_with_the_right_voice(self):
        with mock.patch.object(self.speech, "_run") as run:
            self.speech.say(" Dobrý\nden ", "cs")
        (piper, line), player = run.call_args_list[0].args, run.call_args_list[1].args[0]
        self.assertIn("cs_CZ", piper[2])
        self.assertEqual(line, "Dobrý den\n")
        self.assertEqual(player, ["pw-play", piper[-1]])
        self.assertEqual(self.amplifier, [True, False])

    def test_rejects_bad_input(self):
        with mock.patch.object(self.speech, "_run") as run:
            for text in ("", "  ", "a" * 301, None, 5):
                with self.assertRaises(ValueError):
                    self.speech.say(text, "en")
            with self.assertRaises(KeyError):
                self.speech.say("Hallo", "de")
        run.assert_not_called()

    def test_amplifier_goes_off_when_playing_fails(self):
        with mock.patch.object(self.speech, "_run", side_effect=[None, OSError]):
            with self.assertRaises(OSError):
                self.speech.say("Hello", "en")
        self.assertEqual(self.amplifier, [True, False])

    def test_failed_and_slow_programs(self):
        for code in ("import sys; sys.exit(1)", "import time; time.sleep(60)"):
            with self.assertRaises(OSError):
                self.speech._run([sys.executable, "-c", code], timeout=1)

    def test_close_stops_the_sound_and_refuses_new_text(self):
        sleep = [sys.executable, "-c", "import time; time.sleep(60)"]
        popen, started = subprocess.Popen, threading.Event()
        errors = []

        def fake(command, **options):
            if command[0] == "pw-play":
                started.set()
                return popen(sleep, **options)
            return popen([sys.executable, "-c", ""], **options)

        def say():
            try:
                self.speech.say("Hello", "en")
            except OSError as error:
                errors.append(error)

        with mock.patch.object(subprocess, "Popen", fake):
            thread = threading.Thread(target=say)
            thread.start()
            self.assertTrue(started.wait(5))
            with self.assertRaises(Busy):
                self.speech.say("Hello", "en")
            self.speech.close()
            self.assertEqual(self.amplifier, [True, False])
            thread.join(5)
            with self.assertRaises(OSError):
                self.speech.say("Hello", "en")
        self.assertEqual(len(errors), 1)


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.car = FakeCar()
        controller = Controller(self.car, timeout=5)
        self.addCleanup(controller.close)
        self.camera = mock.Mock()
        self.speech = mock.Mock()
        self.microphone = mock.Mock(on=False)
        server = make_server(
            controller,
            self.camera,
            CameraMount(),
            self.speech,
            self.microphone,
            "127.0.0.1",
            0,
        )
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

    def test_diagnostics(self):
        code, body = self.request("/api/diagnostics")
        values = json.loads(body)
        self.assertEqual((code, set(values)), (200, set(diagnostics.READINGS)))
        self.assertGreater(values["disk"]["total_gb"], 0)
        self.assertEqual(self.car.calls, [])

    def test_sensors(self):
        with mock.patch.object(sensors, "_echo_seconds", return_value=0.002):
            with mock.patch.object(hat, "exchange", return_value=b"\x00\x05"):
                code, body = self.request("/api/sensors")
        row = [5, 5, 5]
        expected = {"distance": {"cm": 34.3}, "grayscale": row, "grayscale_history": [row]}
        self.assertEqual((code, json.loads(body)), (200, expected))

    def test_camera(self):
        self.camera.picture.return_value = b"jpeg"
        self.assertEqual(self.request("/api/camera"), (200, b"jpeg"))
        self.camera.picture.return_value = None
        self.assertEqual(self.request("/api/camera")[0], 503)

    def test_look(self):
        body = b'{"pan": 20, "tilt": -10}'
        with mock.patch.object(hat, "exchange"):
            code, answer = self.request("/api/look", body)
            self.assertEqual((code, json.loads(answer)["pan"]), (200, 20))
            self.assertEqual(self.request("/api/look", b'{"pan": 1}')[0], 400)
            self.assertEqual(self.request("/api/look", body, "text/plain")[0], 415)
        with mock.patch.object(hat, "exchange", side_effect=OSError):
            self.assertEqual(self.request("/api/look", body)[0], 503)
        self.assertEqual(self.car.calls, [])

    def test_say(self):
        body = '{"text": "Dobrý den", "language": "cs"}'.encode()
        self.assertEqual(self.request("/api/say", body)[0], 200)
        self.speech.say.assert_called_once_with("Dobrý den", "cs")
        self.assertEqual(self.request("/api/say", body, "text/plain")[0], 415)
        self.assertEqual(self.request("/api/say", b'{"text": "a"}')[0], 400)
        with mock.patch("builtins.print"):
            for error, code in ((ValueError, 400), (Busy, 409), (OSError, 503)):
                self.speech.say.side_effect = error
                self.assertEqual(self.request("/api/say", body)[0], code)
        self.assertEqual(self.car.calls, [])

    def test_listen(self):
        def listen(send):
            send(b"so")
            send(b"und")
            raise OSError

        self.microphone.listen.side_effect = listen
        self.assertEqual(self.request("/api/listen", b"{}"), (200, b"sound"))
        self.microphone.listen.side_effect = OSError
        with mock.patch("builtins.print"):
            self.assertEqual(self.request("/api/listen", b"{}")[0], 503)
        self.assertEqual(self.request("/api/listen", b"{}", "text/plain")[0], 415)
        self.assertEqual(self.request("/api/listen")[0], 404)  # not with GET
        self.microphone.on = True
        self.assertTrue(json.loads(self.request("/api/status")[1])["microphone"])

    def test_drive_and_stop(self):
        code, body = self.request("/api/drive", b'{"speed": 40, "angle": 10}')
        self.assertEqual((code, json.loads(body)["speed"]), (200, 40))
        self.assertEqual(self.request("/api/stop", b"{}")[0], 200)
        self.assertEqual(self.car.calls, [(40, 10), "stop"])

    def test_steer(self):
        code, body = self.request("/api/steer", b'{"angle": 20}')
        status = json.loads(body)
        self.assertEqual((code, status["angle"], status["kept_angle"]), (200, 20, 20))
        self.assertEqual(self.request("/api/steer", b"{}")[0], 400)
        self.assertEqual(self.request("/api/steer", b'{"angle": 1}', "text/plain")[0], 415)
        with mock.patch.object(self.car, "steer", side_effect=OSError):
            self.assertEqual(self.request("/api/steer", b'{"angle": 1}')[0], 503)
        self.assertEqual(self.car.calls, [("steer", 20)])

    def test_drive_and_stop_without_the_hat(self):
        with mock.patch.object(self.car, "drive", side_effect=OSError):
            code, _ = self.request("/api/drive", b'{"speed": 40, "angle": 0}')
            self.assertEqual(code, 503)
        with mock.patch.object(self.car, "stop", side_effect=OSError):
            with mock.patch("builtins.print"):
                self.assertEqual(self.request("/api/stop", b"{}")[0], 503)

    def test_bad_requests_do_not_move_the_car(self):
        for body in (b"", b"nope", b"[]", b"{}", b'{"speed": NaN, "angle": 0}'):
            self.assertEqual(self.request("/api/drive", body)[0], 400, body)
        good = b'{"speed": 40, "angle": 0}'
        self.assertEqual(self.request("/api/drive", good, "text/plain")[0], 415)
        self.assertEqual(self.car.calls, [])


if __name__ == "__main__":
    unittest.main()
