import unittest
from typing import assert_type

from g import (
    CircleRenderer,
    Component,
    Game,
    GameObject,
    PhysicsBody,
    Vec2,
    component,
)


class Marker(Component):
    def __init__(self, value: int) -> None:
        super().__init__()
        self.value = value
        self.owner_was_initialized = False

    def on_attach(self) -> None:
        self.owner_was_initialized = bool(
            getattr(self.game_object, "initialized", False)
        )


class DeclaredObject(GameObject):
    marker = component(Marker, 7)
    body = component(PhysicsBody, gravity_scale=0)

    def __init__(self, x: float, y: float) -> None:
        super().__init__(x, y)
        self.initialized = True


class ComponentCompositionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game(320, 240)

    def test_variadic_add_attaches_exact_component_instances(self) -> None:
        renderer = CircleRenderer(12)
        body = PhysicsBody(gravity_scale=0)

        game_object = self.game.add(
            renderer,
            body,
            x=40,
            y=60,
        )

        self.assertEqual(game_object.position, Vec2(40, 60))
        assert_type(game_object.circle, CircleRenderer)
        assert_type(game_object.body, PhysicsBody)
        self.assertIs(game_object.circle, renderer)
        self.assertIs(game_object.body, body)
        assert_type(game_object[PhysicsBody], PhysicsBody)
        self.assertIs(game_object[PhysicsBody], body)
        self.assertIs(renderer.owner, game_object)
        self.assertIs(body.owner, game_object)

    def test_existing_object_add_still_preserves_its_type(self) -> None:
        game_object = DeclaredObject(10, 20)

        result = self.game.add(game_object)

        self.assertIs(result, game_object)
        self.assertIsInstance(result, DeclaredObject)

    def test_declared_components_are_fresh_and_typed_properties_are_direct(self) -> None:
        first = DeclaredObject(10, 20)
        second = DeclaredObject(30, 40)

        assert_type(first.marker, Marker)
        assert_type(first.body, PhysicsBody)
        self.assertIs(first.marker, first.require_component(Marker))
        self.assertIs(first.body, first.require_component(PhysicsBody))
        self.assertIsNot(first.marker, second.marker)
        self.assertIsNot(first.body, second.body)
        self.assertEqual(first.marker.value, 7)

    def test_declared_components_attach_after_subclass_initialization(self) -> None:
        game_object = self.game.add(DeclaredObject(10, 20))

        self.assertTrue(game_object.marker.owner_was_initialized)

    def test_declared_components_materialize_when_components_are_read(self) -> None:
        game_object = DeclaredObject(10, 20)

        attached = game_object.components

        self.assertEqual(len(attached), 2)
        self.assertIs(game_object.marker.owner, game_object)
        self.assertIs(game_object.body.owner, game_object)

    def test_missing_direct_component_reference_is_descriptive(self) -> None:
        game_object = GameObject()

        with self.assertRaisesRegex(
            LookupError,
            r"CircleRenderer required by \.circle",
        ):
            _ = game_object.circle

    def test_component_factory_must_return_component(self) -> None:
        class InvalidObject(GameObject):
            invalid = component(lambda: object())  # type: ignore[arg-type]

        game_object = InvalidObject()

        with self.assertRaisesRegex(
            TypeError,
            "component factory must return a Component",
        ):
            _ = game_object.components


if __name__ == "__main__":
    unittest.main()
