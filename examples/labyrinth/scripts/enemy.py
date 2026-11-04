"""Shared enemy health, presentation, and turn-based movement."""

from __future__ import annotations

from math import isfinite
from typing import TYPE_CHECKING

import g
from g import AnimationHandle, Script, Vec2, fields, scene_component

from scripts.grid import GRID_SIZE, GridStep, is_walkable

if TYPE_CHECKING:
    from scripts.player import Player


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
            bar.add_component(g.RectRenderer(24, 4, color=(40, 40, 40)))
            fill = g.GameObject(z_index=self.game_object.z_index + 2)
            fill.name = "fill"
            fill.add_component(g.RectRenderer(24, 4, color=(80, 210, 100)))
            bar.add_child(fill)
            self.game_object.add_child(bar)
        self._health_fill = bar.require_child("fill")
        self._health_renderer = self._health_fill.require_component(g.RectRenderer)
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
        width = 24.0 * self.health / self.max_health
        self._health_renderer.width = width
        self._health_fill.position = Vec2((width - 24.0) / 2, 0)

    def take_turn(
        self,
        player: Player,
        occupied: set[tuple[float, float]],
    ) -> AnimationHandle | None:
        """Take one greedy step toward the player, avoiding walls and enemies."""
        current = self.game_object.world_position
        player_position = player.game_object.world_position
        for step in self._candidate_steps(current, player_position):
            destination = current + Vec2(
                step[0] * GRID_SIZE,
                step[1] * GRID_SIZE,
            )
            destination_key = (destination.x, destination.y)
            if (
                destination_key not in occupied
                and is_walkable(self.game_object, destination)
            ):
                if destination == player_position:
                    player.take_damage(self.attack_damage)
                    return (
                        self.game_object.animate()
                        .to(0.25, world_position=destination)
                        .to(0.25, world_position=current)
                        .start()
                    )
                return (
                    self.game_object.animate()
                    .to(0.25, world_position=destination)
                    .start()
                )

        return None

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
