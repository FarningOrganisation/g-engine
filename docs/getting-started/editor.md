# Editor workflow

Install the [editor extra](installation.md), then start in a new game folder:

```bash
g-editor --assets .
```

The Assets panel's root determines how resource paths resolve. Resource
references are stored relative to the project root, so scenes can move between
project folders without rewriting their internal paths. Opening a scene
discovers the nearest `g.project.json` at or above it and uses that project
folder automatically:

```bash
g-editor levels/labyrinth/level.scene.json
```

For a standalone scene outside a project, its containing folder remains the
default asset root. Use `--assets` only to override discovery explicitly:

```bash
g-editor external/level.scene.json --assets .
```

Launching without a scene opens the project's configured
`export.startup_scene` when present:

```bash
cd my-game
g-editor
```

You can also pass the project directory directly:

```bash
g-editor my-game
```

If the project has no startup scene, the editor opens a new unsaved scene
instead.

## Author a scene

1. Create objects in the hierarchy or drag image assets into the viewport.
2. Use the Inspector to change transforms and renderer/collider properties.
3. Use Layers for world content and UI Views for menus and overlays.
4. Add project `.ttf` or `.otf` fonts through the typed font fields.
5. Use Play to test and Stop to return to authored state.
6. Save the scene.

Editor Play uses temporary runtime state; do not treat gameplay changes as a
replacement for editing the saved document.

## Add reusable Python logic

Use **Assets > Create > Python Script** or **Add Component > Scripts >
New Script**. The editor registers the module in `g.project.json`.

```python
from g import Script, scene_component


@scene_component("my_game.Player")
class Player(Script):
    speed: float = 180.0

    def update(self, delta_time: float) -> None:
        self.game_object.x += (
            self.input.get_axis("x") * self.speed * delta_time
        )
```

Public annotated fields appear in the Inspector and participate in
serialization. The registration ID should remain stable after scenes use it.

For behavior owned by a UI view, create an **Empty UI Script** instead:

```python
from g import Button, UIScript, scene_ui_script


@scene_ui_script("my_game.MainMenu")
class MainMenu(UIScript):
    def on_load(self) -> None:
        play = self.require_widget_by_name("Play", Button)
        play.on_click = self.start_game

    def start_game(self) -> None:
        self.game.scenes.switch("game")
```

UI scripts follow view load, enter, pause, resume, exit, and unload events.
Widget references use stable element IDs rather than hierarchy traversal.

For behavior and custom drawing owned by one GUI element, create an
**Empty UI Element Script**. Attach it to the selected element in the
Inspector. Its `draw()` method receives a cached `UIDraw` canvas whose origin
is the element's lower-left corner:

```python
from g import UIDraw, UIElementScript, scene_ui_element_script


@scene_ui_element_script("my_game.HealthHUD")
class HealthHUD(UIElementScript):
    hearts: int = 3

    def on_load(self) -> None:
        self.heart = self.resources.load_image("sprites/heart.png")

    def draw(self, canvas: UIDraw) -> None:
        for index in range(self.hearts):
            canvas.image(self.heart, index * 20, 0, 16, 16)
```

Element scripts can also issue local rectangle, circle, line, and text
commands. The resulting drawables follow the element's visibility, opacity,
transforms, layer, and scroll clipping.

## Layout UI

UI dimensions and offsets use the project's virtual pixels. Canvas children
can anchor horizontally to left, center, right, or stretch, and vertically to
bottom, center, top, or stretch. A stretched axis uses the element's margins
as edge insets; a non-stretched axis can use automatic content size or a fixed
size.

Use Vertical and Horizontal layouts for menus and rows, Overlay for elements
sharing an area, and Grid for slot-based interfaces. Flow-layout children can
expand into remaining main-axis space and independently stretch across the
other axis. Minimum sizes, grow weights, and visual transform fields are
available under the Inspector's advanced or collapsed sections.

!!! warning "Project trust"
    Loading project scripts imports Python modules and executes their code
    with your user permissions. Only trust projects you would otherwise run.
    The editor's trust prompt is consent, not a sandbox.

For loading and distributing the result, see
[persistence and exporting](../guides/persistence.md). The
[editor reference](../guides/editor.md) covers the complete workspace,
selection, assets, components, animation, Play mode, and export.
