import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import g


ROOT = Path(__file__).parent.parent / "examples" / "labyrinth"
sys.path.insert(0, str(ROOT))

from scripts.chest import Chest
from scripts.enemy import Enemy
from scripts import hud_health as _hud_health
from scripts.chest_ui import ChestUI
from scripts.player import Player
from scripts.turn_controller import TurnController


class LabyrinthTests(unittest.TestCase):
    def _load_scene(self) -> g.Scene:
        game = g.Game(800, 600, asset_root=ROOT)
        return g.SceneSerializer().load(
            game, ROOT / "labyrinth.scene.json", asset_root=ROOT
        )

    def _advance_scene(
        self,
        scene: g.Scene,
        frames: int,
        delta_time: float = 0.3,
    ) -> None:
        for _ in range(frames):
            scene._update(delta_time)

    def test_enemy_dependencies_load_before_dependents(self) -> None:
        project = g.ProjectConfig.read(ROOT / "g.project.json")
        for dependency, dependent in (
            ("scripts.grid", "scripts.enemy"),
            ("scripts.enemy", "scripts.player"),
            ("scripts.enemy", "scripts.turn_controller"),
            ("scripts.player", "scripts.turn_controller"),
        ):
            with self.subTest(dependent=dependent):
                self.assertLess(
                    project.script_modules.index(dependency),
                    project.script_modules.index(dependent),
                )
        self.assertNotIn("scripts.ghost", project.script_modules)

    def test_scene_enemies_have_world_space_health_bars(self) -> None:
        scene = self._load_scene()
        enemies = scene.require_child("enemies").get_children()
        self.assertEqual(len(enemies), 2)
        for obj in enemies:
            with self.subTest(enemy=obj.scene_id):
                enemy = obj.require_component(Enemy)
                self.assertIs(type(enemy), Enemy)
                self.assertTrue(enemy.is_alive)
                bar = obj.require_child("health_bar")
                fill = bar.require_child("fill")
                self.assertEqual(bar.position, g.Vec2(0, 22))
                self.assertEqual(fill.position, g.Vec2())
                self.assertGreater(bar.z_index, obj.z_index)
                self.assertGreater(fill.z_index, bar.z_index)
                for part in (bar, fill):
                    renderer = part.require_component(g.RectRenderer)
                    self.assertFalse(renderer.screen_space)
                    self.assertEqual((renderer.width, renderer.height), (24, 4))

    def test_attack_stays_in_cell_and_consumes_turn_with_enemy_response(self) -> None:
        scene = self._load_scene()
        player = scene.require_child("player").require_component(Player)
        player.has_sword = True
        turns = scene.require_child("game").require_component(TurnController)
        enemy = scene.require_child("enemies").get_children()[0].require_component(Enemy)
        origin = player.game_object.world_position
        enemy.game_object.world_position = origin + g.Vec2(32, 0)
        initial_enemy_health = enemy.health

        with (
            patch.object(
                player,
                "requested_step",
                side_effect=[(1, 0)],
            ),
            patch("scripts.player.is_walkable", return_value=True),
            patch("scripts.enemy.is_walkable", return_value=True),
        ):
            turns.update(0)
            self.assertEqual(player.game_object.world_position, origin)
            self.assertEqual(enemy.health, initial_enemy_health)
            self.assertEqual(player.health, 3)
            self.assertEqual(turns.move_count, 1)

            self._advance_scene(scene, 4)

            self.assertEqual(enemy.health, initial_enemy_health - player.attack_damage)
            self.assertEqual(player.health, 2.5)
            self.assertEqual(turns.move_count, 1)
            self.assertTrue(any(handle.running for handle in turns._enemy_turn_handles))
            turns.update(0)
            self.assertEqual(enemy.health, initial_enemy_health - player.attack_damage)
            self.assertEqual(turns.move_count, 1)

    def test_defeated_enemy_is_removed_before_turn_and_cell_becomes_free(self) -> None:
        scene = self._load_scene()
        player = scene.require_child("player").require_component(Player)
        player.has_sword = True
        turns = scene.require_child("game").require_component(TurnController)
        enemy_object, other_object = scene.require_child("enemies").get_children()
        enemy = enemy_object.require_component(Enemy)
        other = other_object.require_component(Enemy)
        enemy.health = 1
        origin = player.game_object.world_position
        destination = origin + g.Vec2(32, 0)
        enemy_object.world_position = destination
        bar = enemy_object.require_child("health_bar")
        fill = bar.require_child("fill")

        with (
            patch.object(
                player,
                "requested_step",
                side_effect=[(1, 0), (1, 0)],
            ),
            patch("scripts.player.is_walkable", return_value=True),
            patch.object(enemy, "take_turn") as defeated_turn,
            patch.object(other, "take_turn", return_value=None) as other_turn,
        ):
            turns.update(0)
            self._advance_scene(scene, 4)
            defeated_turn.assert_not_called()
            other_turn.assert_called_once()
            self.assertEqual(enemy.health, 0)
            self.assertFalse(enemy.is_alive)
            self.assertEqual(player.game_object.world_position, origin)
            self.assertTrue(enemy_object.is_deleted)
            self.assertTrue(bar.is_deleted)
            self.assertTrue(fill.is_deleted)
            self.assertFalse(enemy.take_damage())
            self.assertEqual(turns.move_count, 1)

            turns.update(0)
            self._advance_scene(scene, 1, 0.25)
            self.assertEqual(player.game_object.world_position, destination)
            self.assertEqual(turns.move_count, 2)

    def test_enemy_subclasses_are_attacked_and_receive_turns(self) -> None:
        class OtherEnemy(Enemy):
            pass

        scene = self._load_scene()
        player = scene.require_child("player").require_component(Player)
        player.has_sword = True
        turns = scene.require_child("game").require_component(TurnController)
        group = g.GameObject()
        scene.require_child("enemies").add_child(group)
        obj = g.GameObject()
        enemy = obj.add_component(OtherEnemy())
        group.add_child(obj)
        destination = player.game_object.world_position + g.Vec2(32, 0)
        obj.world_position = destination
        decoration = g.GameObject(*destination)
        scene.add(decoration)

        with (
            patch.object(
                player,
                "requested_step",
                side_effect=[(1, 0)],
            ),
            patch("scripts.player.is_walkable", return_value=True),
            patch.object(enemy, "take_turn", return_value=None) as take_turn,
        ):
            turns.update(0)
            self._advance_scene(scene, 4)
        self.assertEqual(enemy.health, 2)
        take_turn.assert_called_once()

    def test_unarmed_player_cannot_enter_or_attack_enemy_cell(self) -> None:
        scene = self._load_scene()
        player = scene.require_child("player").require_component(Player)
        turns = scene.require_child("game").require_component(TurnController)
        enemy = scene.require_child("enemies").get_children()[0].require_component(Enemy)
        origin = player.game_object.world_position
        enemy.game_object.world_position = origin + g.Vec2(32, 0)
        initial_health = enemy.health
        self.assertFalse(player.has_sword)

        with (
            patch.object(player, "requested_step", return_value=(1, 0)),
            patch("scripts.player.is_walkable", return_value=True),
            patch.object(enemy, "take_turn") as take_turn,
        ):
            self.assertFalse(player.try_move((1, 0)))
            turns.update(0)
        self.assertEqual(player.game_object.world_position, origin)
        self.assertEqual(enemy.health, initial_health)
        self.assertEqual(player.health, 3)
        self.assertEqual(turns.move_count, 0)
        take_turn.assert_not_called()

    def test_disabled_enemies_do_not_block_movement_or_take_turns(self) -> None:
        for disable_script in (False, True):
            with self.subTest(disable_script=disable_script):
                scene = self._load_scene()
                player = scene.require_child("player").require_component(Player)
                turns = scene.require_child("game").require_component(TurnController)
                obj = scene.require_child("enemies").get_children()[0]
                enemy = obj.require_component(Enemy)
                destination = player.game_object.world_position + g.Vec2(32, 0)
                obj.world_position = destination
                initial_health = enemy.health
                if disable_script:
                    enemy.enabled = False
                else:
                    obj.enabled = False
                with (
                    patch.object(player, "requested_step", return_value=(1, 0)),
                    patch("scripts.player.is_walkable", return_value=True),
                    patch.object(enemy, "take_turn") as take_turn,
                ):
                    turns.update(0)
                    self._advance_scene(scene, 1, 0.25)
                self.assertEqual(player.game_object.world_position, destination)
                self.assertEqual(enemy.health, initial_health)
                take_turn.assert_not_called()

    def test_wall_does_not_consume_turn_or_damage_enemy(self) -> None:
        scene = self._load_scene()
        player = scene.require_child("player").require_component(Player)
        turns = scene.require_child("game").require_component(TurnController)
        origin = player.game_object.world_position
        with (
            patch.object(player, "requested_step", return_value=(1, 0)),
            patch("scripts.player.is_walkable", return_value=False),
        ):
            turns.update(0)
        self.assertEqual(turns.move_count, 0)
        self.assertEqual(player.game_object.world_position, origin)

    def test_health_bar_shrinks_from_right_and_follows_enemy(self) -> None:
        scene = self._load_scene()
        obj = scene.require_child("enemies").get_children()[0]
        enemy = obj.require_component(Enemy)
        bar = obj.require_child("health_bar")
        fill = bar.require_child("fill")
        renderer = fill.require_component(g.RectRenderer)

        self.assertTrue(enemy.take_damage(enemy.max_health / 2))
        self.assertEqual(renderer.width, 12)
        self.assertEqual(fill.position, g.Vec2(-6, 0))
        obj.world_position += g.Vec2(32, 32)
        renderer.sync()
        drawable = renderer.drawable
        self.assertEqual(drawable.x - drawable.anchor_x, obj.world_position.x - 12)
        self.assertEqual(
            drawable.x - drawable.anchor_x + drawable.width, obj.world_position.x
        )
        self.assertEqual(drawable.y, obj.world_position.y + 22)
        self.assertFalse(enemy.take_damage(0))
        for invalid in (-1, float("nan"), float("inf")):
            with self.subTest(damage=invalid), self.assertRaises(ValueError):
                enemy.take_damage(invalid)

        enemy.on_ready()
        self.assertIs(obj.require_child("health_bar"), bar)
        self.assertEqual(len(obj.get_children()), 1)

    def test_enemies_avoid_occupied_cells_and_walls(self) -> None:
        scene = self._load_scene()
        player = scene.require_child("player").require_component(Player)
        obj = scene.require_child("enemies").get_children()[0]
        enemy = obj.require_component(Enemy)
        obj.world_position = g.Vec2(16, 16)
        player.game_object.world_position = g.Vec2(80, 48)
        with patch("scripts.enemy.is_walkable", return_value=True):
            enemy.take_turn(player, {(48, 16)})
            self._advance_scene(scene, 1, 0.25)
        self.assertEqual(obj.world_position, g.Vec2(16, 48))
        with patch("scripts.enemy.is_walkable", return_value=False):
            enemy.take_turn(player, set())
        self.assertEqual(obj.world_position, g.Vec2(16, 48))

    def test_enemy_initial_health_is_clamped_and_zero_health_is_removed(self) -> None:
        for health, expected in ((10.0, 3.0), (0.0, 0.0), (-1.0, 0.0)):
            with self.subTest(health=health):
                obj = g.GameObject()
                enemy = obj.add_component(Enemy())
                enemy.health = health
                enemy.on_ready()
                self.assertEqual(enemy.health, expected)
                self.assertEqual(obj.is_deleted, expected == 0)
                self.assertEqual(enemy.is_alive, expected > 0)

    def test_enemy_rejects_invalid_stats(self) -> None:
        for name, value in (
            ("max_health", 0.0),
            ("max_health", float("inf")),
            ("health", float("nan")),
            ("attack_damage", -1.0),
            ("attack_damage", float("inf")),
        ):
            with self.subTest(field=name, value=value):
                obj = g.GameObject()
                enemy = obj.add_component(Enemy())
                setattr(enemy, name, value)
                with self.assertRaisesRegex(ValueError, name):
                    enemy.on_ready()

    def test_chest_ui_loads_before_dependent_chest_module(self) -> None:
        project = g.ProjectConfig.read(ROOT / "g.project.json")

        self.assertLess(
            project.script_modules.index("scripts.chest_ui"),
            project.script_modules.index("scripts.chest"),
        )

    def test_chest_displays_and_applies_item_until_next_move(self) -> None:
        game = g.Game(800, 600, asset_root=ROOT)
        scene = g.SceneSerializer().load(
            game,
            ROOT / "labyrinth.scene.json",
            asset_root=ROOT,
        )
        chest_object = scene.require_child("chest")
        chest = chest_object.require_component(Chest)
        player_object = scene.require_child("player")
        player = player_object.require_component(Player)
        turns = chest.turn_controller
        self.assertIsInstance(turns, TurnController)

        self.assertIsNone(player_object.get_component(Chest))
        self.assertEqual(chest.item.type_id, "game.Item")
        self.assertFalse(player.sword_renderer.visible)
        self.assertFalse(player.has_sword)
        player_object.world_position = chest_object.world_position

        chest.update(0)

        dialogue = scene.gui.get("Chest Dialogue")
        self.assertIs(scene.gui.current, dialogue)
        self.assertFalse(dialogue.blocks_input_below)
        self.assertTrue(
            any(isinstance(script, ChestUI) for script in dialogue.scripts)
        )
        self.assertEqual(
            dialogue.require_widget_by_name("LabelItem", g.Label).text,
            "sword",
        )
        self.assertIsNotNone(
            dialogue.require_widget_by_name("ImageItem", g.UIImage).image
        )
        self.assertEqual(player.items, [chest.item])
        self.assertTrue(player.sword_renderer.visible)
        self.assertTrue(player.has_sword)
        player.has_sword = False
        self.assertFalse(player.sword_renderer.visible)
        player.has_sword = True

        with (
            patch.object(player, "requested_step", return_value=(1, 0)),
            patch.object(player, "try_move", return_value=False),
        ):
            turns.update(0)
        chest.update(0)
        self.assertEqual(turns.move_count, 0)
        self.assertIs(scene.gui.current, dialogue)
        self.assertFalse(chest_object.is_deleted)

        with (
            patch.object(player, "requested_step", return_value=(1, 0)),
            patch.object(player, "try_move", return_value=True),
        ):
            turns.update(0)
        chest.update(0)

        self.assertEqual(turns.move_count, 1)
        self.assertEqual(scene.gui.current.name, "HUD")
        self.assertTrue(chest_object.is_deleted)
        self.assertIsNone(scene.get_child("chest"))


if __name__ == "__main__":
    unittest.main()
