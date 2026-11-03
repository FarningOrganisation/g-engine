"""TurnController game behavior."""

from g import AnimationHandle, Script, Vec2, scene_component

from sprites.ghost import Ghost
from player import Player


@scene_component("turn_controller.TurnController")
class TurnController(Script):
    """Run one enemy turn after each successful player move."""

    def on_ready(self) -> None:
        player_object = self.scene.require_child("player")
        self._player = player_object.require_component(Player)

        enemies = self.scene.require_child("enemies")
        self._ghosts = tuple(
            child.require_component(Ghost)
            for child in enemies.get_children()
            if child.get_component(Ghost) is not None
        )
        self._enemy_turn_handles: tuple[AnimationHandle, ...] = ()

    def update(self, delta_time: float) -> None:
        del delta_time
        if any(handle.running for handle in self._enemy_turn_handles):
            return
        self._enemy_turn_handles = ()

        step = self._player.requested_step()
        if step is None or not self._player.try_move(step):
            return

        player_position = self._player.game_object.world_position
        handles: list[AnimationHandle] = []
        occupied = {
            self._position_key(ghost.game_object.world_position)
            for ghost in self._ghosts
        }
        for ghost in self._ghosts:
            occupied.remove(self._position_key(ghost.game_object.world_position))
            handle = ghost.take_turn(self._player, occupied)
            if handle is not None:
                handles.append(handle)
            occupied.add(self._position_key(ghost.game_object.world_position))
        self._enemy_turn_handles = tuple(handles)

    @staticmethod
    def _position_key(position: Vec2) -> tuple[float, float]:
        return position.x, position.y
