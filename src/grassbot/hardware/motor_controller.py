"""
Drivetrain motor control — two DC geared motors through an L298N
dual H-bridge driver (Section 2.5.2 / 2.5.3 of the project report).

Implements differential steering:
    forward / reverse / turn_left / turn_right / stop
with PWM speed control (0.0 - 1.0).

Falls back to a console-logging "simulation" driver automatically
when gpiozero/lgpio isn't available (e.g. developing on a laptop),
so the rest of the stack can be exercised without real hardware.
"""
from __future__ import annotations

from grassbot.utils.logger import get_logger

log = get_logger("hardware.motor")

try:
    from gpiozero import Motor
    _HARDWARE_AVAILABLE = True
except Exception as exc:  # pragma: no cover - only hit off-Pi
    _HARDWARE_AVAILABLE = False
    log.warning(f"gpiozero/lgpio not available ({exc}); running motors in SIMULATION mode.")


class MotorController:
    def __init__(self, gpio_cfg: dict, motion_cfg: dict):
        self.motion_cfg = motion_cfg
        self._sim = not _HARDWARE_AVAILABLE
        self._current = "STOPPED"

        left = gpio_cfg["motor_left"]
        right = gpio_cfg["motor_right"]

        if not self._sim:
            self.left = Motor(
                forward=left["in1"], backward=left["in2"], pwm=True, enable=left["enable_pwm"]
            )
            self.right = Motor(
                forward=right["in1"], backward=right["in2"], pwm=True, enable=right["enable_pwm"]
            )
        else:
            self.left = None
            self.right = None

    # ---------------------------------------------------------------
    def _drive(self, left_speed: float, right_speed: float, label: str):
        self._current = label
        if self._sim:
            log.debug(f"[SIM] drive L={left_speed:+.2f} R={right_speed:+.2f} ({label})")
            return

        def apply(motor, speed):
            speed = max(-1.0, min(1.0, speed))
            if speed > 0:
                motor.forward(speed)
            elif speed < 0:
                motor.backward(abs(speed))
            else:
                motor.stop()

        apply(self.left, left_speed)
        apply(self.right, right_speed)

    # ---------------------------------------------------------------
    def forward(self, speed: float | None = None):
        s = speed if speed is not None else self.motion_cfg["cruise_speed"]
        self._drive(s, s, "FORWARD")

    def reverse(self, speed: float | None = None):
        s = speed if speed is not None else self.motion_cfg["reverse_speed"]
        self._drive(-s, -s, "REVERSE")

    def turn_left(self, speed: float | None = None):
        s = speed if speed is not None else self.motion_cfg["turn_speed"]
        self._drive(-s, s, "LEFT")

    def turn_right(self, speed: float | None = None):
        s = speed if speed is not None else self.motion_cfg["turn_speed"]
        self._drive(s, -s, "RIGHT")

    def stop(self):
        self._drive(0.0, 0.0, "STOPPED")

    @property
    def current_direction(self) -> str:
        return self._current

    def close(self):
        self.stop()
        if not self._sim:
            self.left.close()
            self.right.close()
