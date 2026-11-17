"""Deferred actions used by the Labyrinth turn planner."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import g


@dataclass(frozen=True)
class PlannedAction:
    """A validated action that can be compared before execution."""

    actor: g.GameObject
    kind: str
    origin: g.Vec2
    destination: g.Vec2
    _start: Callable[[], g.AnimationHandle] = field(
        repr=False,
        compare=False,
    )
    targets: tuple[g.GameObject, ...] = ()

    def conflicts_with(self, other: PlannedAction) -> bool:
        """Return whether two actions require ordered execution."""
        if self.actor is other.actor:
            return True
        if any(target is other.actor for target in self.targets):
            return True
        if any(target is self.actor for target in other.targets):
            return True
        if any(
            target is other_target
            for target in self.targets
            for other_target in other.targets
        ):
            return True

        destination = self._position_key(self.destination)
        other_destination = self._position_key(other.destination)
        if destination == other_destination:
            return True
        return (
            destination == self._position_key(other.origin)
            and other_destination == self._position_key(self.origin)
        )

    def start(self) -> g.AnimationHandle:
        """Execute the deferred action and return its animation handle."""
        return self._start()

    @staticmethod
    def _position_key(position: g.Vec2) -> tuple[float, float]:
        return position.x, position.y
