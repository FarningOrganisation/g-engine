import unittest

from pyglet.window import key

from g import (
    Button,
    CanvasLayout,
    Checkbox,
    CheckboxStyle,
    Dropdown,
    DropdownStyle,
    FontStyle,
    Game,
    GridLayout,
    HBox,
    Key,
    Label,
    ListView,
    MouseButton,
    Panel,
    ProgressBar,
    ScrollView,
    Scene,
    Slider,
    StackLayout,
    ButtonStyle,
    UITheme,
    TextInput,
    Toggle,
    UIImage,
    UIFade,
    UISlide,
    UIScript,
    UIElementScript,
    UIDraw,
    UIView,
    VBox,
    Widget,
)
from g.resources import Image


class GUIWidgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game(400, 300)
        self.gui = self.game.scenes.current.gui

    def test_scene_has_default_gui_view(self) -> None:
        label = self.gui.add(Label("Score"))

        self.assertIs(label.parent, self.gui.default.root)
        self.assertIs(label.view, self.gui.default)
        self.assertIs(self.gui.current, self.gui.default)

    def test_container_children_use_nested_content_groups(self) -> None:
        grandchild = Widget(layer=9)
        child = Panel(layer=-3)
        child.add(grandchild)
        parent = Panel(layer=7)
        parent.add(child)

        self.gui.add(parent)

        parent_base = self.gui.default.group_for(
            7,
            self.gui.default.root._content_group,
        )
        child_base = self.gui.default.group_for(
            -3,
            parent._content_group,
        )
        self.assertIsNotNone(parent._content_group)
        self.assertIs(parent._content_group.parent, parent_base)
        self.assertIsNotNone(child._content_group)
        self.assertIs(child._content_group.parent, child_base)
        self.assertIs(
            grandchild._script_group.parent,
            child._content_group,
        )

    def test_font_style_applies_to_all_text_widgets(self) -> None:
        font_style = FontStyle(bold=True, italic=True, stretch=True)
        label = self.gui.add(Label("Label", font_style=font_style))
        button = self.gui.add(
            Button("Button", style=ButtonStyle(font_style=font_style))
        )
        checkbox = self.gui.add(
            Checkbox(
                "Checkbox",
                style=CheckboxStyle(font_style=font_style),
            )
        )
        dropdown = self.gui.add(
            Dropdown(
                ["Option"],
                style=DropdownStyle(font_style=font_style),
            )
        )
        text_input = self.gui.add(
            TextInput("Input", font_style=font_style)
        )

        labels = [
            label._label,
            button._label,
            checkbox._label,
            dropdown._label,
            dropdown._arrow,
            *dropdown._option_labels,
        ]
        for rendered in labels:
            assert rendered is not None
            self.assertEqual(
                rendered.document.get_style("weight"),
                "bold",
            )
            self.assertTrue(
                rendered.document.get_style("italic")
            )
            self.assertTrue(
                rendered.document.get_style("stretch")
            )
        assert text_input._entry is not None
        document = text_input._entry._doc
        self.assertEqual(document.get_style("weight"), "bold")
        self.assertTrue(document.get_style("italic"))
        self.assertTrue(document.get_style("stretch"))

    def test_ui_script_follows_view_lifecycle_and_updates_while_scene_paused(
        self,
    ) -> None:
        events: list[str] = []
        paused = [True]

        class TrackingUIScript(UIScript):
            def on_load(self) -> None:
                events.append("load")

            def on_enter(self, previous: UIView | None) -> None:
                del previous
                events.append("enter")

            def on_pause(self) -> None:
                events.append("pause")

            def on_resume(self) -> None:
                events.append("resume")

            def on_exit(self, next_view: UIView | None) -> None:
                del next_view
                paused[0] = False

            def update(self, delta_time: float) -> None:
                del delta_time
                events.append("update")

        self.gui.default.add_script(TrackingUIScript())
        pause = self.gui.register(
            "pause",
            UIView(pauses_scene=True),
        )
        pause.add_script(TrackingUIScript())

        self.gui.push("pause")
        self.game.scenes.current._update(0.1)
        self.gui.pop()

        self.assertEqual(
            events,
            ["load", "pause", "load", "enter", "update", "resume"],
        )
        self.assertFalse(paused[0])
        self.assertIs(self.gui.current, self.gui.default)

    def test_removing_widget_unmounts_its_drawables(self) -> None:
        button = self.gui.add(Button("Remove"))
        self.gui.default._layout()

        self.gui.remove(button)

        self.assertIsNone(button.parent)
        self.assertFalse(button.visible_in_hierarchy)
        background = button._background
        if background is None:
            self.fail("button background was not created")
        self.assertFalse(background.visible)
        self.assertIsNone(self.gui._target_at(button.x, button.y))

    def test_removed_menu_does_not_receive_space_after_start(self) -> None:
        clicks: list[str] = []
        menu = Panel(width=400, height=300)

        def start() -> None:
            clicks.append("start")
            self.gui.remove(menu)

        button = Button("Start", on_click=start)
        menu.add(VBox(button, width=400, height=300))
        self.gui.add(menu)
        self.gui.default._layout()
        x = button.x + button.width / 2
        y = button.y + button.height / 2

        self.gui.on_mouse_motion(x, y, 0, 0)
        self.gui.on_mouse_press(x, y, MouseButton.LEFT, 0)
        self.gui.on_mouse_release(x, y, MouseButton.LEFT, 0)

        press_handled = self.gui.on_key_press(key.SPACE, 0)
        release_handled = self.gui.on_key_release(key.SPACE, 0)
        self.assertFalse(press_handled)
        self.assertFalse(release_handled)
        self.game._handle_key_press(key.SPACE, 0)
        self.game.input._begin_frame()
        self.assertTrue(self.game.input.key_just_pressed(Key.SPACE))
        self.game._handle_key_release(key.SPACE, 0)
        self.assertEqual(clicks, ["start"])
        self.assertFalse(button.focused)
        self.assertFalse(button.hovered)
        self.assertIsNone(self.gui._focused)
        self.assertIsNone(self.gui._hovered)
        self.assertIsNone(self.gui._captured)

    def test_removing_pressed_widget_cancels_input_before_readding(self) -> None:
        for keyboard in (False, True):
            with self.subTest(keyboard=keyboard):
                clicks: list[str] = []
                button = self.gui.add(
                    Button("Remove", lambda: clicks.append("click"))
                )
                self.gui.default._layout()
                x = button.x + button.width / 2
                y = button.y + button.height / 2
                self.gui.on_mouse_motion(x, y, 0, 0)
                if keyboard:
                    self.gui.on_key_press(key.TAB, 0)
                    self.gui.on_key_press(key.SPACE, 0)
                else:
                    self.gui.on_mouse_press(x, y, MouseButton.LEFT, 0)

                self.gui.remove(button)

                self.assertIsNone(self.gui._focused)
                self.assertIsNone(self.gui._hovered)
                self.assertIsNone(self.gui._captured)
                self.assertFalse(button.pressed)
                self.assertFalse(button._capturing_pointer)
                self.assertFalse(button.focused)
                self.assertFalse(button.hovered)
                self.assertFalse(
                    self.gui.on_mouse_drag(x, y, 1, 1, MouseButton.LEFT, 0)
                )
                self.gui.add(button)
                self.gui.default._layout()
                self.gui.on_mouse_release(x, y, MouseButton.LEFT, 0)
                self.gui.on_key_release(key.SPACE, 0)
                self.assertEqual(clicks, [])
                self.gui.remove(button)

    def test_removing_unrelated_widget_preserves_input_state(self) -> None:
        button = self.gui.add(Button("Keep"))
        other = self.gui.default.root.add_at(Label("Remove"), 0, 0)
        self.gui.default._layout()
        x = button.x + button.width / 2
        y = button.y + button.height / 2
        self.gui.on_mouse_motion(x, y, 0, 0)
        self.gui.on_mouse_press(x, y, MouseButton.LEFT, 0)

        self.gui.remove(other)

        self.assertIs(self.gui._focused, button)
        self.assertIs(self.gui._hovered, button)
        self.assertIs(self.gui._captured, button)
        self.assertTrue(button.focused)
        self.assertTrue(button.hovered)
        self.assertTrue(button.pressed)

    def test_removing_text_input_clears_entry_focus(self) -> None:
        text_input = TextInput("Keep")
        menu = self.gui.add(Panel())
        menu.add(text_input)
        self.gui.on_key_press(key.TAB, 0)
        self.assertTrue(text_input.focused)

        menu.remove(text_input)

        self.assertFalse(text_input.focused)
        assert text_input._entry is not None
        self.assertFalse(text_input._entry.focus)
        self.assertFalse(self.gui.on_text("changed"))
        self.assertFalse(self.gui.on_text_motion(key.MOTION_BACKSPACE))
        self.assertEqual(text_input.text, "Keep")

    def test_ui_element_script_uses_local_coordinates_and_lifecycle(
        self,
    ) -> None:
        events: list[str] = []

        class TrackingElementScript(UIElementScript):
            draw_shape = True

            def on_attach(self) -> None:
                events.append("attach")

            def on_load(self) -> None:
                events.append("load")

            def update(self, delta_time: float) -> None:
                events.append(f"update:{delta_time}")

            def draw(self, canvas: UIDraw) -> None:
                events.append("draw")
                if self.draw_shape:
                    canvas.rect(5, 7, 10, 12, (255, 0, 0, 128))

            def on_unload(self) -> None:
                events.append("unload")

            def on_detach(self) -> None:
                events.append("detach")

        label = self.gui.default.root.add_at(
            Label("", width=30, height=20),
            20,
            30,
        )
        label.offset_x = 3
        label.opacity = 128
        script = label.add_script(TrackingElementScript())

        self.gui._update(0.25)
        self.gui.default._draw()

        context = label._script_draw_contexts[script]
        drawable = context._entries[0].drawable
        self.assertEqual(drawable.position, (28, 37))
        self.assertEqual(drawable.opacity, 64)
        self.assertEqual(
            events,
            ["attach", "load", "update:0.25", "draw"],
        )

        script.draw_shape = False
        self.gui.default._draw()
        self.assertFalse(drawable.visible)
        self.gui.remove(label)
        label.remove_script(script)
        self.assertEqual(events[-2:], ["unload", "detach"])

    def test_canvas_anchors_center_a_vbox(self) -> None:
        first = Button("First", width=100, height=30)
        second = Button("Second", width=120, height=40)
        column = VBox(
            first,
            second,
            spacing=10,
            horizontal_anchor="center",
            vertical_anchor="center",
        )
        canvas = CanvasLayout()
        canvas.add(column)
        view = self.gui.register(
            "menu",
            UIView(canvas),
        )
        self.gui.replace("menu")

        view._layout()

        self.assertEqual(column.width, 120)
        self.assertEqual(column.height, 80)
        self.assertEqual(first.y - second.y, 50)
        self.assertEqual(first.x + first.width / 2, 200)
        self.assertEqual(second.x + second.width / 2, 200)

    def test_canvas_stretch_anchors_use_margins_as_edge_insets(self) -> None:
        panel = Panel(
            height=40,
            horizontal_anchor="stretch",
            vertical_anchor="top",
            margin=(10, 0, 20, 15),
        )
        canvas = CanvasLayout(panel)

        canvas.arrange(0, 0, 400, 300)

        self.assertEqual(panel.bounds, (10, 245, 380, 285))

    def test_hbox_and_grid_layout_arrange_children(self) -> None:
        left = Label("L", width=20, height=10)
        right = Label("R", width=30, height=10)
        row = HBox(left, right, spacing=5)
        row.arrange(0, 0, 100, 20)
        self.assertEqual(right.x - (left.x + left.width), 5)

        widgets = [Label(str(index)) for index in range(4)]
        grid = GridLayout(*widgets, columns=2, row_spacing=4, column_spacing=6)
        grid.arrange(0, 0, 106, 104)
        self.assertEqual(widgets[1].x - (widgets[0].x + widgets[0].width), 6)
        self.assertEqual(widgets[0].y - (widgets[2].y + widgets[2].height), 4)

    def test_flow_layout_expand_and_cross_axis_stretch_are_independent(
        self,
    ) -> None:
        fixed = Label("Fixed", width=20, height=10)
        flexible = Label(
            "Flexible",
            width=20,
            height=10,
            expand=True,
            stretch=True,
            margin=(5, 2, 7, 3),
        )
        column = VBox(fixed, flexible)

        column.arrange(0, 0, 100, 100)

        self.assertEqual(flexible.width, 88)
        self.assertEqual(flexible.height, 85)
        self.assertEqual(flexible.x, 5)
        self.assertEqual(flexible.y, 2)

    def test_canvas_layout_free_positions_widgets(self) -> None:
        panel = Label("Panel", width=120, height=40)
        button = Button("Start", width=180, height=48)
        canvas = CanvasLayout()
        canvas.add_at(panel, 25, 35)
        canvas.add_at(button, 200, 100)

        canvas.arrange(0, 0, 400, 300)
        canvas.set_position(panel, 50, 60)
        canvas.arrange(0, 0, 400, 300)

        self.assertEqual((panel.x, panel.y), (50, 60))
        self.assertEqual((button.x, button.y), (200, 100))
        self.assertEqual(canvas.position_of(panel), (50, 60))

    def test_panel_positions_and_routes_input_to_nested_children(self) -> None:
        clicks: list[str] = []
        panel = Panel(width=240, height=140)
        button = panel.add_at(
            Button("Start", lambda: clicks.append("click")),
            20,
            30,
        )
        canvas = CanvasLayout(panel)
        canvas.set_position(panel, 40, 50)
        view = self.gui.register("nested", UIView(canvas))
        self.gui.replace("nested")
        view._layout()

        self.assertEqual((button.x, button.y), (60, 80))
        self.gui.on_mouse_press(70, 90, MouseButton.LEFT, 0)
        self.gui.on_mouse_release(70, 90, MouseButton.LEFT, 0)

        self.assertEqual(clicks, ["click"])
        self.assertIs(button.parent, panel)

    def test_button_click_is_routed_and_not_exposed_as_game_input(self) -> None:
        clicks: list[str] = []
        button = self.gui.add(Button("Start", lambda: clicks.append("click")))
        self.gui.default._layout()
        x = button.x + button.width / 2
        y = button.y + button.height / 2

        self.game._handle_mouse_press(x, y, MouseButton.LEFT, 0)
        self.game._handle_mouse_release(x, y, MouseButton.LEFT, 0)

        self.assertEqual(clicks, ["click"])
        self.assertFalse(self.game.input.pressed(MouseButton.LEFT))

    def test_toggle_and_slider_dispatch_changes(self) -> None:
        toggles: list[bool] = []
        values: list[float] = []
        toggle = self.gui.add(Toggle("Music", on_change=toggles.append))
        slider = self.gui.add(
            Slider(0, 100, 50, values.append, width=200, height=24)
        )
        self.gui.default._layout()

        toggle_x = toggle.x + toggle.width / 2
        toggle_y = toggle.y + toggle.height / 2
        self.gui.on_mouse_press(toggle_x, toggle_y, MouseButton.LEFT, 0)
        self.gui.on_mouse_release(toggle_x, toggle_y, MouseButton.LEFT, 0)

        slider_y = slider.y + slider.height / 2
        self.gui.on_mouse_press(slider.x, slider_y, MouseButton.LEFT, 0)
        self.gui.on_mouse_drag(
            slider.x + slider.width,
            slider_y,
            slider.width,
            0,
            MouseButton.LEFT,
            0,
        )
        self.gui.on_mouse_release(
            slider.x + slider.width,
            slider_y,
            MouseButton.LEFT,
            0,
        )

        self.assertEqual(toggles, [True])
        self.assertEqual(slider.value, 100)
        self.assertEqual(values[-1], 100)

    def test_progress_bar_clamps_and_resizes_fill(self) -> None:
        progress = self.gui.add(ProgressBar(0, 100, 25, width=200))
        self.gui.default._layout()

        fill = progress._fill
        if fill is None:
            self.fail("progress fill was not created")
        self.assertEqual(fill.width, 50)

        progress.value = 150

        self.assertEqual(progress.value, 100)
        self.assertEqual(fill.width, 200)

    def test_ui_image_supports_all_fit_modes(self) -> None:
        image = Image.solid(100, 50, (255, 255, 255))
        widget = self.gui.add(
            UIImage(image, fit="contain", width=200, height=200)
        )
        self.gui.default._layout()
        sprite = widget._sprite
        if sprite is None:
            self.fail("image sprite was not created")
        self.assertEqual((sprite.scale_x, sprite.scale_y), (2, 2))

        widget.fit = "cover"
        widget._sync_drawables()
        self.assertEqual((sprite.scale_x, sprite.scale_y), (4, 4))

        widget.fit = "stretch"
        widget._sync_drawables()
        self.assertEqual((sprite.scale_x, sprite.scale_y), (2, 4))

        widget.fit = "native"
        widget._sync_drawables()
        self.assertEqual((sprite.scale_x, sprite.scale_y), (1, 1))

    def test_checkbox_dispatches_pointer_and_keyboard_changes(self) -> None:
        values: list[bool] = []
        checkbox = self.gui.add(
            Checkbox("Music", on_change=values.append)
        )
        self.gui.default._layout()
        x = checkbox.x + checkbox.width / 2
        y = checkbox.y + checkbox.height / 2

        self.gui.on_mouse_press(x, y, MouseButton.LEFT, 0)
        self.gui.on_mouse_release(x, y, MouseButton.LEFT, 0)
        self.gui.on_key_release(key.SPACE, 0)

        self.assertEqual(values, [True, False])
        self.assertFalse(checkbox.value)

    def test_dropdown_selects_pointer_and_keyboard_options(self) -> None:
        changes: list[tuple[int, str]] = []
        dropdown = self.gui.add(
            Dropdown(
                ["Low", "Medium", "High"],
                on_change=lambda index, value: changes.append(
                    (index, value)
                ),
            )
        )
        self.gui.default._layout()
        x = dropdown.x + dropdown.width / 2
        y = dropdown.y + dropdown.height / 2

        self.gui.on_mouse_press(x, y, MouseButton.LEFT, 0)
        self.gui.on_mouse_release(x, y, MouseButton.LEFT, 0)
        self.assertTrue(dropdown.open)
        self.gui.on_key_press(key.ESCAPE, 0)
        self.assertFalse(dropdown.open)
        self.gui.on_mouse_press(x, y, MouseButton.LEFT, 0)
        self.gui.on_mouse_release(x, y, MouseButton.LEFT, 0)
        left, bottom, right, top = dropdown._option_bounds(2)
        option_x, option_y = (left + right) / 2, (bottom + top) / 2
        self.gui.on_mouse_press(option_x, option_y, MouseButton.LEFT, 0)
        self.gui.on_mouse_release(option_x, option_y, MouseButton.LEFT, 0)

        self.assertEqual(dropdown.value, "High")
        self.assertEqual(changes, [(2, "High")])
        self.gui.on_key_press(key.UP, 0)
        self.assertEqual(dropdown.value, "Medium")

    def test_list_view_selects_arbitrary_widget_rows(self) -> None:
        selections: list[tuple[int, str]] = []
        first = Label("First", width=180, height=30)
        second = HBox(
            Label("Icon", width=40, height=30),
            Label("Second", width=140, height=30),
        )
        listing = self.gui.add(
            ListView(
                first,
                second,
                on_change=lambda index, item: selections.append(
                    (index, item.name)
                ),
                width=200,
                height=50,
            )
        )
        self.gui.default._layout()
        left, bottom, right, top = second.presented_bounds
        x, y = (left + right) / 2, (bottom + top) / 2

        self.gui.on_mouse_press(x, y, MouseButton.LEFT, 0)
        self.gui.on_mouse_release(x, y, MouseButton.LEFT, 0)

        self.assertEqual(listing.selected_index, 1)
        self.assertEqual(selections, [(1, "HBox")])

    def test_scroll_view_shows_and_drags_vertical_scrollbar(self) -> None:
        child = Label("Content", width=100, height=400)
        scroll = self.gui.add(
            ScrollView(child, width=120, height=100)
        )
        self.gui.default._layout()

        self.assertTrue(scroll.scrollbar_visible)
        track = scroll._scrollbar_track
        thumb = scroll._scrollbar_thumb
        if track is None or thumb is None:
            self.fail("scrollbar drawables were not created")
        self.assertTrue(track.visible)
        x = track.x + track.width / 2
        self.gui.on_mouse_press(x, scroll.y + 5, MouseButton.LEFT, 0)
        self.gui.on_mouse_release(x, scroll.y + 5, MouseButton.LEFT, 0)

        self.assertGreater(scroll.scroll_y, 0)

        fitting = self.gui.add(
            ScrollView(
                Label("Short", width=100, height=20),
                width=120,
                height=100,
            )
        )
        self.gui.default._layout()
        self.assertFalse(fitting.scrollbar_visible)

    def test_text_input_uses_pyglet_text_entry_and_focus(self) -> None:
        commits: list[str] = []
        text_input = self.gui.add(TextInput(on_commit=commits.append))
        self.gui.default._layout()
        x = text_input.x + 5
        y = text_input.y + text_input.height / 2

        self.game._handle_mouse_press(x, y, MouseButton.LEFT, 0)
        self.game._handle_text("a")
        self.game._handle_text("\n")

        self.assertEqual(text_input.text, "a")
        self.assertEqual(commits, ["a"])
        self.assertFalse(text_input.focused)

    def test_view_inherits_theme_and_widget_can_override_it(self) -> None:
        themed = ButtonStyle(
            background=(12, 34, 56),
            font_size=20,
            text_color=(10, 20, 30),
        )
        self.gui.theme = UITheme(button=themed)

        inherited = self.gui.add(Button("Inherited"))
        overridden = self.gui.add(
            Button("Override", style=ButtonStyle(background=(90, 80, 70)))
        )
        direct = self.gui.add(
            Button(
                "Direct",
                style=themed,
                font_size=32,
                text_color=(40, 50, 60),
            )
        )

        self.assertEqual(inherited.style, themed)
        self.assertEqual(overridden.style.background, (90, 80, 70))
        self.assertEqual(direct.style.background, themed.background)
        self.assertEqual(direct.style.font_size, 32)
        self.assertEqual(direct.style.text_color, (40, 50, 60))

    def test_widget_animation_updates_presentation_without_changing_layout(self) -> None:
        button = self.gui.add(Button("Animate"))
        self.gui.default._layout()
        layout_x = button.x

        handle = button.animate("entrance").to(
            1,
            offset_x=40,
            opacity=128,
        ).start()
        self.gui._update(0.5)

        self.assertEqual(button.x, layout_x)
        self.assertAlmostEqual(button.offset_x, 20)
        self.assertAlmostEqual(button.opacity, 192, delta=1)
        self.assertTrue(handle.running)

        button.animate("entrance").to(0, offset_x=10).start()
        self.gui._update(0)
        self.assertEqual(button.offset_x, 10)
        self.assertFalse(handle.running)

    def test_transformed_widget_uses_presented_bounds_for_hit_testing(self) -> None:
        clicks: list[str] = []
        canvas = CanvasLayout()
        button = canvas.add_at(
            Button(
                "Scaled",
                lambda: clicks.append("click"),
                width=100,
                height=40,
            ),
            100,
            100,
        )
        button.scale_x = 2
        button.offset_x = 30
        view = self.gui.register("transformed", UIView(canvas))
        self.gui.replace("transformed")
        view._layout()

        left, bottom, _, _ = button.presented_bounds
        self.gui.on_mouse_press(left + 2, bottom + 2, MouseButton.LEFT, 0)
        self.gui.on_mouse_release(left + 2, bottom + 2, MouseButton.LEFT, 0)

        self.assertEqual(clicks, ["click"])

    def test_hover_interaction_animation_uses_separate_channel(self) -> None:
        button = self.gui.add(Button("Hover"))
        self.gui.default._layout()
        x = button.x + button.width / 2
        y = button.y + button.height / 2

        self.gui.on_mouse_motion(x, y, 0, 0)
        self.gui._update(0.12)

        self.assertAlmostEqual(button.scale_x, 1.04)

    def test_scroll_view_clips_input_and_scrolls_oversized_content(self) -> None:
        child = Label("Content", width=100, height=300)
        scroll = ScrollView(child, width=100, height=100)
        self.gui.add(scroll)
        self.gui.default._layout()
        child_y = child.y

        x = scroll.x + scroll.width / 2
        y = scroll.y + scroll.height / 2
        handled = self.gui.on_mouse_scroll(x, y, 0, -1)

        self.assertTrue(handled)
        self.assertEqual(scroll.scroll_y, 32)
        self.gui.default._layout()
        self.assertEqual(child.y, child_y + 32)
        self.assertIsNone(scroll.hit_test(x, scroll.y - 1))

    def test_tab_focus_and_keyboard_activation(self) -> None:
        clicks: list[str] = []
        first = self.gui.add(Button("First", lambda: clicks.append("first")))
        second = self.gui.add(Button("Second", lambda: clicks.append("second")))
        self.gui.default._layout()

        self.gui.on_key_press(key.TAB, 0)
        self.assertTrue(first.focused)
        self.gui.on_key_press(key.TAB, 0)
        self.assertTrue(second.focused)
        self.gui.on_key_press(key.ENTER, 0)
        self.gui.on_key_release(key.ENTER, 0)

        self.assertEqual(clicks, ["second"])

    def test_ui_scale_affects_layout_drawing_and_hit_testing(self) -> None:
        self.gui.scale = 2
        clicks: list[str] = []
        button = self.gui.add(Button("Scaled", lambda: clicks.append("click")))
        self.gui.default._layout()
        left, bottom, right, top = button.presented_bounds

        self.gui.on_mouse_press(
            (left + right) / 2,
            (bottom + top) / 2,
            MouseButton.LEFT,
            0,
        )
        self.gui.on_mouse_release(
            (left + right) / 2,
            (bottom + top) / 2,
            MouseButton.LEFT,
            0,
        )

        self.assertEqual(self.gui.default.root.width, 200)
        self.assertEqual(clicks, ["click"])


class GUIViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game(400, 300)
        self.gui = self.game.scenes.current.gui
        self.menu = self.gui.register("menu", UIView())
        self.dialog = self.gui.register(
            "dialog",
            UIView(
                shows_below=True,
                blocks_input_below=True,
                pauses_scene=True,
            ),
        )

    def test_push_and_pop_manage_visible_views_and_scene_pause(self) -> None:
        self.gui.replace("menu")
        self.gui.push("dialog")

        self.assertEqual(self.gui.visible_views, (self.menu, self.dialog))
        self.assertTrue(self.gui.pauses_scene)

        popped = self.gui.pop()

        self.assertIs(popped, self.dialog)
        self.assertIs(self.gui.current, self.menu)
        self.assertFalse(self.gui.pauses_scene)

    def test_require_widget_by_name_checks_name_and_type(self) -> None:
        label = Label("Sword")
        label.name = "Item Name"
        view = self.gui.register("items", UIView(label))

        self.assertIs(
            view.require_widget_by_name("Item Name", Label),
            label,
        )
        self.assertIs(
            view.get_widget_by_name("Item Name", Label),
            label,
        )
        self.assertIs(
            view.require_widget_by_id(label.id, Label),
            label,
        )
        self.assertIs(
            view.get_widget_by_id(label.id, Label),
            label,
        )
        with self.assertRaisesRegex(
            LookupError,
            "items requires named Button 'Item Name'",
        ):
            view.require_widget_by_name("Item Name", Button)
        with self.assertRaisesRegex(
            LookupError,
            "items requires named Label 'Missing'",
        ):
            view.require_widget_by_name("Missing", Label)

    def test_escape_does_not_navigate_gui_views(self) -> None:
        self.gui.replace("menu")

        self.game._handle_key_press(key.ESCAPE, 0)
        self.game.input._begin_frame()

        self.assertIs(self.gui.current, self.menu)
        self.assertTrue(self.game.input.key_just_pressed(Key.ESCAPE))

        self.gui.push("dialog")

        self.assertTrue(self.gui.on_key_press(key.ESCAPE, 0))
        self.assertIs(self.gui.current, self.dialog)

    def test_invalid_native_key_events_do_not_raise_or_stick_keys(self) -> None:
        releases: list[Key] = []
        self.game.on_key_up(lambda released, modifiers: releases.append(released))
        self.game._handle_key_press(key.ESCAPE, 0)
        self.assertTrue(self.game.input.key_pressed(Key.ESCAPE))

        self.game._handle_key_press(None, 0)
        self.game._handle_key_release(None, 0)
        self.game.input._begin_frame()

        self.assertFalse(self.game.input.key_pressed(Key.ESCAPE))
        self.assertTrue(self.game.input.key_just_released(Key.ESCAPE))
        self.assertEqual(releases, [Key.ESCAPE])

    def test_opening_menu_clears_held_gameplay_keys(self) -> None:
        self.game._handle_key_press(key.ESCAPE, 0)
        self.assertTrue(self.game.input.key_pressed(Key.ESCAPE))
        self.gui.add_menu("pause", Label("Paused"))

        self.gui.open_menu("pause")

        self.assertFalse(self.game.input.key_pressed(Key.ESCAPE))

    def test_game_gui_tracks_current_scene(self) -> None:
        first_gui = self.game.gui
        second = self.game.scenes.add("second", Scene())

        self.game.scenes.switch("second")

        self.assertIs(self.game.gui, second.gui)
        self.assertIsNot(self.game.gui, first_gui)

    def test_game_gui_rejects_headless_scene(self) -> None:
        headless = Game(400, 300, presentation_enabled=False)

        with self.assertRaisesRegex(RuntimeError, "presentation is disabled"):
            _ = headless.gui

    def test_menu_defaults_cover_pause_and_block_until_closed(self) -> None:
        content = VBox(Label("Pong"), Button("Play"))
        menu = self.gui.add_menu(
            "Main Menu",
            content,
            start=True,
        )

        self.assertIs(self.gui.current, menu)
        self.assertIsInstance(menu.root, Panel)
        self.assertFalse(menu.shows_below)
        self.assertTrue(menu.blocks_input_below)
        self.assertTrue(menu.pauses_below)
        self.assertTrue(menu.pauses_scene)
        self.assertEqual(self.gui.visible_views, (menu,))
        menu._layout()
        self.assertEqual(
            (menu.root.x, menu.root.y, menu.root.width, menu.root.height),
            (0, 0, 400, 300),
        )
        self.assertEqual(
            (
                content.x + content.width / 2,
                content.y + content.height / 2,
            ),
            (200, 150),
        )
        self.assertTrue(self.gui.on_mouse_motion(0, 0, 0, 0))
        self.assertTrue(
            self.gui.on_mouse_release(0, 0, MouseButton.LEFT, 0)
        )
        self.assertTrue(
            self.gui.on_mouse_drag(
                0, 0, 1, 1, MouseButton.LEFT, 0
            )
        )
        self.assertTrue(self.gui.on_mouse_scroll(0, 0, 0, -1))
        self.assertTrue(self.gui.on_key_press(key.SPACE, 0))
        self.assertTrue(self.gui.on_key_release(key.SPACE, 0))
        self.assertTrue(self.gui.on_text("blocked"))
        self.assertTrue(self.gui.on_text_motion(key.MOTION_BACKSPACE))
        self.game._handle_key_press(key.SPACE, 0)
        self.game.input._begin_frame()
        self.assertFalse(self.game.input.key_just_pressed(Key.SPACE))

        closed = self.gui.close_menu()

        self.assertIs(closed, menu)
        self.assertIs(self.gui.current, self.gui.default)
        self.assertFalse(self.gui.pauses_scene)
        self.game._handle_key_press(key.SPACE, 0)
        self.game.input._begin_frame()
        self.assertTrue(self.game.input.key_just_pressed(Key.SPACE))

    def test_menu_can_leave_scene_visible_and_reopen(self) -> None:
        menu = self.gui.add_menu(
            "Inventory",
            Label("Items"),
            background=None,
            shows_below=True,
            pauses_scene=False,
        )

        self.gui.open_menu("Inventory")

        self.assertIsInstance(menu.root, StackLayout)
        self.assertNotIsInstance(menu.root, Panel)
        self.assertEqual(
            self.gui.visible_views,
            (self.gui.default, menu),
        )
        self.assertFalse(self.gui.pauses_scene)
        self.gui.close_menu()

    def test_menu_navigation_rejects_non_menu_views(self) -> None:
        with self.assertRaisesRegex(ValueError, "not a menu"):
            self.gui.open_menu("menu")
        with self.assertRaisesRegex(RuntimeError, "not a menu"):
            self.gui.close_menu()

    def test_fade_switches_view_at_midpoint(self) -> None:
        transition = UIFade(duration=1)

        self.gui.replace("menu", transition=transition)
        self.gui._update(0.25)
        self.assertIs(self.gui.current, self.gui.default)
        self.assertEqual(transition.overlay_color, (0, 0, 0, 128))

        self.gui._update(0.25)
        self.assertIs(self.gui.current, self.menu)
        self.assertEqual(transition.overlay_color, (0, 0, 0, 255))

        self.gui._update(0.5)
        self.assertIsNone(self.gui.transition)

    def test_slide_offsets_outgoing_and_incoming_views(self) -> None:
        transition = UISlide("left", duration=1)

        self.gui.replace("menu", transition=transition)
        self.gui._update(0.25)
        self.assertEqual(self.gui.current.offset_x, -200)

        self.gui._update(0.25)
        self.assertIs(self.gui.current, self.menu)
        self.assertEqual(self.menu.offset_x, 400)

        self.gui._update(0.5)
        self.assertEqual(self.menu.offset_x, 0)

    def test_pausing_gui_stops_scene_update_but_transition_advances(self) -> None:
        updates: list[float] = []

        class UpdatingScene(Scene):
            def update(self, delta_time: float) -> None:
                updates.append(delta_time)

        scene = self.game.scenes.add("updating", UpdatingScene())
        self.game.scenes.switch("updating")
        scene.gui.register(
            "pause",
            UIView(
                shows_below=True,
                blocks_input_below=True,
                pauses_scene=True,
            ),
        )
        scene.gui.push("pause", transition=UIFade(0.5))

        self.game._update(0.25)

        self.assertEqual(updates, [])
        self.assertIs(scene.gui.current, scene.gui.get("pause"))


if __name__ == "__main__":
    unittest.main()
