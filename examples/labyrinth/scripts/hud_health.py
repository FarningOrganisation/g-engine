"""HUDHealth game behavior."""

from math import ceil

from g import (
    TextureFilter,
    UIDraw,
    UIElementScript,
    scene_ui_element_script,
)

from scripts.player import Player


@scene_ui_element_script("scripts.hud_health.HUDHealth")
class HUDHealth(UIElementScript):
    """Draw the player's health as full, half, and empty hearts."""

    heart_size: float = 32.0
    spacing: float = 4.0

    def on_load(self) -> None:
        self._player = self.scene.require_child(
            "player"
        ).require_component(Player)
        self._full = self.resources.load_image(
            "sprites/heart_full.png",
            filtering=TextureFilter.NEAREST,
        )
        self._half = self.resources.load_image(
            "sprites/heart_half.png",
            filtering=TextureFilter.NEAREST,
        )
        self._empty = self.resources.load_image(
            "sprites/heart_empty.png",
            filtering=TextureFilter.NEAREST,
        )

    def update(self, delta_time: float) -> None:
        del delta_time

    def draw(self, canvas: UIDraw) -> None:
        y = max(0.0, (canvas.height - self.heart_size) / 2)
        for index in range(ceil(self._player.max_health)):
            remaining = self._player.health - index
            image = (
                self._full
                if remaining >= 1
                else self._half
                if remaining > 0
                else self._empty
            )
            canvas.image(
                image,
                index * (self.heart_size + self.spacing),
                y,
                width=self.heart_size,
                height=self.heart_size,
            )
