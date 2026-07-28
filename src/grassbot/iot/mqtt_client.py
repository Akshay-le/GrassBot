"""
MQTT-based IoT monitoring and control (Section 2.2.5 / 1.3 of the
report). This is the primary integration point for the Flutter
mobile app: the app subscribes to `<prefix>/status` for live
telemetry and publishes to `<prefix>/cmd` to control the robot.

Topic layout (default prefix "grassbot"):
    grassbot/status          <- JSON snapshot, published every
                                 publish_interval_seconds
    grassbot/video/available <- "1" while the HTTP MJPEG stream is up
    grassbot/cmd             -> JSON commands, see `_on_message()`

Command payload examples (publish these from the Flutter app):
    {"cmd": "START"}
    {"cmd": "STOP"}
    {"cmd": "MANUAL"}
    {"cmd": "MOVE", "direction": "FORWARD"}
    {"cmd": "BLADE", "on": true}
    {"cmd": "CLEAR_ALERTS"}
"""
from __future__ import annotations

import json
import threading
import time

from grassbot.utils.logger import get_logger

log = get_logger("iot.mqtt")

try:
    import paho.mqtt.client as mqtt
    _MQTT_AVAILABLE = True
except Exception as exc:  # pragma: no cover
    _MQTT_AVAILABLE = False
    log.warning(f"paho-mqtt not available ({exc}); MQTT integration disabled.")


class MqttClient:
    def __init__(self, mqtt_cfg: dict, controller):
        self.cfg = mqtt_cfg
        self.controller = controller
        self.prefix = mqtt_cfg["topic_prefix"]
        self._stop_event = threading.Event()
        self._client = None

        if not _MQTT_AVAILABLE or not mqtt_cfg.get("enabled", True):
            self._enabled = False
            return
        self._enabled = True

        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=mqtt_cfg["client_id"]
        )
        if mqtt_cfg.get("username"):
            self._client.username_pw_set(mqtt_cfg["username"], mqtt_cfg.get("password", ""))
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message

    # ------------------------------------------------------------------
    def start(self):
        if not self._enabled:
            log.info("MQTT disabled — skipping.")
            return self
        try:
            self._client.connect(self.cfg["broker_host"], self.cfg["broker_port"], keepalive=30)
        except Exception as exc:
            log.error(f"Could not connect to MQTT broker: {exc}")
            self._enabled = False
            return self
        self._client.loop_start()
        threading.Thread(target=self._publish_loop, daemon=True).start()
        log.info(f"MQTT connected -> {self.cfg['broker_host']}:{self.cfg['broker_port']}")
        return self

    def stop(self):
        self._stop_event.set()
        if self._enabled and self._client:
            self._client.loop_stop()
            self._client.disconnect()

    # ------------------------------------------------------------------
    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        log.info(f"MQTT on_connect: {reason_code}")
        client.subscribe(f"{self.prefix}/cmd")

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode())
        except Exception:
            log.warning(f"Ignoring malformed MQTT payload on {msg.topic}")
            return

        cmd = str(payload.get("cmd", "")).upper()
        log.info(f"MQTT cmd received: {cmd} {payload}")

        if cmd == "START":
            self.controller.start_auto()
        elif cmd == "STOP":
            self.controller.stop()
        elif cmd == "MANUAL":
            self.controller.set_manual()
        elif cmd == "MOVE":
            self.controller.manual_move(payload.get("direction", "STOP"))
        elif cmd == "SET_SPEED":
            self.controller.set_speed(int(payload.get("value", 65)))
        elif cmd == "BLADE":
            self.controller.manual_blade(bool(payload.get("on", False)))
        elif cmd == "CLEAR_ALERTS":
            self.controller.clear_alerts()
        elif cmd == "ESTOP":
            self.controller.emergency_stop()
        else:
            log.warning(f"Unknown MQTT command: {cmd}")

    # ------------------------------------------------------------------
    def _publish_loop(self):
        interval = self.cfg.get("publish_interval_seconds", 1.0)
        while not self._stop_event.is_set():
            try:
                snapshot = self.controller.snapshot()
                self._client.publish(f"{self.prefix}/status", json.dumps(snapshot), qos=0)
            except Exception as exc:
                log.error(f"MQTT publish failed: {exc}")
            time.sleep(interval)
