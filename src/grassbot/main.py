"""
GrassBot entry point.

Run on the Raspberry Pi 5 with:
    python -m grassbot.main

This starts, in order:
  1. RobotController  (hardware + vision + navigation control loop)
  2. HTTP API server   (browser control_app.html + REST for Flutter)
  3. MQTT client        (telemetry + commands for the Flutter app)

The robot starts in STOPPED mode and waits for a START command from
either interface before it moves or engages the blade — this is the
"System Initialization" behaviour described in Section 2.2.8 of the
report: all modules initialize first, and only a successful init
followed by an explicit user command puts the robot into motion.
"""
from __future__ import annotations

import signal
import sys
import threading

from grassbot.config import load_config
from grassbot.utils.logger import get_logger
from grassbot.control.robot_controller import RobotController
from grassbot.iot.api_server import run_api_server
from grassbot.iot.mqtt_client import MqttClient

log = get_logger("main")


def main():
    config = load_config()
    log.info("=" * 60)
    log.info(f"  {config['system']['name']} — starting up")
    log.info("=" * 60)

    controller = RobotController(config)

    mqtt_client = None
    if config["iot"]["mqtt"]["enabled"]:
        mqtt_client = MqttClient(config["iot"]["mqtt"], controller).start()

    control_thread = threading.Thread(target=controller.run_forever, daemon=True)
    control_thread.start()

    def _shutdown(*_):
        log.info("Shutdown signal received...")
        if mqtt_client:
            mqtt_client.stop()
        controller.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    if config["iot"]["http"]["enabled"]:
        run_api_server(controller, config["iot"]["http"])  # blocks main thread
    else:
        control_thread.join()


if __name__ == "__main__":
    main()
