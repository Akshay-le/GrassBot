#!/usr/bin/env python3
"""
Runs each drivetrain motion for a short pulse so you can verify the
L298N wiring (Section 2.5.3) matches config.yaml before trusting the
robot to run autonomously. Also confirms the blade relay switches.

Usage:
    python scripts/calibrate_motors.py
"""
import sys
import time
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from grassbot.config import load_config
from grassbot.hardware.motor_controller import MotorController
from grassbot.hardware.blade_controller import BladeController


def main():
    config = load_config()
    motors = MotorController(config["gpio"], config["motion"])
    blade = BladeController(config["gpio"]["blade_relay"])

    steps = [
        ("FORWARD", motors.forward),
        ("REVERSE", motors.reverse),
        ("TURN LEFT", motors.turn_left),
        ("TURN RIGHT", motors.turn_right),
    ]

    input("Lift the robot off the ground / clear the area, then press Enter...")

    for label, action in steps:
        print(f"-> {label} for 1.5s (confirm this matches the label!)")
        action()
        time.sleep(1.5)
        motors.stop()
        time.sleep(0.5)

    print("-> BLADE ON for 1.5s")
    blade.on()
    time.sleep(1.5)
    blade.off()
    print("-> BLADE OFF")

    motors.close()
    blade.close()
    print("Calibration pass complete. If any direction was wrong, swap the "
          "corresponding IN1/IN2 pins in config.yaml -> gpio.motor_left / motor_right.")


if __name__ == "__main__":
    main()
