"""Shared enemy health, presentation, and turn-based movement."""

from __future__ import annotations

from math import ceil, isfinite
from typing import TYPE_CHECKING

import g
from g import AnimationHandle, Script, Vec2, fields, scene_component

from scripts.actions import PlannedAction
from scripts.grid import GRID_SIZE, GridStep, is_walkable

if TYPE_CHECKING:
    from scripts.player import Player


_HEALTH_BAR_WIDTH = 24.0
_HEALTH_BAR_HEIGHT = 4.0
_HEALTH_BAR_PADDING = 1.0
_HEALTH_SEGMENT_GAP = 1.0


@scene_component("enemy.Enemy")
class Enemy(Script):
    """An extensible enemy that moves toward and attacks the player."""

    max_health = fields.value(3.0, minimum=0.001)
    health = fields.value(3.0, minimum=0.0)
    attack_damage = fields.value(0.5, minimum=0.0)

    def on_ready(self) -> None:
        """Validate health and create a world-space health bar."""
        if not isfinite(self.max_health) or self.max_health <= 0:
            raise ValueError("max_health must be finite and positive")
        if not isfinite(self.health):
            raise ValueError("health must be finite")
        if not isfinite(self.attack_damage) or self.attack_damage < 0:
            raise ValueError("attack_damage must be finite and non-negative")
        self.health = max(0.0, min(self.health, self.max_health))
        if self.health == 0:
            self.game_object.delete()
            return

        bar = self.get_child("health_bar")
        if bar is None:
            bar = g.GameObject(0, 22, z_index=self.game_object.z_index + 1)
            bar.name = "health_bar"
            bar.add_component(
                g.RectRenderer(
                    _HEALTH_BAR_WIDTH,
                    _HEALTH_BAR_HEIGHT,
                    color=(100, 100, 100),
                )
            )
            self.game_object.add_child(bar)
        for child in bar.get_children():
            child.delete()
        self._health_segments: list[
            tuple[g.GameObject, g.RectRenderer]
        ] = []
        segment_count = ceil(self.max_health)
        inner_width = _HEALTH_BAR_WIDTH - 2 * _HEALTH_BAR_PADDING
        segment_width = (
            inner_width - _HEALTH_SEGMENT_GAP * (segment_count - 1)
        ) / segment_count
        left = -_HEALTH_BAR_WIDTH / 2 + _HEALTH_BAR_PADDING
        for index in range(segment_count):
            segment = g.GameObject(
                left + segment_width / 2,
                0,
                z_index=self.game_object.z_index + 2,
            )
            segment.name = f"health_{index + 1}"
            renderer = g.RectRenderer(
                segment_width,
                _HEALTH_BAR_HEIGHT - 2 * _HEALTH_BAR_PADDING,
                color=(80, 210, 100),
            )
            segment.add_component(renderer)
            bar.add_child(segment)
            self._health_segments.append((segment, renderer))
            left += segment_width + _HEALTH_SEGMENT_GAP
        self._sync_health_bar()

    @property
    def is_alive(self) -> bool:
        """Whether this enemy still occupies a cell and can take turns."""
        return (
            self.owner is not None
            and not self.owner.is_deleted
            and self.health > 0
        )

    def take_damage(self, amount: float = 1.0) -> bool:
        """Apply damage, removing this enemy and its bar when defeated."""
        if not isfinite(amount) or amount < 0:
            raise ValueError("damage must be finite and non-negative")
        if not self.is_alive:
            return False
        previous = self.health
        self.health = max(0.0, self.health - amount)
        if self.health == 0:
            self.game_object.delete()
        else:
            self._sync_health_bar()
        return self.health < previous

    def _sync_health_bar(self) -> None:
        segment_count = len(self._health_segments)
        inner_width = _HEALTH_BAR_WIDTH - 2 * _HEALTH_BAR_PADDING
        segment_width = (
            inner_width - _HEALTH_SEGMENT_GAP * (segment_count - 1)
        ) / segment_count
        left = -_HEALTH_BAR_WIDTH / 2 + _HEALTH_BAR_PADDING
        for index, (segment, renderer) in enumerate(
            self._health_segments
        ):
            capacity = min(1.0, self.max_health - index)
            remaining = max(0.0, min(capacity, self.health - index))
            width = segment_width * remaining / capacity
            renderer.width = width
            segment.position = Vec2(left + width / 2, 0)
            left += segment_width + _HEALTH_SEGMENT_GAP

    def plan_turn(
        self,
        player: Player,
        occupied: set[tuple[float, float]],
        player_position: Vec2 | None = None,
    ) -> PlannedAction | None:
        """Plan one greedy step without changing gameplay state."""
        current = self.game_object.world_position.copy()
        target = (
            player_position.copy()
            if player_position is not None
            else player.game_object.world_position.copy()
        )
        for step in self._candidate_steps(current, target):
            destination = current + Vec2(
                step[0] * GRID_SIZE,
                step[1] * GRID_SIZE,
            )
            destination_key = (destination.x, destination.y)
            if (
                destination_key not in occupied
                and is_walkable(self.game_object, destination)
            ):
                if destination == target:
                    def start_attack() -> AnimationHandle:
                        player.take_damage(self.attack_damage)
                        return (
                            self.game_object.animate()
                            .to(0.25, world_position=destination)
                            .to(0.25, world_position=current)
                            .start()
                        )

                    return PlannedAction(
                        actor=self.game_object,
                        kind="melee",
                        origin=current,
                        destination=current.copy(),
                        targets=(player.game_object,),
                        _start=start_attack,
                    )

                def start_move() -> AnimationHandle:
                    return (
                        self.game_object.animate()
                        .to(0.25, world_position=destination)
                        .start()
                    )

                return PlannedAction(
                    actor=self.game_object,
                    kind="move",
                    origin=current,
                    destination=destination,
                    _start=start_move,
                )

        return None

    def take_turn(
        self,
        player: Player,
        occupied: set[tuple[float, float]],
    ) -> AnimationHandle | None:
        """Plan and immediately start one enemy action."""
        action = self.plan_turn(player, occupied)
        return action.start() if action is not None else None

    @staticmethod
    def _candidate_steps(current: Vec2, target: Vec2) -> tuple[GridStep, ...]:
        delta_x = target.x - current.x
        delta_y = target.y - current.y
        horizontal = (1 if delta_x > 0 else -1, 0)
        vertical = (0, 1 if delta_y > 0 else -1)

        candidates: list[GridStep] = []
        axes = (
            (horizontal, delta_x),
            (vertical, delta_y),
        )
        if abs(delta_y) > abs(delta_x):
            axes = tuple(reversed(axes))
        for step, delta in axes:
            if delta != 0:
                candidates.append(step)
        return tuple(candidates)
