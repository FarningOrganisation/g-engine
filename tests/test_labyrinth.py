import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import g


ROOT = Path(__file__).parent.parent / "examples" / "labyrinth"
sys.path.insert(0, str(ROOT))

from scripts.chest import Chest
from scripts.enemy import Enemy
from scripts import hud_health as _hud_health
from scripts.actions import PlannedAction
from scripts.chest_ui import ChestUI
from scripts.player import Player
from scripts.turn_controller import TurnController


class LabyrinthTests(unittest.TestCase):
    def _load_scene(self) -> g.Scene:
        game = g.Game(800, 600, asset_root=ROOT)
        return g.SceneSerializer().load(
            game,
            ROOT / "scenes" / "level1.scene.json",
            asset_root=ROOT,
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
            ("scripts.actions", "scripts.enemy"),
            ("scripts.actions", "scripts.player"),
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
                segments = bar.get_children()
                self.assertEqual(bar.position, g.Vec2(0, 22))
                self.assertEqual(len(segments), 2)
                self.assertGreater(bar.z_index, obj.z_index)
                background = bar.require_component(g.RectRenderer)
                self.assertEqual(background.color, (100, 100, 100, 255))
                self.assertEqual(
                    (background.width, background.height),
                    (24, 4),
                )
                for segment in segments:
                    renderer = segment.require_component(g.RectRenderer)
                    self.assertFalse(renderer.screen_space)
                    self.assertGreater(segment.z_index, bar.z_index)
                    self.assertEqual(renderer.height, 2)
                    self.assertEqual(renderer.color, (80, 210, 100, 255))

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
        segments = bar.get_children()

        with (
            patch.object(
                player,
                "requested_step",
                return_value=(1, 0),
            ) as requested_step,
            patch("scripts.player.is_walkable", return_value=True),
            patch.object(enemy, "plan_turn") as defeated_turn,
            patch.object(other, "plan_turn", return_value=None) as other_turn,
        ):
            turns.update(0)
            requested_step.return_value = None
            self._advance_scene(scene, 4)
            defeated_turn.assert_not_called()
            other_turn.assert_called_once()
            self.assertEqual(enemy.health, 0)
            self.assertFalse(enemy.is_alive)
            self.assertEqual(player.game_object.world_position, origin)
            self.assertTrue(enemy_object.is_deleted)
            self.assertTrue(bar.is_deleted)
            self.assertTrue(all(segment.is_deleted for segment in segments))
            self.assertFalse(enemy.take_damage())
            self.assertEqual(turns.move_count, 1)

            requested_step.return_value = (1, 0)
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
                return_value=(1, 0),
            ) as requested_step,
            patch("scripts.player.is_walkable", return_value=True),
            patch.object(enemy, "plan_turn", return_value=None) as take_turn,
        ):
            turns.update(0)
            requested_step.return_value = None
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

    def test_planned_actions_detect_entity_and_cell_conflicts(self) -> None:
        first = g.GameObject()
        second = g.GameObject()
        target = g.GameObject()
        start = Mock()

        move_right = PlannedAction(
            first,
            "move",
            g.Vec2(0, 0),
            g.Vec2(32, 0),
            start,
        )
        move_left = PlannedAction(
            second,
            "move",
            g.Vec2(32, 0),
            g.Vec2(0, 0),
            start,
        )
        separate_move = PlannedAction(
            second,
            "move",
            g.Vec2(96, 0),
            g.Vec2(64, 0),
            start,
        )
        first_attack = PlannedAction(
            first,
            "ranged",
            g.Vec2(),
            g.Vec2(),
            start,
            (target,),
        )
        second_attack = PlannedAction(
            second,
            "melee",
            g.Vec2(64, 0),
            g.Vec2(64, 0),
            start,
            (target,),
        )

        self.assertTrue(move_right.conflicts_with(move_left))
        self.assertFalse(move_right.conflicts_with(separate_move))
        self.assertTrue(first_attack.conflicts_with(second_attack))

    def test_non_conflicting_actions_start_simultaneously(self) -> None:
        scene = self._load_scene()
        player = scene.require_child("player").require_component(Player)
        enemy = scene.require_child("enemies").get_children()[0].require_component(Enemy)
        turns = scene.require_child("game").require_component(TurnController)
        player_origin = player.game_object.world_position.copy()
        enemy_origin = enemy.game_object.world_position.copy()
        player_action = PlannedAction(
            player.game_object,
            "move",
            player_origin,
            player_origin + g.Vec2(32, 0),
            lambda: (
                player.game_object.animate()
                .to(0.25, x=player.game_object.x + 32)
                .start()
            ),
        )
        enemy_action = PlannedAction(
            enemy.game_object,
            "move",
            enemy_origin,
            enemy_origin + g.Vec2(-32, 0),
            lambda: (
                enemy.game_object.animate()
                .to(0.25, x=enemy.game_object.x - 32)
                .start()
            ),
        )

        with (
            patch.object(player, "requested_step", return_value=(1, 0)),
            patch.object(player, "plan_move", return_value=player_action),
            patch.object(turns, "_plan_enemies", return_value=(enemy_action,)),
        ):
            turns.update(0)

        self.assertEqual(turns.turn, "actions")
        self.assertTrue(turns._player_turn_handle.running)
        self.assertTrue(turns._enemy_turn_handles[0].running)
        self.assertEqual(len(turns._turn_handles), 2)

    def test_conflicting_actions_keep_enemy_turn_ordered(self) -> None:
        scene = self._load_scene()
        player = scene.require_child("player").require_component(Player)
        enemy = scene.require_child("enemies").get_children()[0].require_component(Enemy)
        turns = scene.require_child("game").require_component(TurnController)
        player_origin = player.game_object.world_position.copy()
        enemy_origin = enemy.game_object.world_position.copy()
        player_action = PlannedAction(
            player.game_object,
            "move",
            player_origin,
            player_origin + g.Vec2(32, 0),
            lambda: player.game_object.animate().wait(0.25).start(),
        )
        enemy_action = PlannedAction(
            enemy.game_object,
            "melee",
            enemy_origin,
            enemy_origin,
            lambda: enemy.game_object.animate().wait(0.25).start(),
            (player.game_object,),
        )

        with (
            patch.object(player, "requested_step", return_value=(1, 0)),
            patch.object(player, "plan_move", return_value=player_action),
            patch.object(
                turns,
                "_plan_enemies",
                side_effect=[(enemy_action,), (enemy_action,)],
            ),
        ):
            turns.update(0)
            self.assertTrue(turns._player_turn_handle.running)
            self.assertEqual(turns._enemy_turn_handles, ())
            self.assertTrue(turns._enemy_turn_pending)

            self._advance_scene(scene, 1, 0.25)
            turns.update(0)

        self.assertFalse(turns._enemy_turn_pending)
        self.assertTrue(turns._enemy_turn_handles[0].running)
        self.assertEqual(turns.turn, "enemies")

    def test_health_bar_segments_show_maximum_and_remaining_lives(
        self,
    ) -> None:
        obj = g.GameObject()
        enemy = obj.add_component(Enemy())
        enemy.max_health = 3
        enemy.health = 2.5
        enemy.on_ready()
        bar = obj.require_child("health_bar")
        background = bar.require_component(g.RectRenderer)
        first, second, third = bar.get_children()
        first_renderer = first.require_component(g.RectRenderer)
        second_renderer = second.require_component(g.RectRenderer)
        third_renderer = third.require_component(g.RectRenderer)

        self.assertEqual(background.color, (100, 100, 100, 255))
        self.assertEqual((background.width, background.height), (24, 4))
        self.assertAlmostEqual(first_renderer.width, 20 / 3)
        self.assertAlmostEqual(second_renderer.width, 20 / 3)
        self.assertAlmostEqual(third_renderer.width, 10 / 3)
        self.assertAlmostEqual(first.position.x, -23 / 3)
        self.assertAlmostEqual(second.position.x, 0)
        self.assertAlmostEqual(third.position.x, 6)
        self.assertTrue(enemy.take_damage(0.5))
        self.assertEqual(third_renderer.width, 0)
        self.assertFalse(enemy.take_damage(0))
        for invalid in (-1, float("nan"), float("inf")):
            with self.subTest(damage=invalid), self.assertRaises(ValueError):
                enemy.take_damage(invalid)

        enemy.on_ready()
        self.assertIs(obj.require_child("health_bar"), bar)
        self.assertEqual(len(obj.get_children()), 1)
        self.assertEqual(len(bar.get_children()), 3)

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
            ROOT / "scenes" / "level1.scene.json",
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
            patch.object(player, "plan_move", return_value=None),
        ):
            turns.update(0)
        chest.update(0)
        self.assertEqual(turns.move_count, 0)
        self.assertIs(scene.gui.current, dialogue)
        self.assertFalse(chest_object.is_deleted)

        action = PlannedAction(
            player.game_object,
            "move",
            player.game_object.world_position.copy(),
            player.game_object.world_position + g.Vec2(32, 0),
            lambda: player.game_object.animate().wait(0).start(),
        )
        with (
            patch.object(player, "requested_step", return_value=(1, 0)),
            patch.object(player, "plan_move", return_value=action),
            patch.object(turns, "_plan_enemies", return_value=()),
        ):
            turns.update(0)
        chest.update(0)

        self.assertEqual(turns.move_count, 1)
        self.assertEqual(scene.gui.current.name, "HUD")
        self.assertTrue(chest_object.is_deleted)
        self.assertIsNone(scene.get_child("chest"))


if __name__ == "__main__":
    unittest.main()
