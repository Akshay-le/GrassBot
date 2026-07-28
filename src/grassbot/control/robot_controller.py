"""
System Initialization and Control Logic (Section 2.2.8 of the
report). This is the central orchestrator: it owns the control loop
that ties together vision, ultrasonic safety, the zig-zag planner,
motor/blade hardware, and battery monitoring, and exposes a single
`RobotState` snapshot that the IoT layer (HTTP + MQTT) reads from
and writes commands into.

Operating modes
----------------
AUTO     - autonomous zig-zag mowing with obstacle avoidance (default)
MANUAL   - direct remote control (Flutter app / web app drives it)
STOPPED  - all motors and blade off, awaiting a command
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime

from grassbot.utils.logger import get_logger
from grassbot.hardware.motor_controller import MotorController
from grassbot.hardware.blade_controller import BladeController
from grassbot.hardware.ultrasonic_sensor import UltrasonicSensor
from grassbot.hardware.power_monitor import PowerMonitor
from grassbot.hardware.emergency_stop import EmergencyStop
from grassbot.vision.detector import VisionDetector
from grassbot.navigation.zigzag_planner import ZigZagPlanner

log = get_logger("control.robot")


@dataclass
class RobotState:
    mode: str = "STOPPED"                 # AUTO | MANUAL | STOPPED
    direction: str = "STOPPED"
    blade_on: bool = False
    grass_ratio: float = 0.0
    grass_detected: bool = False
    obstacle: str | None = None
    obstacle_conf: float = 0.0
    obstacle_distance_cm: float = 999.0
    nav_state: str = "IDLE"
    row_index: int = 0
    total_rows: int = 0
    progress_percent: float = 0.0
    battery_voltage: float = 0.0
    battery_percent: int = 0
    charging: bool = False
    low_battery: bool = False
    fps: int = 0
    estop: bool = False
    connected: bool = True
    alerts: list = field(default_factory=list)
    detections: list = field(default_factory=list)
    last_alert: str | None = None
    alert_time: str | None = None
    last_update: str = ""


class RobotController:
    def __init__(self, config: dict):
        self.config = config
        self.state = RobotState()
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._manual_direction = "STOPPED"

        gpio_cfg = config["gpio"]
        self.motors = MotorController(gpio_cfg, config["motion"])
        self.blade = BladeController(gpio_cfg["blade_relay"])
        self.ultrasonic = UltrasonicSensor(
            gpio_cfg["ultrasonic_front"]["trigger"], gpio_cfg["ultrasonic_front"]["echo"]
        )
        self.power = PowerMonitor(config["power"])
        self.estop = EmergencyStop(gpio_cfg["emergency_stop_button"], on_trigger=self.emergency_stop)
        self.vision = VisionDetector(config["vision"])
        self.planner = ZigZagPlanner(config["navigation"])

        self.motion_cfg = config["motion"]
        self.safety_cfg = config["safety"]
        self._last_tick = time.time()

    # ------------------------------------------------------------------
    # Public command API — called by the HTTP / MQTT layers
    # ------------------------------------------------------------------
    def start_auto(self):
        with self._lock:
            self.state.mode = "AUTO"
        self.planner.start()
        log.info("Mode -> AUTO (autonomous zig-zag mowing)")

    def stop(self):
        with self._lock:
            self.state.mode = "STOPPED"
            self.state.direction = "STOPPED"
            self.state.blade_on = False
        self.planner.stop()
        self.motors.stop()
        self.blade.off()
        log.info("Mode -> STOPPED")

    def set_manual(self):
        with self._lock:
            self.state.mode = "MANUAL"
        self.planner.stop()
        self.motors.stop()
        log.info("Mode -> MANUAL")

    def manual_move(self, direction: str):
        if self.state.mode != "MANUAL":
            log.warning(f"Ignoring manual move '{direction}' — not in MANUAL mode")
            return
        self._manual_direction = direction.upper()

    def set_speed(self, percent: int):
        """Adjust manual-mode drive speed (0-100%) from the web/Flutter UI."""
        speed = max(0.1, min(1.0, percent / 100.0))
        self.motion_cfg["cruise_speed"] = speed
        self.motion_cfg["turn_speed"] = speed
        self.motion_cfg["reverse_speed"] = speed
        log.info(f"Manual speed set to {percent}%")

    def manual_blade(self, on: bool):
        if on:
            self.blade.on()
        else:
            self.blade.off()

    def emergency_stop(self):
        self.motors.stop()
        self.blade.off()
        self.planner.stop()
        with self._lock:
            self.state.mode = "STOPPED"
            self.state.direction = "STOPPED"
            self.state.blade_on = False
            self._push_alert("EMERGENCY STOP triggered — all motors halted.", "danger")
        log.warning("EMERGENCY STOP executed")

    def clear_alerts(self):
        with self._lock:
            self.state.alerts = []
            self.state.obstacle = None

    # ------------------------------------------------------------------
    def snapshot(self) -> dict:
        with self._lock:
            s = self.state
            return {
                "mode": s.mode, "direction": s.direction, "blade_on": s.blade_on,
                "grass_ratio": s.grass_ratio, "grass_detected": s.grass_detected,
                "obstacle": s.obstacle, "obstacle_conf": round(s.obstacle_conf, 2),
                "obstacle_distance_cm": s.obstacle_distance_cm,
                "nav_state": s.nav_state, "row_index": s.row_index,
                "total_rows": s.total_rows, "progress_percent": s.progress_percent,
                "battery_voltage": s.battery_voltage, "battery_percent": s.battery_percent,
                "charging": s.charging, "low_battery": s.low_battery,
                "fps": s.fps, "estop": s.estop, "connected": s.connected,
                "alerts": list(s.alerts[:10]), "detections": list(s.detections[:10]),
                "last_alert": s.last_alert, "alert_time": s.alert_time,
                "last_update": s.last_update,
            }

    def latest_frame_jpg(self):
        return self.vision.latest().frame_jpg

    # ------------------------------------------------------------------
    # Main control loop
    # ------------------------------------------------------------------
    def run_forever(self):
        self.vision.start()
        log.info("Robot controller running. Waiting for START command (AUTO mode)...")
        interval = 1.0 / self.config["system"]["loop_hz"]

        while not self._stop_event.is_set():
            tick_start = time.time()
            self._tick()
            elapsed = time.time() - tick_start
            time.sleep(max(0.0, interval - elapsed))

    def shutdown(self):
        self._stop_event.set()
        self.motors.stop()
        self.blade.off()
        self.vision.stop()
        self.motors.close()
        self.blade.close()
        self.ultrasonic.close()
        log.info("Controller shut down cleanly.")

    # ------------------------------------------------------------------
    def _tick(self):
        now = time.time()
        dt = now - self._last_tick
        self._last_tick = now

        vision_result = self.vision.latest()
        distance_cm = self.ultrasonic.distance_cm()
        power = self.power.sample()

        obstacle_vision = vision_result.obstacle_class is not None
        obstacle_ultrasonic = distance_cm <= self.motion_cfg["obstacle_stop_distance_cm"]
        obstacle_present = obstacle_vision or obstacle_ultrasonic

        with self._lock:
            mode = self.state.mode

        # ---- Safety: e-stop / critical battery override everything ----
        if self.estop.is_pressed() or power["critical_battery"]:
            self.motors.stop()
            self.blade.off()
            with self._lock:
                self.state.mode = "STOPPED"
                self.state.direction = "STOPPED"
                self.state.blade_on = False
                if power["critical_battery"]:
                    self._push_alert("Battery critical — robot shut down for safety.", "danger")
            self._sync_power_and_return(power, distance_cm, vision_result)
            return

        if mode == "AUTO":
            nav_cmd = self.planner.update(dt, obstacle_present, vision_result.grass_detected)
            self._apply_motion(nav_cmd.motion)
            self._apply_blade(nav_cmd.blade_on)
            with self._lock:
                self.state.nav_state = nav_cmd.state
                self.state.row_index = nav_cmd.row_index
                self.state.total_rows = nav_cmd.total_rows
                self.state.progress_percent = nav_cmd.progress_percent

        elif mode == "MANUAL":
            if obstacle_present and self._manual_direction == "FORWARD":
                self._apply_motion("STOP")
                with self._lock:
                    self._push_alert("Obstacle ahead — forward motion blocked in MANUAL mode.", "warning")
            else:
                self._apply_motion(self._manual_direction)

        else:  # STOPPED
            self._apply_motion("STOP")
            self._apply_blade(False)

        if obstacle_vision:
            with self._lock:
                self._push_alert(
                    f"{vision_result.obstacle_class.upper()} detected "
                    f"({vision_result.obstacle_conf * 100:.0f}%) — avoiding.",
                    "danger",
                )

        self._sync_power_and_return(power, distance_cm, vision_result)

    # ------------------------------------------------------------------
    def _apply_motion(self, motion: str):
        actions = {
            "FORWARD": self.motors.forward,
            "REVERSE": self.motors.reverse,
            "LEFT": self.motors.turn_left,
            "RIGHT": self.motors.turn_right,
            "STOP": self.motors.stop,
        }
        actions.get(motion, self.motors.stop)()
        with self._lock:
            self.state.direction = motion

    def _apply_blade(self, on: bool):
        if on:
            self.blade.on()
        else:
            self.blade.off()
        with self._lock:
            self.state.blade_on = on

    def _sync_power_and_return(self, power: dict, distance_cm: float, vision_result):
        with self._lock:
            self.state.battery_voltage = power["battery_voltage"]
            self.state.battery_percent = power["battery_percent"]
            self.state.charging = power["charging"]
            self.state.low_battery = power["low_battery"]
            self.state.obstacle_distance_cm = distance_cm
            self.state.obstacle = vision_result.obstacle_class
            self.state.obstacle_conf = vision_result.obstacle_conf
            self.state.grass_ratio = vision_result.grass_ratio
            self.state.grass_detected = vision_result.grass_detected
            self.state.fps = vision_result.fps
            self.state.detections = vision_result.detections
            self.state.estop = self.estop.is_pressed()
            self.state.last_update = datetime.now().strftime("%H:%M:%S")

    def _push_alert(self, message: str, level: str):
        """Caller must already hold self._lock."""
        if self.state.alerts and self.state.alerts[0]["message"] == message:
            return
        ts = datetime.now().strftime("%H:%M:%S")
        self.state.alerts.insert(0, {"type": level, "message": message, "time": ts})
        self.state.alerts = self.state.alerts[:30]
        self.state.last_alert = message
        self.state.alert_time = ts
        log.info(f"[ALERT/{level}] {message}")
