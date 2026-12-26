"""Track how far a run climbed using the public floor counters."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class FloorProgress:
    """Furthest total floor seen and the latest observed total floor.

    ``TOTAL_FLOOR`` in SpireHost's public observation is the number of map
    points entered over the whole run (RunState.TotalFloor), so its maximum is
    the answer to "which floor did this run reach?".  The tracker is kept
    separate from the host loop so it can be tested without a game process.
    """

    furthest_floor: int = 0
    final_floor: int = 0

    def observe(self, total_floor: int) -> None:
        total_floor = int(total_floor)
        if total_floor > self.furthest_floor:
            self.furthest_floor = total_floor
        self.final_floor = total_floor

    def as_summary_fields(self) -> dict[str, int]:
        return {
            "furthest_floor": self.furthest_floor,
            "final_floor": self.final_floor,
        }
