"""ChestUI game behavior."""

import g

from g import UIScript, scene_ui_script


@scene_ui_script("scripts.chest_ui.ChestUI")
class ChestUI(UIScript):
    """Project-owned behavior attached to a UI view."""

    def on_load(self) -> None:
        self._item_label = self.require_widget_by_name(
            "LabelItem",
            g.Label,
        )
        self._item_image = self.require_widget_by_name(
            "ImageItem",
            g.UIImage,
        )

    def show_item(self, item: g.DataAsset) -> None:
        """Display an item's authored name and image."""
        name = item.values.get("name")
        image = item.values.get("image")
        if not isinstance(name, str):
            raise ValueError("item name must be a string")
        if not isinstance(image, g.AssetPath):
            raise ValueError("item image must be an asset reference")
        self._item_label.text = name
        self._item_image.image = (
            self.resources.load_image(image)
            if image
            else None
        )
