"""
Cutting-blade motor control through a relay module (Section 2.5.5 /
2.5.10 of the report). The relay isolates the high-current blade
motor from the Pi's low-power GPIO output.
"""
from __future__ import annotations

from grassbot.utils.logger import get_logger

log = get_logger("hardware.blade")

try:
    from gpiozero import DigitalOutputDevice
    _HARDWARE_AVAILABLE = True
except Exception as exc:  # pragma: no cover
    _HARDWARE_AVAILABLE = False
    log.warning(f"gpiozero not available ({exc}); blade relay running in SIMULATION mode.")


class BladeController:
    def __init__(self, relay_pin: int, active_high: bool = True):
        self._sim = not _HARDWARE_AVAILABLE
        self._on = False

        if not self._sim:
            self.relay = DigitalOutputDevice(relay_pin, active_high=active_high, initial_value=False)
        else:
            self.relay = None

    def on(self):
        if self._on:
            return
        self._on = True
        if self._sim:
            log.debug("[SIM] Blade relay -> ON")
        else:
            self.relay.on()
        log.info("Blade ON")

    def off(self):
        if not self._on:
            return
        self._on = False
        if self._sim:
            log.debug("[SIM] Blade relay -> OFF")
        else:
            self.relay.off()
        log.info("Blade OFF")

    @property
    def is_on(self) -> bool:
        return self._on

    def close(self):
        self.off()
        if not self._sim:
            self.relay.close()
