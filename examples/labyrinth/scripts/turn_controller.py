"""TurnController game behavior."""

from g import AnimationHandle, Script, Vec2, scene_component
from typing import Optional

from scripts.enemy import Enemy
from scripts.player import Player


@scene_component("turn_controller.TurnController")
class TurnController(Script):
    """Run one enemy turn after each successful player move or attack."""

    def on_ready(self) -> None:
        player_object = self.scene.require_child("player")
        self._player = player_object.require_component(Player)

        self._enemy_turn_handles: tuple[AnimationHandle, ...] = ()
        self._player_turn_handle: Optional[AnimationHandle]  = None
        self.move_count = 0
        self.turn = "player"

    def _update_player(self, delta_time: float) -> None:
        if self._player_turn_handle:
            if self._player_turn_handle.running:
                return
            
            self._player_turn_handle = None
            self.turn = "enemies"
            return
        
        step = self._player.requested_step()
        if step is None:
            return

        self._player_turn_handle = self._player.try_move(step)
        if self._player_turn_handle:
            self.move_count += 1
        

    def _update_enemies(self, delta_time: float) -> None:
        if self._enemy_turn_handles:
            if any(handle.running for handle in self._enemy_turn_handles):
                return
            
            self._enemy_turn_handles = ()
            self.turn = "player"

            return

        enemies = tuple(
            enemy
            for child in self.scene.require_child("enemies").get_children(recursive=True)
            if child.enabled_in_hierarchy
            and (enemy := child.get_component(Enemy)) is not None
            and enemy.enabled
            and enemy.is_alive
        )
        handles: list[AnimationHandle] = []
        occupied = {
            self._position_key(enemy.game_object.world_position)
            for enemy in enemies
        }
        for enemy in enemies:
            occupied.remove(self._position_key(enemy.game_object.world_position))
            handle = enemy.take_turn(self._player, occupied)
            if handle is not None:
                handles.append(handle)
            occupied.add(self._position_key(enemy.game_object.world_position))
        self._enemy_turn_handles = tuple(handles)
        if not self._enemy_turn_handles:
            self.turn = "player"


    def update(self, delta_time: float) -> None:
        if self.turn == "player":
            self._update_player(delta_time)
        else:
            self._update_enemies(delta_time)

        
        

    @staticmethod
    def _position_key(position: Vec2) -> tuple[float, float]:
        return position.x, position.y
