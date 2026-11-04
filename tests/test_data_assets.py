from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from g import (
    AssetPath,
    DataAsset,
    DataAssetField,
    DataAssetFormatError,
    DataAssetLibrary,
    DataAssetRef,
    DataAssetType,
)


class DataAssetTests(unittest.TestCase):
    def test_type_creation_infers_stable_identifier_from_name(self) -> None:
        default = DataAssetType.create()
        item_effect = DataAssetType.create("Item Effect")

        self.assertEqual(default.name, "DataAsset")
        self.assertEqual(default.type_id, "game.DataAsset")
        self.assertEqual(item_effect.type_id, "game.ItemEffect")

    def item_types(self) -> tuple[DataAssetType, DataAssetType]:
        effect = DataAssetType(
            "game.ItemEffect",
            "Item Effect",
            (
                DataAssetField("amount", "integer", default=1),
            ),
        )
        item = DataAssetType(
            "game.Item",
            "Item",
            (
                DataAssetField("name", "string", default="New Item"),
                DataAssetField(
                    "image",
                    "asset",
                    default=AssetPath(""),
                    asset_kind="image",
                ),
                DataAssetField(
                    "effect",
                    "data_asset",
                    default=DataAssetRef(""),
                    data_asset_type=effect.type_id,
                ),
                DataAssetField(
                    "loot",
                    "list",
                    default=[],
                    item=DataAssetField(
                        "",
                        "list",
                        default=[],
                        item=DataAssetField(
                            "",
                            "data_asset",
                            default=DataAssetRef(""),
                            data_asset_type="game.Item",
                        ),
                    ),
                ),
            ),
        )
        return effect, item

    def test_types_and_assets_round_trip_nested_lists_and_references(
        self,
    ) -> None:
        effect_type, item_type = self.item_types()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            effect_type.write(root / "effect.asset-type.json")
            item_type.write(root / "item.asset-type.json")
            (root / "images").mkdir()
            (root / "images" / "potion.png").write_bytes(b"image")
            effect = DataAsset(effect_type.type_id, {"amount": 25})
            effect.write(root / "heal.asset.json")
            item = DataAsset(
                item_type.type_id,
                {
                    "name": "Health Potion",
                    "image": AssetPath("images/potion.png"),
                    "effect": DataAssetRef("heal.asset.json"),
                    "loot": [[DataAssetRef("potion.asset.json")]],
                },
            )
            item.write(root / "potion.asset.json")

            loaded = DataAssetLibrary(root).load("potion.asset.json")

        self.assertEqual(loaded.values["name"], "Health Potion")
        self.assertIsInstance(loaded.values["image"], AssetPath)
        self.assertIsInstance(loaded.values["effect"], DataAssetRef)
        loot = loaded.values["loot"]
        assert isinstance(loot, list)
        self.assertIsInstance(loot[0][0], DataAssetRef)  # type: ignore[index]

    def test_new_fields_receive_defaults_and_unknown_fields_are_removed(
        self,
    ) -> None:
        asset_type = DataAssetType(
            "game.Item",
            "Item",
            (
                DataAssetField("name", "string", default="Item"),
                DataAssetField("stack", "integer", default=1),
            ),
        )
        asset = DataAsset(
            "game.Item",
            {"name": "Key", "obsolete": True},
        )

        synchronized = asset.synchronized(asset_type)

        self.assertEqual(
            synchronized.values,
            {"name": "Key", "stack": 1},
        )

    def test_typed_data_asset_reference_rejects_wrong_type(self) -> None:
        effect_type, item_type = self.item_types()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            effect_type.write(root / "effect.asset-type.json")
            item_type.write(root / "item.asset-type.json")
            wrong = DataAsset(item_type.type_id, item_type.defaults())
            wrong.write(root / "wrong.asset.json")
            item = DataAsset(
                item_type.type_id,
                {
                    **item_type.defaults(),
                    "effect": DataAssetRef("wrong.asset.json"),
                },
            )
            item.write(root / "item.asset.json")

            with self.assertRaisesRegex(
                DataAssetFormatError,
                "expected 'game.ItemEffect'",
            ):
                DataAssetLibrary(root).load("item.asset.json")

    def test_load_can_require_a_specific_type(self) -> None:
        effect_type, item_type = self.item_types()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            effect_type.write(root / "effect.asset-type.json")
            item_type.write(root / "item.asset-type.json")
            DataAsset.create(item_type).write(root / "item.asset.json")
            library = DataAssetLibrary(root)

            loaded = library.load(
                "item.asset.json",
                expected_type="game.Item",
            )

            self.assertEqual(loaded.type_id, "game.Item")
            with self.assertRaisesRegex(
                DataAssetFormatError,
                "expected 'game.ItemEffect'",
            ):
                library.load(
                    "item.asset.json",
                    expected_type="game.ItemEffect",
                )

    def test_invalid_nested_list_item_is_rejected(self) -> None:
        field = DataAssetField(
            "matrix",
            "list",
            default=[],
            item=DataAssetField(
                "",
                "list",
                default=[],
                item=DataAssetField("", "integer", default=0),
            ),
        )
        with self.assertRaisesRegex(DataAssetFormatError, "must be integer"):
            from g.data_assets import validate_data_value

            validate_data_value(field, [[1, "two"]])


if __name__ == "__main__":
    unittest.main()
