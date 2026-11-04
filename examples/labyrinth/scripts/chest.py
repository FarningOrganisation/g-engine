"""Chest game behavior."""
import g
from g import Script, scene_component, fields

from scripts.chest_ui import ChestUI
from scripts.player import Player
from scripts.turn_controller import TurnController


@scene_component("chest.Chest")
class Chest(Script):
    """Project-owned behavior attached to a game object."""

    item = fields.data_asset("game.Item", required=True)
    player = fields.script(Player, required=True)
    turn_controller = fields.script(TurnController, required=True)

    def on_ready(self) -> None:
        self._collected = False
        self._opened_at_move: int | None = None

    def update(self, delta_time: float) -> None:
        del delta_time
        if (
            self._opened_at_move is not None
            and self.turn_controller.move_count > self._opened_at_move
        ):
            dialogue = self.scene.gui.get("Chest Dialogue")
            if self.scene.gui.current is dialogue:
                self.scene.gui.pop()
            self._opened_at_move = None
            self.game_object.delete()
            return
        if (
            self._collected
            or self.player.game_object.world_position
            != self.game_object.world_position
        ):
            return
        dialogue = self.scene.gui.get("Chest Dialogue")
        chest_ui = next(
            (
                script
                for script in dialogue.scripts
                if isinstance(script, ChestUI)
            ),
            None,
        )
        if chest_ui is None:
            raise RuntimeError("Chest Dialogue requires ChestUI")
        self.scene.gui.push("Chest Dialogue")
        chest_ui.show_item(self.item)
        self.player.collect_item(self.item)
        self._opened_at_move = self.turn_controller.move_count
        self._collected = True
