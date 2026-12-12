"""Shared grid movement rules."""

import g

GRID_SIZE = 32
TILE_LAYER = "Tiles"

GridStep = tuple[int, int]


def is_walkable(game_object: g.GameObject, position: g.Vec2) -> bool:
    """Return whether a world position contains a traversable tile."""
    tile = game_object.tile_definition_at(TILE_LAYER, position)
    if tile is None or tile.collision is not None:
        return False
    return tile.properties.get("type") != "wall"


