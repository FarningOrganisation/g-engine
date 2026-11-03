"""Ghost enemy game behavior."""

from g import AnimationHandle, Script, Vec2, scene_component

from player import GRID_SIZE, GridStep, Player, is_walkable


@scene_component("ghost.Ghost")
class Ghost(Script):
    """Move one grid cell toward the player on each enemy turn."""

    def take_turn(
        self,
        player: Player,
        occupied: set[tuple[float, float]],
    ) -> AnimationHandle | None:
        """Take one greedy step toward the player, avoiding walls and ghosts."""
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
                    player.take_damage()
                    return (
                        self.game_object.animate()
                        .to(0.3, world_position=destination)
                        .to(0.3, world_position=current)
                        .start()
                    )
                self.game_object.world_position = destination
                return None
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
