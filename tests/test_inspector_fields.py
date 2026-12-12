from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import ClassVar, assert_type
import unittest
from unittest.mock import Mock, patch

import g
from g_editor.state import EditorState
from g import (
    Animation,
    AssetPath,
    DataAsset,
    DataAssetType,
    DataAssetRef,
    Font,
    Game,
    GameObject,
    Image,
    ParticleEffectDefinition,
    SceneSerializer,
    Script,
    Sound,
    UIScript,
    Vec2,
    fields,
)
from g.fields import InspectorField, inspector_fields
from g.persistence import SceneFormatError, scene_types


class InspectorFieldTests(unittest.TestCase):
    def test_field_declarations_use_fields_namespace(self) -> None:
        self.assertIsNotNone(fields.value)
        self.assertIsNotNone(fields.networked)
        self.assertIsNotNone(fields.data_asset)
        self.assertIsNotNone(fields.game_object)
        self.assertIsNotNone(fields.script)
        self.assertIsNotNone(fields.image)
        self.assertIsNotNone(fields.animation)
        self.assertIsNotNone(fields.sound)
        self.assertIsNotNone(fields.font)
        self.assertIsNotNone(fields.particle)
        self.assertFalse(hasattr(g, "inspector_field"))
        self.assertFalse(hasattr(g, "network_field"))

    def test_metadata_is_optional_and_public_annotations_remain_exposed(self) -> None:
        class Behavior(Script):
            speed: float = fields.value(120.0, label="Run Speed", minimum=0, maximum=500, tooltip="Run speed.")
            direction: Vec2 = fields.value(Vec2(1, 2))
            settings: dict[str, int] = fields.value({"lives": 3})
            sound: AssetPath = fields.value(
                AssetPath("audio/hit.wav"),
                widget="asset",
            )
            title: str = "Player"
            active: bool = True
            _private: int = 2
            constant: ClassVar[int] = 5

            def __init__(self) -> None:
                super().__init__()
                self.runtime_reference = object()

        Behavior.__module__ = "inspector_fields_test"
        name = "inspector_fields_test.Behavior"
        scene_types.register_component(name, Behavior)
        try:
            codec = scene_types.component_codec_for_name(name)
            self.assertEqual(
                set(codec.fields),
                {"speed", "direction", "settings", "sound", "title", "active"},
            )
            state = EditorState()
            state.add_object("empty")
            state.add_component(name)
            state.set_component_value(0, "speed", 250.0)
            revision = state.revision
            for invalid in (-1.0, 501.0, float("nan")):
                with self.assertRaises(ValueError):
                    state.set_component_value(0, "speed", invalid)
            self.assertEqual(state.revision, revision)
            game = Game(320, 180)
            scene = SceneSerializer().restore(game, state.document, asset_root=".")
            behavior = scene.objects[0].require_component(Behavior)
            self.assertEqual(behavior.speed, 250)
            self.assertEqual(behavior.direction, Vec2(1, 2))
            self.assertEqual(behavior.settings, {"lives": 3})
            self.assertEqual(behavior.sound, "audio/hit.wav")
            self.assertIsInstance(behavior.sound, AssetPath)
            state.reset_component(0)
            template = scene_types.component_template(name)
            properties = template["properties"]
            assert isinstance(properties, dict)
            self.assertEqual(properties["speed"], 120)
            self.assertEqual(
                properties["sound"],
                {"$asset": "audio/hit.wav"},
            )
            first, second = Behavior(), Behavior()
            first.settings["lives"] = 0
            first.direction.x = 99
            self.assertEqual(second.settings, {"lives": 3})
            self.assertEqual(second.direction, Vec2(1, 2))
            self.assertEqual(Behavior.direction, Vec2(1, 2))
        finally:
            scene_types.unregister_module(Behavior.__module__)

    def test_asset_widget_is_available_to_ui_scripts(self) -> None:
        class Menu(UIScript):
            music: str = fields.value("", widget="asset")

        Menu.__module__ = "inspector_fields_ui_test"
        name = "inspector_fields_ui_test.Menu"
        scene_types.register_ui_script(name, Menu)
        try:
            field = inspector_fields(Menu)["music"]
            self.assertEqual(field.widget, "asset")
            template = scene_types.ui_script_template(name)
            self.assertEqual(
                template,
                {
                    "type": name,
                    "properties": {"music": "", "enabled": True},
                },
            )
        finally:
            scene_types.unregister_module(Menu.__module__)

    def test_data_asset_reference_can_require_a_specific_type(self) -> None:
        class Inventory(Script):
            item = fields.data_asset(
                "game.Item",
                default="items/potion.asset.json",
            )

        field = inspector_fields(Inventory)["item"]
        assert_type(Inventory().item, DataAsset | None)
        assert_type(
            fields.data_asset("game.Item", required=True),
            DataAsset,
        )

        self.assertEqual(field.data_asset_type, "game.Item")
        with self.assertRaisesRegex(
            ValueError,
            "dot-separated identifier",
        ):
            fields.data_asset("Item Type")

    def test_data_asset_field_eagerly_loads_and_preserves_reference(
        self,
    ) -> None:
        class Inventory(Script):
            item = fields.data_asset(
                "game.Item",
                default="items/potion.asset.json",
                required=True,
            )

        Inventory.__module__ = "loaded_data_asset_field_test"
        component_type = "loaded_data_asset_field_test.Inventory"
        scene_types.register_component(component_type, Inventory)
        try:
            with TemporaryDirectory() as directory:
                root = Path(directory)
                items = root / "items"
                items.mkdir()
                asset_type = DataAssetType("game.Item", "Item")
                asset_type.write(root / "item.asset-type.json")
                DataAsset.create(asset_type).write(
                    items / "potion.asset.json"
                )
                state = EditorState()
                state.asset_root = root
                state.add_object("empty")
                state.add_component(component_type)

                scene = SceneSerializer().restore(
                    Game(320, 180),
                    state.document,
                    asset_root=root,
                )
                inventory = scene.objects[0].require_component(Inventory)

                self.assertIsInstance(inventory.item, DataAsset)
                assert inventory.item is not None
                self.assertEqual(inventory.item.type_id, "game.Item")
                captured = SceneSerializer().capture(
                    scene,
                    asset_root=root,
                )
                object_layer = next(
                    layer
                    for layer in captured.layers
                    if isinstance(layer.get("objects"), list)
                )
                properties = object_layer["objects"][0]["components"][0][
                    "properties"
                ]
                assert isinstance(properties, dict)
                self.assertEqual(
                    properties["item"],
                    {"$data_asset": "items/potion.asset.json"},
                )
        finally:
            scene_types.unregister_module(Inventory.__module__)

    def test_scene_reference_helpers_resolve_objects_and_scripts(
        self,
    ) -> None:
        class Target(Script):
            pass

        class Consumer(Script):
            target: GameObject | None = fields.game_object(required=True)
            behavior: Target | None = fields.script(
                Target,
                required=True,
            )

        Target.__module__ = "reference_fields_test"
        Consumer.__module__ = "reference_fields_test"
        target_type = "reference_fields_test.Target"
        consumer_type = "reference_fields_test.Consumer"
        scene_types.register_component(target_type, Target)
        scene_types.register_component(consumer_type, Consumer)
        try:
            state = EditorState()
            consumer_record = state.add_object("empty")
            consumer_record["name"] = "Consumer"
            state.add_component(consumer_type)
            state.select(None)
            target_record = state.add_object("empty")
            target_record["name"] = "Target"
            state.add_component(target_type)
            state.select(str(consumer_record["id"]))
            state.set_component_value(
                0,
                "target",
                {"$object": str(target_record["id"])},
            )
            state.set_component_value(
                0,
                "behavior",
                {"$object": str(target_record["id"])},
            )

            scene = SceneSerializer().restore(
                Game(320, 180),
                state.document,
                asset_root=".",
            )
            consumer = scene.objects[0].require_component(Consumer)
            target = scene.objects[1]

            self.assertIs(consumer.target, target)
            self.assertIs(
                consumer.behavior,
                target.require_component(Target),
            )
            captured = SceneSerializer().capture(
                scene,
                asset_root=".",
            )
            object_layer = next(
                layer
                for layer in captured.layers
                if isinstance(layer.get("objects"), list)
            )
            properties = object_layer["objects"][0]["components"][0][
                "properties"
            ]
            assert isinstance(properties, dict)
            expected = {"$object": str(target_record["id"])}
            self.assertEqual(properties["target"], expected)
            self.assertEqual(properties["behavior"], expected)
        finally:
            scene_types.unregister_module(Target.__module__)

    def test_required_reference_rejects_empty_scene_value(self) -> None:
        class RequiredTarget(Script):
            target: GameObject | None = fields.game_object(
                required=True,
            )

        RequiredTarget.__module__ = "required_reference_test"
        component_type = "required_reference_test.RequiredTarget"
        scene_types.register_component(component_type, RequiredTarget)
        try:
            state = EditorState()
            state.add_object("empty")
            state.add_component(component_type)

            with self.assertRaisesRegex(
                SceneFormatError,
                "required scene reference is empty",
            ):
                SceneSerializer().restore(
                    Game(320, 180),
                    state.document,
                    asset_root=".",
                )

            SceneSerializer().restore(
                Game(320, 180),
                state.document,
                asset_root=".",
                initialize_components=False,
            )
        finally:
            scene_types.unregister_module(RequiredTarget.__module__)

    def test_all_reference_helpers_report_missing_required_values(
        self,
    ) -> None:
        class Target(Script):
            pass

        class RequiredFields(Script):
            item = fields.data_asset("game.Item", required=True)
            target = fields.game_object(required=True)
            behavior = fields.script(Target, required=True)
            picture = fields.image(required=True)
            motion = fields.animation(required=True)
            audio = fields.sound(required=True)
            typeface = fields.font(required=True)
            effect = fields.particle(required=True)

        metadata = {
            name: field
            for name, field in inspector_fields(RequiredFields).items()
            if field.required
        }

        self.assertEqual(
            set(metadata),
            {
                "item",
                "target",
                "behavior",
                "picture",
                "motion",
                "audio",
                "typeface",
                "effect",
            },
        )
        for name, field in metadata.items():
            with self.subTest(name=name):
                self.assertTrue(field.required)
                self.assertTrue(
                    field.is_required_value_missing(field.default)
                )
        self.assertFalse(
            metadata["item"].is_required_value_missing(
                {"$data_asset": "item.asset.json"}
            )
        )
        self.assertFalse(
            metadata["target"].is_required_value_missing(
                {"$object": "player"}
            )
        )
        for name in (
            "picture",
            "motion",
            "audio",
            "typeface",
            "effect",
        ):
            with self.subTest(name=name, assigned=True):
                self.assertFalse(
                    metadata[name].is_required_value_missing(
                        {"$asset": "asset.file"}
                    )
                )
        with self.assertRaisesRegex(
            ValueError,
            "only supported for reference fields",
        ):
            fields.value(None, required=True)

    def test_required_helpers_infer_non_optional_types(self) -> None:
        class Target(Script):
            pass

        assert_type(fields.game_object(required=True), GameObject)
        assert_type(fields.script(Target, required=True), Target)
        assert_type(fields.image(required=True), Image)
        assert_type(fields.animation(required=True), Animation)
        assert_type(fields.sound(required=True), Sound)
        assert_type(fields.font(required=True), Font)
        assert_type(
            fields.particle(required=True),
            ParticleEffectDefinition,
        )

    def test_typed_asset_helpers_eagerly_load_and_preserve_paths(
        self,
    ) -> None:
        class Assets(Script):
            picture: Image | None = fields.image("picture.png")
            motion: Animation | None = fields.animation("motion.gif")
            audio: Sound | None = fields.sound("audio.ogg")
            typeface: Font | None = fields.font("typeface.ttf")
            effect: ParticleEffectDefinition | None = fields.particle(
                "effect.particle.json"
            )

        Assets.__module__ = "asset_fields_test"
        component_type = "asset_fields_test.Assets"
        scene_types.register_component(component_type, Assets)
        try:
            with TemporaryDirectory() as directory:
                root = Path(directory)
                state = EditorState()
                state.asset_root = root
                state.add_object("empty")
                state.add_component(component_type)
                game = Game(320, 180)
                loaded = {
                    "load_image": Mock(name="image"),
                    "load_animation": Mock(name="animation"),
                    "load_sound": Mock(name="sound"),
                    "load_font": Mock(name="font"),
                    "load_particle": Mock(name="particle"),
                }
                for path in (
                    "picture.png",
                    "motion.gif",
                    "audio.ogg",
                    "typeface.ttf",
                    "effect.particle.json",
                ):
                    (root / path).touch()
                with ExitStack() as stack:
                    for name, result in loaded.items():
                        stack.enter_context(
                            patch.object(
                                game.resources,
                                name,
                                return_value=result,
                            )
                        )
                    scene = SceneSerializer().restore(
                        game,
                        state.document,
                        asset_root=root,
                    )
                assets = scene.objects[0].require_component(Assets)

                self.assertIs(assets.picture, loaded["load_image"])
                self.assertIs(assets.motion, loaded["load_animation"])
                self.assertIs(assets.audio, loaded["load_sound"])
                self.assertIs(assets.typeface, loaded["load_font"])
                self.assertIs(assets.effect, loaded["load_particle"])
                captured = SceneSerializer().capture(
                    scene,
                    asset_root=root,
                )
                object_layer = next(
                    layer
                    for layer in captured.layers
                    if isinstance(layer.get("objects"), list)
                )
                properties = object_layer["objects"][0]["components"][0][
                    "properties"
                ]
                assert isinstance(properties, dict)
                self.assertEqual(
                    properties,
                    {
                        "picture": {"$asset": "picture.png"},
                        "motion": {"$asset": "motion.gif"},
                        "audio": {"$asset": "audio.ogg"},
                        "typeface": {"$asset": "typeface.ttf"},
                        "effect": {"$asset": "effect.particle.json"},
                        "enabled": True,
                    },
                )
        finally:
            scene_types.unregister_module(Assets.__module__)

    def test_inherited_fields_can_be_overridden(self) -> None:
        class Base(Script):
            speed: float = fields.value(10.0, tooltip="Base speed.")

        class Derived(Base):
            speed: float = fields.value(20.0, label="Derived Speed")

        class PlainOverride(Base):
            speed: float = 30

        self.assertEqual(inspector_fields(Derived)["speed"].default, 20)
        self.assertNotIn("speed", inspector_fields(PlainOverride))

    def test_vector_metadata_limits_apply_to_both_axes(self) -> None:
        from g.fields import validate_field_value

        field = InspectorField(Vec2(), minimum=-10, maximum=10)
        validate_field_value(field, {"$vec2": [3, -4]})
        for coordinates in ([11, 0], [0, -11], [0, float("inf")], [True, 0]):
            with self.assertRaises(ValueError):
                validate_field_value(field, {"$vec2": coordinates})

    def test_mask_metadata_bounds_names_and_groups(self) -> None:
        from g.fields import validate_field_value

        class Behavior(Script):
            layers: int = fields.value(
                0xFFFFFFFF, widget="mask", bit_names=("Player", "Terrain"),
                group="Filtering", group_expanded=False,
            )

        field = inspector_fields(Behavior)["layers"]
        self.assertEqual(field.bit_names, ("Player", "Terrain"))
        self.assertEqual(field.group, "Filtering")
        self.assertFalse(field.group_expanded)
        for value in (0, 1, 1 << 31, 0xFFFFFFFF):
            validate_field_value(field, value)
        for value in (-1, 1 << 32, True, 1.5):
            with self.assertRaises(ValueError):
                validate_field_value(field, value)
        with self.assertRaises(ValueError):
            InspectorField(0, bit_names=("",))
        with self.assertRaises(ValueError):
            InspectorField(0, bit_names=("x",) * 33)

    def test_property_metadata_uses_getter_docstring_without_replacing_property(self) -> None:
        class Behavior(Script):
            __inspector_fields__ = {"speed": fields.value(12.0)}

            @property
            def speed(self) -> float:
                """Movement speed in pixels per second."""
                return 12

        self.assertIsInstance(Behavior.speed, property)
        self.assertEqual(inspector_fields(Behavior)["speed"].tooltip, "Movement speed in pixels per second.")

    def test_metadata_rejects_invalid_configuration(self) -> None:
        for create in (
            lambda: InspectorField(0, minimum=float("nan")),
            lambda: InspectorField(0, minimum=5, maximum=2),
            lambda: InspectorField(0, label=""),
            lambda: InspectorField(0, choices=("a", "a")),
            lambda: InspectorField(0, optional_color=(256, 0, 0)),
        ):
            with self.assertRaises(ValueError):
                create()

    def test_all_builtin_editable_fields_come_from_component_source(self) -> None:
        for name in scene_types.component_types:
            codec = scene_types.component_codec_for_name(name)
            if codec.builtin:
                with self.subTest(component=name):
                    metadata = inspector_fields(codec.value_type)
                    template = scene_types.component_template(name)
                    properties = template["properties"]
                    assert isinstance(properties, dict)
                    self.assertEqual(set(properties), {*metadata, "enabled"})
                    self.assertTrue(all(field.tooltip for field in metadata.values()))
