"""
Unit tests for the zig-zag navigation planner. Run with:
    pytest tests/
No hardware or Raspberry Pi required — this module is pure logic.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from grassbot.navigation.zigzag_planner import ZigZagPlanner, NavState


def make_planner(**overrides):
    cfg = {
        "row_length_seconds": 2.0,
        "turn_duration_seconds": 1.0,
        "total_rows": 3,
        "reverse_on_obstacle_seconds": 0.5,
    }
    cfg.update(overrides)
    return ZigZagPlanner(cfg)


def test_idle_until_started():
    p = make_planner()
    cmd = p.update(0.1, obstacle_present=False)
    assert cmd.motion == "STOP"
    assert cmd.state == "IDLE"


def test_drives_forward_after_start():
    p = make_planner()
    p.start()
    cmd = p.update(0.1, obstacle_present=False)
    assert cmd.motion == "FORWARD"
    assert cmd.state == "ROW"


def test_turns_alternate_direction_each_row():
    p = make_planner()
    p.start()
    # finish row 0
    p.update(2.1, obstacle_present=False)
    cmd = p.update(0.1, obstacle_present=False)
    first_turn = cmd.motion
    assert first_turn in ("LEFT", "RIGHT")

    # complete the turn -> back to ROW
    p.update(1.1, obstacle_present=False)
    # finish row 1
    p.update(2.1, obstacle_present=False)
    cmd2 = p.update(0.1, obstacle_present=False)
    assert cmd2.motion != first_turn  # alternated


def test_obstacle_triggers_stop_then_reverse_then_turn():
    p = make_planner()
    p.start()
    p.update(0.1, obstacle_present=False)  # now driving forward

    cmd = p.update(0.1, obstacle_present=True)
    assert cmd.state == "OBSTACLE_STOP"
    assert cmd.motion == "STOP"

    cmd = p.update(0.5, obstacle_present=True)
    assert cmd.state == "OBSTACLE_REVERSE"
    assert cmd.motion == "REVERSE"

    cmd = p.update(0.6, obstacle_present=True)
    assert cmd.state == "OBSTACLE_TURN"

    cmd = p.update(1.1, obstacle_present=False)
    assert cmd.state == "ROW"
    assert cmd.motion == "FORWARD"


def test_completes_after_total_rows():
    p = make_planner(total_rows=1)
    p.start()
    p.update(2.1, obstacle_present=False)  # row finishes -> COMPLETE (only 1 row)
    cmd = p.update(0.1, obstacle_present=False)
    assert cmd.state == "COMPLETE"
    assert cmd.motion == "STOP"


def test_blade_off_when_no_grass_detected():
    p = make_planner()
    p.start()
    cmd = p.update(0.1, obstacle_present=False, grass_detected=False)
    assert cmd.blade_on is False

    cmd = p.update(0.1, obstacle_present=False, grass_detected=True)
    assert cmd.blade_on is True
