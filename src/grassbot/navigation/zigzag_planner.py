"""
Structured zig-zag grid navigation (Section 2.2.3 / 1.3 of the
report). This is what differentiates GrassBot from the "random
bounce" robots documented in the literature survey — it drives the
lawn as a series of straight rows connected by alternating 90-degree
turns, giving near-complete, non-overlapping coverage.

This module is a pure state machine: it has no knowledge of GPIO,
sensors, or MQTT. `update()` is called once per control-loop tick
with the current obstacle state and elapsed time, and returns the
motion command the caller should apply. Keeping it pure makes it
trivial to unit test (see tests/test_zigzag_planner.py) and to swap
the time-based row length for real wheel-encoder ticks later without
touching the rest of the system.

State machine:

    IDLE -> ROW -> TURN -> ROW -> TURN -> ... -> COMPLETE
              |                              (alternating
              v                               left/right turns
          OBSTACLE_STOP -> OBSTACLE_REVERSE -> OBSTACLE_TURN -> ROW
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto


class NavState(Enum):
    IDLE = auto()
    ROW = auto()
    TURN = auto()
    OBSTACLE_STOP = auto()
    OBSTACLE_REVERSE = auto()
    OBSTACLE_TURN = auto()
    COMPLETE = auto()


@dataclass
class NavCommand:
    motion: str          # FORWARD | REVERSE | LEFT | RIGHT | STOP
    blade_on: bool
    state: str
    row_index: int
    total_rows: int
    progress_percent: float


class ZigZagPlanner:
    def __init__(self, nav_cfg: dict):
        self.cfg = nav_cfg
        self.row_length_s = nav_cfg["row_length_seconds"]
        self.turn_duration_s = nav_cfg["turn_duration_seconds"]
        self.total_rows = nav_cfg["total_rows"]
        self.reverse_on_obstacle_s = nav_cfg["reverse_on_obstacle_seconds"]

        self.state = NavState.IDLE
        self.row_index = 0
        self._elapsed_in_state = 0.0
        self._turn_direction = "RIGHT"  # alternates each row -> zig-zag

    # ------------------------------------------------------------------
    def start(self):
        self.state = NavState.ROW
        self.row_index = 0
        self._elapsed_in_state = 0.0

    def stop(self):
        self.state = NavState.IDLE
        self._elapsed_in_state = 0.0

    def reset(self):
        self.state = NavState.IDLE
        self.row_index = 0
        self._elapsed_in_state = 0.0
        self._turn_direction = "RIGHT"

    # ------------------------------------------------------------------
    def update(self, dt: float, obstacle_present: bool, grass_detected: bool = True) -> NavCommand:
        """Advance the state machine by `dt` seconds and return the
        motion command for this tick.

        Implemented as a small bounded loop rather than a single
        if/elif pass: when a sub-state's timer completes, we
        transition and immediately evaluate the *new* state within
        the same call (its own clock starting at 0) so the caller
        always gets a command that matches the just-updated
        `self.state`, instead of one that's a tick stale."""

        if self.state == NavState.IDLE:
            return self._command("STOP", blade_on=False)

        if self.state == NavState.COMPLETE:
            return self._command("STOP", blade_on=False)

        # Obstacle handling takes priority over the row/turn plan,
        # but the plan resumes exactly where it left off afterwards.
        if obstacle_present and self.state not in (
            NavState.OBSTACLE_STOP, NavState.OBSTACLE_REVERSE, NavState.OBSTACLE_TURN
        ):
            self._enter(NavState.OBSTACLE_STOP)
            dt = 0.0  # this tick's dt already applied to the pre-obstacle state

        self._elapsed_in_state += dt

        for _ in range(4):  # bounded: at most a few chained transitions per tick
            if self.state == NavState.OBSTACLE_STOP:
                if self._elapsed_in_state >= 0.4:
                    self._enter(NavState.OBSTACLE_REVERSE)
                    continue
                return self._command("STOP", blade_on=False)

            if self.state == NavState.OBSTACLE_REVERSE:
                if self._elapsed_in_state >= self.reverse_on_obstacle_s:
                    self._enter(NavState.OBSTACLE_TURN)
                    continue
                return self._command("REVERSE", blade_on=False)

            if self.state == NavState.OBSTACLE_TURN:
                if self._elapsed_in_state >= self.turn_duration_s:
                    self._enter(NavState.ROW)  # resume current row, now clear of the obstacle
                    continue
                return self._command(self._turn_direction, blade_on=False)

            if self.state == NavState.ROW:
                if self._elapsed_in_state >= self.row_length_s:
                    self.row_index += 1
                    if self.row_index >= self.total_rows:
                        self._enter(NavState.COMPLETE)
                        continue
                    self._enter(NavState.TURN)
                    continue
                return self._command("FORWARD", blade_on=grass_detected)

            if self.state == NavState.TURN:
                if self._elapsed_in_state >= self.turn_duration_s:
                    self._turn_direction = "LEFT" if self._turn_direction == "RIGHT" else "RIGHT"
                    self._enter(NavState.ROW)
                    continue
                return self._command(self._turn_direction, blade_on=False)

            if self.state == NavState.COMPLETE:
                return self._command("STOP", blade_on=False)

        # Should never get here.
        return self._command("STOP", blade_on=False)

    # ------------------------------------------------------------------
    def _enter(self, state: NavState):
        self.state = state
        self._elapsed_in_state = 0.0

    def _command(self, motion: str, blade_on: bool) -> NavCommand:
        progress = 0.0 if self.total_rows == 0 else round(
            min(100.0, 100.0 * self.row_index / self.total_rows), 1
        )
        return NavCommand(
            motion=motion,
            blade_on=blade_on,
            state=self.state.name,
            row_index=self.row_index,
            total_rows=self.total_rows,
            progress_percent=progress,
        )
