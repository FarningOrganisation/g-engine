"""Player game behavior."""

import g
from g import Script, scene_component

from scripts.actions import PlannedAction
from scripts.enemy import Enemy
from scripts.grid import GRID_SIZE, GridStep, is_walkable

@scene_component("player.Player")
class Player(Script):
    """Grid-based player controlled by the scene turn controller."""

    max_health: float = 3.0
    health: float = 3.0
    attack_damage = g.fields.value(1.0, minimum=0.0)

    def on_ready(self) -> None:
        """Validate and clamp the player's starting health."""
        if self.max_health <= 0:
            raise ValueError("max_health must be positive")
        self.health = max(0.0, min(self.health, self.max_health))

        self.sprite_renderer = self.require_component(g.SpriteRenderer)
        self.sword = self.require_child("sword_player")
        self.sword_renderer = self.sword.require_component(g.SpriteRenderer)
        self.shoes_renderer = self.require_child("shoes").require_component(g.SpriteRenderer)
        self.items: list[g.DataAsset] = []

    def collect_item(self, item: g.DataAsset) -> None:
        """Store an item and apply its configured effect."""
        effect = item.values.get("effect")
        if not isinstance(effect, str):
            raise ValueError("item effect must be a string")
        effects = {
            "": lambda: None,
            "equip_sword": self._equip_sword,
        }
        try:
            apply_effect = effects[effect]
        except KeyError:
            raise ValueError(f"unknown item effect: {effect!r}") from None
        self.items.append(item)
        apply_effect()

    @property
    def has_sword(self) -> bool:
        """Whether the player has equipped the sword."""
        return self.sword_renderer.visible

    @has_sword.setter
    def has_sword(self, value: bool) -> None:
        self.sword_renderer.visible = value

    def _equip_sword(self) -> None:
        self.sword_renderer.visible = True

    def take_damage(self, amount: float = 0.5) -> bool:
        """Remove health and return whether any damage was applied."""
        if amount < 0:
            raise ValueError("damage must not be negative")
        previous = self.health
        self.health = max(0.0, self.health - amount)
        return self.health < previous

    def requested_step(self) -> GridStep | None:
        """Return the first grid move requested during this frame."""
        bindings = (
            ((g.Key.W, g.Key.UP), (0, 1)),
            ((g.Key.S, g.Key.DOWN), (0, -1)),
            ((g.Key.A, g.Key.LEFT), (-1, 0)),
            ((g.Key.D, g.Key.RIGHT), (1, 0)),
        )
        for keys, step in bindings:
            if any(self.input.key_pressed(key) for key in keys):
                return step
        return None

    def plan_move(self, step: GridStep) -> PlannedAction | None:
        """Plan a move or melee attack without starting its animation."""
        step_x, step_y = step
        current = self.game_object.world_position.copy()
        destination = current + g.Vec2(
            step_x * GRID_SIZE,
            step_y * GRID_SIZE,
        )
        if not is_walkable(self.game_object, destination):
            return None

        for obj in self.scene.get_children(recursive=True):
            if not obj.enabled_in_hierarchy or obj.world_position != destination:
                continue
            enemy = obj.get_component(Enemy)
            if enemy is not None and enemy.enabled and enemy.is_alive:
                if not self.has_sword:
                    return None
                return PlannedAction(
                    actor=self.game_object,
                    kind="melee",
                    origin=current,
                    destination=current.copy(),
                    targets=(enemy.game_object,),
                    _start=lambda: self._start_melee_attack(enemy),
                )

        def start_move() -> g.AnimationHandle:
            self.game_object.rotation = {
                (0, 1): -90,
                (0, -1): 90,
                (-1, 0): 180,
                (1, 0): 0,
            }[step]
            self.sprite_renderer.flip_y = not self.sprite_renderer.flip_y
            self.shoes_renderer.flip_y = self.sprite_renderer.flip_y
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

    def try_move(self, step: GridStep) -> g.AnimationHandle | None:
        """Plan and immediately start one move or melee attack."""
        action = self.plan_move(step)
        return action.start() if action is not None else None

    def _start_melee_attack(
        self,
        enemy: Enemy,
    ) -> g.AnimationHandle:
        step = enemy.game_object.world_position - self.game_object.world_position
        if abs(step.x) >= abs(step.y):
            self.game_object.rotation = 0 if step.x > 0 else 180
        else:
            self.game_object.rotation = -90 if step.y > 0 else 90
        start_rotation = self.sword.rotation
        rotation_angle = 30
        sword_animation = (
            self.sword.animate()
            .to(
                0.3,
                easing=g.Ease.in_quad,
                rotation=start_rotation - rotation_angle,
            )
            .to(
                0.3,
                easing=g.Ease.in_quad,
                rotation=start_rotation + rotation_angle,
            )
            .to(
                0.3,
                easing=g.Ease.in_quad,
                rotation=start_rotation,
            )
        )

        start_position = self.game_object.world_position

        def damage_enemy(_: g.GameObject) -> None:
            enemy.take_damage(self.attack_damage)

        player_animation = (
            self.game_object.animate()
            .to(0.25, world_position=enemy.game_object.world_position)
            .call(damage_enemy)
            .to(0.25, world_position=start_position)
        )
        return g.animate_parallel(
            sword_animation,
            player_animation,
        ).start()
