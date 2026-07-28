"""
Physical emergency-stop button (Section 2.2.7 Safety and Protection
Mechanisms). Active-low with internal pull-up: pressing the button
pulls the pin LOW.
"""
from __future__ import annotations

from grassbot.utils.logger import get_logger

log = get_logger("hardware.estop")

try:
    from gpiozero import Button
    _HARDWARE_AVAILABLE = True
except Exception as exc:  # pragma: no cover
    _HARDWARE_AVAILABLE = False
    log.warning(f"gpiozero not available ({exc}); e-stop button running in SIMULATION mode.")


class EmergencyStop:
    def __init__(self, pin: int, on_trigger=None):
        """on_trigger: optional callback invoked the moment the button is pressed."""
        self._sim = not _HARDWARE_AVAILABLE
        self._triggered = False

        if not self._sim:
            self.button = Button(pin, pull_up=True, bounce_time=0.05)
            if on_trigger:
                self.button.when_pressed = lambda: self._handle_trigger(on_trigger)
        else:
            self.button = None

    def _handle_trigger(self, cb):
        self._triggered = True
        log.warning("EMERGENCY STOP button pressed!")
        cb()

    def is_pressed(self) -> bool:
        if self._sim:
            return False
        return self.button.is_pressed

    def reset(self):
        self._triggered = False

    @property
    def triggered(self) -> bool:
        return self._triggered
