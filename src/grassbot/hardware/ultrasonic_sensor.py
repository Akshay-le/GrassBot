"""
HC-SR04 ultrasonic distance sensor (Section 2.5.4 of the report).
Acts as the low-level, always-on safety layer that backstops the
camera/YOLO obstacle detection — even if vision misses something,
the ultrasonic sensor will still trigger an emergency stop.
"""
from __future__ import annotations

from grassbot.utils.logger import get_logger

log = get_logger("hardware.ultrasonic")

try:
    from gpiozero import DistanceSensor
    _HARDWARE_AVAILABLE = True
except Exception as exc:  # pragma: no cover
    _HARDWARE_AVAILABLE = False
    log.warning(f"gpiozero not available ({exc}); ultrasonic sensor running in SIMULATION mode.")


class UltrasonicSensor:
    def __init__(self, trigger_pin: int, echo_pin: int, max_distance_m: float = 4.0):
        self._sim = not _HARDWARE_AVAILABLE
        if not self._sim:
            self.sensor = DistanceSensor(
                echo=echo_pin, trigger=trigger_pin, max_distance=max_distance_m
            )
        else:
            self.sensor = None

    def distance_cm(self) -> float:
        """Returns distance in cm. In simulation mode, returns a large
        'clear path' value so the rest of the system behaves normally
        during development off-hardware."""
        if self._sim:
            return 999.0
        return round(self.sensor.distance * 100, 1)

    def close(self):
        if not self._sim:
            self.sensor.close()
