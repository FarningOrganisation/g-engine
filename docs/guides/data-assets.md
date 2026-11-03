# Data Assets

Data Assets hold reusable game data that does not need to be a scene object.
An item definition, for example, can store its display name, icon, tags, and
configured effects independently from every chest or inventory slot that
references it.

The system has three parts:

- A **Data Asset Type** (`*.asset-type.json`) defines named fields.
- A **Data Asset** (`*.asset.json`) stores one instance of those fields.
- A **Data Asset Reference** points to a Data Asset using a project-relative
  path.

Keep mutable runtime state separate. A Data Asset can describe a potion, while
an inventory-specific `ItemStack` tracks its current quantity.

## Authoring Data Assets

In the Assets panel, use **Create > Data Asset Type** and enter a name. The
dialog previews the inferred identifier: `Item Effect`, for example, becomes
`game.ItemEffect`. Identifiers must be unique across the project. The
identifier is the stable machine key used by typed references; the name is its
editable display label. Supported field kinds are:

- Boolean, integer, float, and string
- File asset references, optionally filtered to images, fonts, or particles
- Typed Data Asset references
- Lists whose item schema can itself be another list

Defaults in the type are used when creating instances and when a new field is
added to an existing asset.

After defining the type, use **Create > Data Asset > _Type Name_**. Select the
created asset to edit its generated fields in the Inspector. List controls add,
remove, and reorder entries. Nested list entries are expanded recursively.

Typed reference pickers only enable Data Assets of the required type. Renaming
or moving a referenced file or Data Asset from the Assets panel updates
references in scenes and standalone Data Asset files; undo and redo restore
those references with the asset operation.

## Loading Data Assets

Use `DataAssetLibrary` at runtime. Paths are relative to the project root:

```python
from g import DataAssetLibrary, DataAssetRef

data_assets = DataAssetLibrary("assets")
health_potion = data_assets.load(
    DataAssetRef("items/health-potion.asset.json")
)

name = health_potion.values["name"]
icon_path = health_potion.values["icon"]
```

`load()` resolves the asset's type, adds defaults for fields introduced since
the asset was saved, and validates file and typed Data Asset references.
Invalid, missing, or incorrectly typed references raise
`DataAssetFormatError`.

File references are represented by `AssetPath`; Data Asset references are
represented by `DataAssetRef`. Both remain strings for convenient use with
existing resource-loading APIs while preserving their reference type during
JSON serialization.

## Referencing data from objects and scripts

The compact custom-property table for game objects and tiles supports both
file asset and Data Asset reference kinds. It intentionally remains a compact
key/value editor; nested list authoring belongs to Data Assets.

Public fields on game object scripts, UI scripts, and UI element scripts can
also use an asset picker. Use Data Assets for reusable definitions and keep
the script responsible for behavior, such as applying an item's configured
effect.
