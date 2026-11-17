"""TurnController game behavior."""

from g import AnimationHandle, BehaviourStatus, Script, Vec2, scene_component

from scripts.actions import PlannedAction
from scripts.enemy import Enemy
from scripts.player import Player


@scene_component("turn_controller.TurnController")
class TurnController(Script):
    """Run one enemy turn after each successful player move or attack."""

    def on_ready(self) -> None:
        player_object = self.scene.require_child("player")
        self._player = player_object.require_component(Player)

        self._turn_handles: tuple[AnimationHandle, ...] = ()
        self._enemy_turn_handles: tuple[AnimationHandle, ...] = ()
        self._player_turn_handle: AnimationHandle | None = None
        self._enemy_turn_pending = False
        self.move_count = 0
        self.turn = "player"

    def _enemies(self) -> tuple[Enemy, ...]:
        enemies = tuple(
            enemy
            for child in self.scene.require_child("enemies").get_children(recursive=True)
            if child.enabled_in_hierarchy
            and (enemy := child.get_component(Enemy)) is not None
            and enemy.enabled
            and enemy.is_alive
        )
        return enemies

    def _plan_enemies(
        self,
        player_position: Vec2,
    ) -> tuple[PlannedAction, ...]:
        enemies = self._enemies()
        actions: list[PlannedAction] = []
        occupied = {
            self._position_key(enemy.game_object.world_position)
            for enemy in enemies
        }
        for enemy in enemies:
            current = self._position_key(enemy.game_object.world_position)
            occupied.remove(current)
            action = enemy.plan_turn(
                self._player,
                occupied,
                player_position,
            )
            if action is None:
                occupied.add(current)
                continue
            actions.append(action)
            occupied.add(self._position_key(action.destination))
        return tuple(actions)

    def _start_enemies(self) -> None:
        actions = self._plan_enemies(
            self._player.game_object.world_position,
        )
        self._enemy_turn_handles = tuple(
            action.start() for action in actions
        )
        self._turn_handles = self._enemy_turn_handles
        self._enemy_turn_pending = False
        self.turn = "enemies" if self._turn_handles else "player"

    def _start_turn(self, action: PlannedAction) -> None:
        enemy_actions = (
            ()
            if action.targets
            else self._plan_enemies(action.destination)
        )
        has_conflict = bool(action.targets) or any(
            action.conflicts_with(enemy_action)
            for enemy_action in enemy_actions
        )

        self._player_turn_handle = action.start()
        if has_conflict:
            self._enemy_turn_handles = ()
            self._turn_handles = (self._player_turn_handle,)
            self._enemy_turn_pending = True
            self.turn = "player"
        else:
            self._enemy_turn_handles = tuple(
                enemy_action.start()
                for enemy_action in enemy_actions
            )
            self._turn_handles = (
                self._player_turn_handle,
                *self._enemy_turn_handles,
            )
            self.turn = "actions"
        self.move_count += 1

    def _finish_active_turn(self) -> None:
        self._turn_handles = ()
        self._player_turn_handle = None
        self._enemy_turn_handles = ()
        if self._enemy_turn_pending:
            self._start_enemies()
        else:
            self.turn = "player"

    def update(self, delta_time: float) -> None:
        del delta_time
        if self._turn_handles:
            if any(
                handle.status is BehaviourStatus.RUNNING
                for handle in self._turn_handles
            ):
                return
            self._finish_active_turn()
            return
        if self._enemy_turn_pending:
            self._start_enemies()
            return

        step = self._player.requested_step()
        if step is None:
            return
        action = self._player.plan_move(step)
        if action is not None:
            self._start_turn(action)

    @staticmethod
    def _position_key(position: Vec2) -> tuple[float, float]:
        return position.x, position.y
