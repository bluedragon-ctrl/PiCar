import argparse
import signal
import sys

from .camera import Camera
from .car import Controller, SimulatedCar
from .hatcar import HatCar
from .microphone import Microphone
from .mount import CameraMount
from .server import make_server
from .speech import Speech


CARS = {
    "simulated": SimulatedCar,
    "steering": lambda: HatCar(motors=False),
    "real": HatCar,
}


def main():
    parser = argparse.ArgumentParser(prog="picar")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--car",
        choices=CARS,
        default="simulated",
        help="steering: real steering, the motors stay off. real: the car drives!",
    )
    args = parser.parse_args()

    # systemd stops the service with SIGTERM: leave through `finally` below.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    controller = Controller(CARS[args.car]())
    camera = Camera()
    speech = Speech()
    microphone = Microphone()
    try:
        server = make_server(
            controller, camera, CameraMount(), speech, microphone, args.host, args.port
        )
        print(f"PiCar ({controller.car.name}) on http://{args.host}:{args.port}")
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        controller.close()
        camera.close()
        microphone.close()
        speech.close()


if __name__ == "__main__":
    main()
