# GUI

Every scene owns a `GUIManager` with an active default view. `game.gui` is a
shortcut to the current scene's GUI.

```python
from g import Button, FontStyle, Label, VBox

# Assume game and start_game exist.
game.gui.add(
    VBox(
        Label(
            "My Game",
            font_size=32,
            font_style=FontStyle(bold=True),
        ),
        Button("Play", on_click=start_game, font_size=20),
        spacing=12,
    )
)
```

`FontStyle` supports `bold`, `italic`, and `stretch` face selection. Buttons
accept `font`, `font_size`, and `text_color` directly for one-off changes.
Use `ButtonStyle` or a `UITheme` when several buttons should share the same
appearance. Direct button options override the style or theme. When a font
family does not provide the requested face, pyglet uses its normal font
fallback.

Widgets include labels, images, panels, buttons, toggles, checkboxes, sliders,
progress bars, dropdowns, text inputs, list views, and scroll views. Layouts
include vertical and horizontal boxes, grids, free canvas placement, and
stacking. Canvas children support horizontal and vertical anchors directly.

Container content is always drawn above the container's own visuals. A
widget's `layer` orders it relative to its siblings inside that content;
nested children do not need to offset their layers above their parent.

Removing a widget with `remove()` also clears keyboard focus, pointer capture,
hover, and pressed state for it and its descendants. Detached widgets no longer
receive GUI input; removing an unrelated widget preserves the active control's
input state.

## Status, selection, and image widgets

Progress bars are display-only and clamp assigned values to their range:

```python
from g import ProgressBar

health = ProgressBar(0, 100, 75, width=240, height=20)
health.value = 60
```

Use a stack when text should appear over a progress bar:

```python
from g import Label, StackLayout

health_display = StackLayout(
    health,
    Label("60 / 100"),
)
```

`g.Image` remains the loaded image resource. `UIImage` is the GUI widget so
existing resource code remains unambiguous:

```python
from g import UIImage

portrait_image = game.resources.load_image("portraits/player.png")
portrait = UIImage(
    portrait_image,
    fit="cover",
    width=128,
    height=128,
)
```

Image fitting supports:

- `contain`: preserve aspect ratio and show the complete image
- `cover`: preserve aspect ratio and crop to fill the widget
- `stretch`: fill both dimensions independently
- `native`: center the image at its resource size

Checkboxes, dropdowns, and list views report single-selection changes:

```python
from g import Checkbox, Dropdown, Label, ListView

music = Checkbox(
    "Music",
    value=True,
    on_change=lambda enabled: set_music_enabled(enabled),
)

quality = Dropdown(
    ["Low", "Medium", "High"],
    selected_index=1,
    on_change=lambda index, value: set_quality(value),
)

levels = ListView(
    Label("Forest", height=36),
    Label("Caverns", height=36),
    Label("Citadel", height=36),
    selected_index=0,
    on_change=lambda index, row: load_level(index),
    width=260,
    height=120,
)
```

List view rows are arbitrary widgets, so rows may use labels, images, panels,
or nested layouts. Selection belongs to the row; interactive controls should
normally be placed outside a selectable list row.

## Scrolling

`ScrollView` and `ListView` automatically show a vertical scrollbar when
content is taller than the viewport. The thumb can be dragged, the track can
be clicked, and wheel scrolling remains supported. The scrollbar disappears
when the content fits.

```python
from g import ScrollView, VBox

scrolling_options = ScrollView(
    VBox(*option_widgets, spacing=8),
    width=320,
    height=240,
)
```

## Menus

`add_menu` provides the usual menu behavior without requiring view-stack
configuration:

```python
from g import Button, Label, VBox


def start_game():
    game.gui.close_menu()


game.gui.add_menu(
    "Main Menu",
    VBox(
        Label("Pong", font_size=64),
        Button("Play", start_game, font_size=32),
        spacing=24,
    ),
    start=True,
)
```

By default, a menu:

- centers its content;
- covers the viewport with an opaque black background;
- blocks input to views below it;
- pauses lower GUI views and the game scene.

