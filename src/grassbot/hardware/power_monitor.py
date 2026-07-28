"""
Solar power generation & battery management (Section 2.2.1 / 2.5.7 /
2.5.11 of the report). Reads battery and solar-panel voltage through
an ADS1115 I2C ADC behind a resistor-divider, and exposes the state
of charge so the control loop can implement automatic low-battery
shutdown.
"""
from __future__ import annotations

import time

from grassbot.utils.logger import get_logger

log = get_logger("hardware.power")

try:
    import board
    import busio
    import adafruit_ads1x15.ads1115 as ADS
    from adafruit_ads1x15.analog_in import AnalogIn
    _HARDWARE_AVAILABLE = True
except Exception as exc:  # pragma: no cover
    _HARDWARE_AVAILABLE = False
    log.warning(f"ADS1115 libs not available ({exc}); power monitor running in SIMULATION mode.")


class PowerMonitor:
    def __init__(self, power_cfg: dict):
        self.cfg = power_cfg
        self._sim = not _HARDWARE_AVAILABLE or not power_cfg.get("use_ads1115", True)
        self.divider_ratio = power_cfg["voltage_divider_ratio"]

        self._battery_v = power_cfg["battery_full_v"]  # sim starting point
        self._solar_v = 0.0
        self._last_sample = 0.0

        if not self._sim:
            i2c = busio.I2C(board.SCL, board.SDA)
            self.ads = ADS.ADS1115(i2c, address=power_cfg["ads1115_address"])
            self.battery_chan = AnalogIn(self.ads, getattr(ADS, f"P{power_cfg['battery_channel']}"))
            self.solar_chan = AnalogIn(self.ads, getattr(ADS, f"P{power_cfg['solar_channel']}"))
        else:
            self.ads = None

    def sample(self) -> dict:
        """Read (or simulate) voltages. Throttled by sample_interval_seconds."""
        now = time.time()
        interval = self.cfg.get("sample_interval_seconds", 5)
        if now - self._last_sample < interval and self._last_sample != 0.0:
            return self.snapshot()
        self._last_sample = now

        if self._sim:
            # Slowly drift for a believable demo/testing signal.
            self._battery_v = max(9.5, self._battery_v - 0.001)
            self._solar_v = 5.0
        else:
            self._battery_v = round(self.battery_chan.voltage * self.divider_ratio, 2)
            self._solar_v = round(self.solar_chan.voltage * self.divider_ratio, 2)

        return self.snapshot()

    def snapshot(self) -> dict:
        full = self.cfg["battery_full_v"]
        low = self.cfg["battery_low_v"]
        pct = max(0, min(100, round((self._battery_v - low) / (full - low) * 100)))
        return {
            "battery_voltage": self._battery_v,
            "solar_voltage": self._solar_v,
            "battery_percent": pct,
            "low_battery": self._battery_v <= low,
            "critical_battery": self._battery_v <= self.cfg["battery_critical_v"],
            "charging": self._solar_v > (self._battery_v * 0.5),
        }
