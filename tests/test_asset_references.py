import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from g_editor.asset_references import (
    find_asset_references,
    rewrite_data_asset_references,
    rewrite_python_asset_references,
    rewrite_python_module_references,
)
from g_editor.state import EditorState, new_object_record, new_scene_document
from g import ProjectConfig


class AssetReferenceTests(unittest.TestCase):
    def test_open_scene_rewrites_modern_and_legacy_tilesets(self) -> None:
        state = EditorState()
        state.add_tile_layer("Ground")
        layer = state.selected_layer
        assert layer is not None
        modern = {
            "type": "images",
            "images": ["floor.png"],
        }
        legacy = {
            "type": "images",
            "images": ["floor.png"],
        }
        layer["tilesets"] = [modern]
        layer["tileset"] = legacy

        changed = state.rename_asset_references(
            "floor.png",
            "sprites/floor.png",
        )

        self.assertEqual(changed, 2)
        self.assertEqual(modern["images"], ["sprites/floor.png"])
        self.assertEqual(legacy["images"], ["sprites/floor.png"])

    def test_rewrites_absolute_imports_for_moved_module(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            script = root / "consumer.py"
            script.write_text(
                "from player import Player\n"
                "import player\n"
                "import player.helpers as helpers\n",
                encoding="utf-8",
            )

            rewrites = rewrite_python_module_references(
                root,
                "player",
                "sprites.player",
            )

            self.assertEqual(len(rewrites), 1)
            self.assertEqual(
                script.read_text(encoding="utf-8"),
                "from sprites.player import Player\n"
                "import sprites.player as player\n"
                "import sprites.player.helpers as helpers\n",
            )

    def test_rewrites_recognized_python_asset_literals_and_reports_others(
        self,
    ) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            script = root / "behavior.py"
            script.write_text(
                "image = resources.load_image('art/hero.png')\n"
                "assets = resources.bundle(\n"
                "    sounds={'hit': 'art/hero.png'},\n"
                ")\n"
                "unrelated = 'art/hero.png'\n",
                encoding="utf-8",
            )

            result = rewrite_python_asset_references(
                root,
                "art/hero.png",
                "characters/hero.png",
            )

            self.assertEqual(len(result.rewrites), 1)
            self.assertEqual(result.rewrites[0].count, 2)
            updated = script.read_text(encoding="utf-8")
            self.assertIn(
                "load_image('characters/hero.png')",
                updated,
            )
            self.assertIn(
                "'hit': 'characters/hero.png'",
                updated,
            )
            self.assertIn("unrelated = 'art/hero.png'", updated)
            self.assertEqual(result.ambiguous, ("behavior.py:5",))

    def test_python_asset_rewrite_preserves_source_encoding(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            script = root / "behavior.py"
            script.write_bytes(
                (
                    "# coding: latin-1\n"
                    "label = 'hé'; image = "
                    "resources.load_image('art/hero.png')\n"
                ).encode("latin-1")
            )

            rewrite_python_asset_references(
                root,
                "art/hero.png",
                "characters/hero.png",
            )

            updated = script.read_bytes().decode("latin-1")
            self.assertIn("label = 'hé'", updated)
            self.assertIn(
                "load_image('characters/hero.png')",
                updated,
            )

    def test_rewrites_references_in_json_assets_except_open_document(
        self,
    ) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scene = root / "level.scene.json"
            scene.write_text(
                json.dumps(
                    {
                        "image": "art/hero.png",
                        "frames": ["art/hero.png"],
                    }
                ),
                encoding="utf-8",
            )
            open_scene = root / "open.scene.json"
            open_scene.write_text(
                json.dumps({"image": "art/hero.png"}),
                encoding="utf-8",
            )

            rewrites = rewrite_data_asset_references(
                root,
                "art/hero.png",
                "characters/hero.png",
                excluded_paths=(open_scene,),
            )

            self.assertEqual(len(rewrites), 1)
            self.assertEqual(
                json.loads(scene.read_text(encoding="utf-8")),
                {
                    "image": "characters/hero.png",
                    "frames": ["characters/hero.png"],
                },
            )
            self.assertEqual(
                json.loads(open_scene.read_text(encoding="utf-8")),
                {"image": "art/hero.png"},
            )

    def test_finds_open_scene_files_on_disk_and_scripts(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            image = root / "art" / "hero.png"
            image.parent.mkdir()
            image.write_bytes(b"")
            (root / "art" / "unused.png").write_bytes(b"")
            script = root / "art" / "logic.py"
            script.write_text("", encoding="utf-8")
            project = ProjectConfig.create(root).with_module("art.logic")
            project.write()
            (root / "level.prefab.json").write_text(
                json.dumps({"a": ["art/hero.png", {"b": "art/hero.png"}]}),
                encoding="utf-8",
            )
            document = new_scene_document()
            record = new_object_record(
                "sprite", image="art/hero.png", image_size=(8, 8)
            )
            record["name"] = "Hero"
            document.objects.append(record)
            open_scene = root / "main.scene.json"
            open_scene.write_text(
                json.dumps({"image": "art/unused.png"}),
                encoding="utf-8",
            )

            self.assertEqual(
                find_asset_references(
                    root,
                    image,
                    document=document,
                    document_path=open_scene,
                    project=project,
                ),
                (
                    "main.scene.json (open scene): Hero",
                    "level.prefab.json (2 references)",
                ),
            )
            self.assertEqual(
                find_asset_references(
                    root,
                    root / "art",
                    document=document,
                    document_path=open_scene,
                    project=project,
                ),
                (
                    "main.scene.json (open scene): Hero",
                    "level.prefab.json (2 references)",
                    "g.project.json: registered script art.logic",
                ),
            )
            # The open document replaces its stale file on disk.
            self.assertEqual(
                find_asset_references(
                    root,
                    root / "art" / "unused.png",
                    document=document,
                    document_path=open_scene,
                ),
                (),
            )


if __name__ == "__main__":
    unittest.main()