The background stretches with the viewport. Set `background=None` when the
game scene should remain visible, or pass an RGBA color for a translucent
overlay. Registered menus can be reopened by name:

```python
from g import UIFade

game.gui.open_menu("Pause", transition=UIFade(0.2))
game.gui.close_menu(transition=UIFade(0.2))
```

Menus do not bind Escape or any other key automatically. Add keyboard handling
in the game or a UI script when a menu should open or close from a key press.

## Views and input overlays

```python
from g import UIFade, UIView

scene.gui.register(
    "pause",
    UIView(
        shows_below=True,
        blocks_input_below=True,
        pauses_scene=True,
    ),
)
scene.gui.push("pause", transition=UIFade(0.2))
scene.gui.pop(transition=UIFade(0.2))
```

`push` and `pop` manage overlays; `replace` changes pages.
`blocks_input_below` prevents lower views and gameplay from receiving input.
`shows_below` controls whether lower GUI views are drawn; it does not create a
background or hide the game world. `pauses_below` stops lower GUI views from
updating, while `pauses_scene` stops world updates, including scene timers.

Any GUI tree can be placed inside an input-blocking view:

```python
from g import Button, CanvasLayout, Label, Panel, UIView, VBox

dialog = Panel(
    width=420,
    height=260,
    horizontal_anchor="center",
    vertical_anchor="center",
)
dialog.add_at(
    VBox(
        Label("Settings"),
        quality,
        music,
        Button("Close", lambda: scene.gui.pop()),
        spacing=12,
        width=360,
        height=220,
    ),
    30,
    20,
)
scene.gui.register(
    "settings",
    UIView(
        CanvasLayout(dialog),
        shows_below=True,
        blocks_input_below=True,
        pauses_scene=True,
    ),
)
```

## View and element scripts

Use `UIScript` for behavior owned by an entire view, such as wiring menu
buttons or restoring game state when a pause view exits:

```python
from g import Button, UIScript


class PauseMenu(UIScript):
    def on_load(self) -> None:
        resume = self.require_widget_by_name("Resume", Button)
        resume.on_click = self.game.gui.close_menu
```

`UIScript` receives view load, enter, shown, pause, resume, exit, and unload
callbacks. Project scripts registered with `scene_ui_script` are serialized
and can be attached to a UI View in the editor.

Use `get_widget_by_name()` and `require_widget_by_name()` for readable
editor-authored names. Use `get_widget_by_id()` and
`require_widget_by_id()` when a stable widget ID is required.

Use `UIElementScript` when behavior or drawing belongs to one GUI element.
Its `draw()` callback receives a `UIDraw` command canvas. Positions are local
to the element's lower-left corner and use virtual UI pixels:

```python
from g import UIDraw, UIElementScript


class Hearts(UIElementScript):
    def __init__(self, heart_image, lives) -> None:
        super().__init__()
        self.heart_image = heart_image
        self.lives = lives

    def draw(self, canvas: UIDraw) -> None:
        for index in range(self.lives):
            canvas.image(
                self.heart_image,
                index * 20,
                0,
                width=16,
                height=16,
            )
```

`UIDraw` also provides `rect`, `circle`, `line`, and `text`. Commands are
cached by order, so scripts may issue them every frame without creating new
drawables. Custom drawing follows the element's transforms, effective
opacity and visibility, drawing order, and scroll clipping. Register
project-owned element scripts with `scene_ui_element_script` to expose their
annotated fields in the element's Inspector.

## Styles and input

Use `UITheme` and the widget style classes to customize appearance. Labels,
buttons, checkboxes, and dropdowns accept project `Font` resources.

Keyboard navigation includes Tab/Shift+Tab focus traversal, Enter/Space for
buttons, and arrow keys for sliders. Pointer capture keeps dragging controls
from also activating the world.

Presentation properties such as `opacity`, `offset_x`, and `scale_x` can be
animated without replacing layout geometry. Opacity alone does not disable
input: use visibility or enabled state for that.

Widget animations have independent named channels. The reserved interaction
channel handles state transitions without replacing entrance or attention
animations.
