"""Player game behavior."""

import g
from g import Script, scene_component

GRID_SIZE = 32
TILE_LAYER = "Tiles"

GridStep = tuple[int, int]


def is_walkable(game_object: g.GameObject, position: g.Vec2) -> bool:
    """Return whether a world position contains a traversable tile."""
    tile = game_object.tile_definition_at(TILE_LAYER, position)
    if tile is None or tile.collision is not None:
        return False
    return tile.properties.get("type") != "wall"


@scene_component("player.Player")
class Player(Script):
    """Grid-based player controlled by the scene turn controller."""

    def requested_step(self) -> GridStep | None:
        """Return the first grid move requested during this frame."""
        bindings = (
            ((g.Key.W, g.Key.UP), (0, 1)),
            ((g.Key.S, g.Key.DOWN), (0, -1)),
            ((g.Key.A, g.Key.LEFT), (-1, 0)),
            ((g.Key.D, g.Key.RIGHT), (1, 0)),
        )
        for keys, step in bindings:
            if any(self.input.key_just_pressed(key) for key in keys):
                return step
        return None

    def try_move(self, step: GridStep) -> bool:
        """Move one grid cell if the destination is traversable."""
        step_x, step_y = step
        current = self.game_object.world_position
        destination = current + g.Vec2(
            step_x * GRID_SIZE,
            step_y * GRID_SIZE,
        )
        if not is_walkable(self.game_object, destination):
            return False

        self.game_object.world_position = destination
        self.game_object.rotation = {
            (0, 1): -90,
            (0, -1): 90,
            (-1, 0): 180,
            (1, 0): 0,
        }[step]
        return True
