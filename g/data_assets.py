"""Schema-defined, editor-authored project data assets."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal, TypeAlias

from .resources import AssetPath


DATA_ASSET_TYPE_FORMAT = "g.data_asset_type"
DATA_ASSET_FORMAT = "g.data_asset"
DATA_ASSET_VERSION = 1
DATA_ASSET_TYPE_SUFFIX = ".asset-type.json"
DATA_ASSET_SUFFIX = ".asset.json"

DataFieldKind = Literal[
    "boolean",
    "integer",
    "float",
    "string",
    "asset",
    "data_asset",
    "list",
]


class DataAssetRef(str):
    """Project-relative reference to a Data Asset file."""


DataValue: TypeAlias = (
    None
    | bool
    | int
    | float
    | str
    | AssetPath
    | DataAssetRef
    | list["DataValue"]
    | dict[str, "DataValue"]
)


class DataAssetFormatError(ValueError):
    """Invalid Data Asset Type, Data Asset, or field value."""


@dataclass(frozen=True)
class DataAssetField:
    """One named Data Asset field or anonymous nested list item schema."""

    name: str
    kind: DataFieldKind
    label: str = ""
    default: DataValue = None
    item: DataAssetField | None = None
    asset_kind: str = "asset"
    data_asset_type: str = ""

    def __post_init__(self) -> None:
        if self.name and not self.name.isidentifier():
            raise DataAssetFormatError(
                f"field name must be a Python identifier: {self.name!r}"
            )
        if self.kind not in {
            "boolean", "integer", "float", "string",
            "asset", "data_asset", "list",
        }:
            raise DataAssetFormatError(f"unknown data field kind: {self.kind!r}")
        if self.kind == "list" and self.item is None:
            raise DataAssetFormatError("list field requires an item schema")
        if self.kind != "list" and self.item is not None:
            raise DataAssetFormatError(
                f"{self.kind} field cannot contain an item schema"
            )
        if self.kind == "data_asset" and not self.data_asset_type:
            raise DataAssetFormatError(
                "data_asset field requires a referenced type identifier"
            )
        validate_data_value(self, self.default)

    @property
    def display_name(self) -> str:
        """Return the label shown for this field in the editor."""
        return self.label or self.name.replace("_", " ").title() or "Item"

    def default_value(self) -> DataValue:
        """Return an independent copy of the field's default value."""
        return decode_data_value(encode_data_value(self.default))

    def to_record(self, *, nested: bool = False) -> dict[str, object]:
        """Serialize this field schema to a JSON-compatible record."""
        record: dict[str, object] = {
            "type": self.kind,
            "default": encode_data_value(self.default),
        }
        if not nested:
            record["name"] = self.name
            record["label"] = self.label
        if self.kind == "list":
            assert self.item is not None
            record["item"] = self.item.to_record(nested=True)
        elif self.kind == "asset":
            record["asset_kind"] = self.asset_kind
        elif self.kind == "data_asset":
            record["data_asset_type"] = self.data_asset_type
        return record

    @classmethod
    def from_record(
        cls,
        record: object,
        *,
        nested: bool = False,
    ) -> DataAssetField:
        """Create a field schema from a JSON-compatible record."""
        if not isinstance(record, dict):
            raise DataAssetFormatError("data field must be an object")
        kind = record.get("type")
        if not isinstance(kind, str):
            raise DataAssetFormatError("data field type must be a string")
        name = "" if nested else record.get("name")
        if not isinstance(name, str):
            raise DataAssetFormatError("data field name must be a string")
        label = "" if nested else record.get("label", "")
        if not isinstance(label, str):
            raise DataAssetFormatError("data field label must be a string")
        item = (
            cls.from_record(record.get("item"), nested=True)
            if kind == "list"
            else None
        )
        default = (
            decode_data_value(record["default"])
            if "default" in record
            else default_data_value(kind, item)
        )
        asset_kind = record.get("asset_kind", "asset")
        data_asset_type = record.get("data_asset_type", "")
        if not isinstance(asset_kind, str) or not asset_kind:
            raise DataAssetFormatError("asset kind must be a non-empty string")
        if not isinstance(data_asset_type, str):
            raise DataAssetFormatError(
                "referenced Data Asset Type must be a string"
            )
        return cls(
            name,
            kind,  # type: ignore[arg-type]
            label,
            default,
            item,
            asset_kind,
            data_asset_type,
        )


@dataclass(frozen=True)
class DataAssetType:
    """Schema used to validate and edit standalone Data Asset files."""

    type_id: str
    name: str
    fields: tuple[DataAssetField, ...] = ()

    def __post_init__(self) -> None:
        if not _valid_type_id(self.type_id):
            raise DataAssetFormatError(
                "Data Asset Type identifier must contain dot-separated "
                "identifier parts"
            )
        if not self.name.strip():
            raise DataAssetFormatError(
                "Data Asset Type name must not be empty"
            )
        names = [field.name for field in self.fields]
        if any(not name for name in names) or len(set(names)) != len(names):
            raise DataAssetFormatError(
                "Data Asset Type field names must be unique and non-empty"
            )

    @classmethod
    def create(cls, name: str = "DataAsset") -> DataAssetType:
        """Create an empty Data Asset Type with an identifier inferred from its name."""
        words = re.findall(r"[A-Za-z0-9]+", name)
        identifier = "".join(
            word[0].upper() + word[1:]
            for word in words
        ) or "DataAsset"
        if identifier[0].isdigit():
            identifier = f"Data{identifier}"
        return cls(f"game.{identifier}", name)

    def defaults(self) -> dict[str, DataValue]:
        """Return fresh default values keyed by field name."""
        return {
            field.name: field.default_value()
            for field in self.fields
        }

    def to_record(self) -> dict[str, object]:
        """Serialize this Data Asset Type to a JSON-compatible record."""
        return {
            "format": DATA_ASSET_TYPE_FORMAT,
            "version": DATA_ASSET_VERSION,
            "id": self.type_id,
            "name": self.name,
            "fields": [field.to_record() for field in self.fields],
        }

    def write(self, path: str | Path) -> None:
        """Write this Data Asset Type to a JSON file."""
        _write_json(Path(path), self.to_record())

    @classmethod
    def read(cls, path: str | Path) -> DataAssetType:
        """Read a Data Asset Type from a JSON file."""
        record = _read_json(Path(path))
        if record.get("format") != DATA_ASSET_TYPE_FORMAT:
            raise DataAssetFormatError("not a Data Asset Type file")
        if record.get("version") != DATA_ASSET_VERSION:
            raise DataAssetFormatError(
                f"unsupported Data Asset Type version: {record.get('version')!r}"
            )
        type_id = record.get("id")
        name = record.get("name")
        fields = record.get("fields", [])
        if not isinstance(type_id, str) or not isinstance(name, str):
            raise DataAssetFormatError(
                "Data Asset Type id and name must be strings"
            )
        if not isinstance(fields, list):
            raise DataAssetFormatError(
                "Data Asset Type fields must be an array"
            )
        return cls(
            type_id,
            name,
            tuple(DataAssetField.from_record(field) for field in fields),
        )


@dataclass(frozen=True)
class DataAsset:
    """One standalone set of values conforming to a Data Asset Type."""

    type_id: str
    values: dict[str, DataValue]

    @classmethod
    def create(cls, asset_type: DataAssetType) -> DataAsset:
        """Create a Data Asset populated with the type's default values."""
        return cls(asset_type.type_id, asset_type.defaults())

    def validate(self, asset_type: DataAssetType) -> None:
        """Validate this asset's type, fields, and values against a schema."""
        if self.type_id != asset_type.type_id:
            raise DataAssetFormatError(
                f"asset uses type {self.type_id!r}, expected "
                f"{asset_type.type_id!r}"
            )
        fields = {field.name: field for field in asset_type.fields}
        unknown = set(self.values) - set(fields)
        if unknown:
            raise DataAssetFormatError(
                f"unknown Data Asset fields: {sorted(unknown)}"
            )
        for name, field in fields.items():
            validate_data_value(
                field,
                self.values.get(name, field.default),
            )

    def synchronized(self, asset_type: DataAssetType) -> DataAsset:
        """Return a validated asset synchronized with the schema's fields."""
        values = {
            field.name: self.values.get(
                field.name,
                field.default_value(),
            )
            for field in asset_type.fields
        }
        result = DataAsset(asset_type.type_id, values)
        result.validate(asset_type)
        return result

    def to_record(self) -> dict[str, object]:
        """Serialize this Data Asset to a JSON-compatible record."""
        return {
            "format": DATA_ASSET_FORMAT,
            "version": DATA_ASSET_VERSION,
            "type": self.type_id,
            "values": encode_data_value(self.values),
        }

    def write(self, path: str | Path) -> None:
        """Write this Data Asset to a JSON file."""
        _write_json(Path(path), self.to_record())

    @classmethod
    def read(cls, path: str | Path) -> DataAsset:
        """Read a Data Asset from a JSON file."""
        record = _read_json(Path(path))
        if record.get("format") != DATA_ASSET_FORMAT:
            raise DataAssetFormatError("not a Data Asset file")
        if record.get("version") != DATA_ASSET_VERSION:
            raise DataAssetFormatError(
                f"unsupported Data Asset version: {record.get('version')!r}"
            )
        type_id = record.get("type")
        values = decode_data_value(record.get("values", {}))
        if not isinstance(type_id, str) or not isinstance(values, dict):
            raise DataAssetFormatError(
                "Data Asset type must be a string and values an object"
            )
        return cls(type_id, values)


class DataAssetLibrary:
    """Discover, validate, and load Data Assets below a project root."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()

    def types(self) -> tuple[tuple[Path, DataAssetType], ...]:
        """Discover all Data Asset Types below the library root."""
        discovered: list[tuple[Path, DataAssetType]] = []
        identifiers: set[str] = set()
        for path in sorted(self.root.rglob(f"*{DATA_ASSET_TYPE_SUFFIX}")):
            asset_type = DataAssetType.read(path)
            if asset_type.type_id in identifiers:
                raise DataAssetFormatError(
                    f"duplicate Data Asset Type identifier: "
                    f"{asset_type.type_id}"
                )
            identifiers.add(asset_type.type_id)
            discovered.append((path, asset_type))
        return tuple(discovered)

    def type_by_id(self, type_id: str) -> DataAssetType:
        """Return the Data Asset Type with the requested identifier."""
        for _, asset_type in self.types():
            if asset_type.type_id == type_id:
                return asset_type
        raise DataAssetFormatError(
            f"unknown Data Asset Type: {type_id!r}"
        )

    def load(
        self,
        reference: str | Path | DataAssetRef,
        *,
        expected_type: str | None = None,
    ) -> DataAsset:
        """Load, synchronize, and validate a referenced Data Asset."""
        path = self.resolve(reference)
        asset = DataAsset.read(path)
        if expected_type is not None and asset.type_id != expected_type:
            raise DataAssetFormatError(
                f"Data Asset {Path(reference).as_posix()!r} has type "
                f"{asset.type_id!r}, expected {expected_type!r}"
            )
        asset_type = self.type_by_id(asset.type_id)
        synchronized = asset.synchronized(asset_type)
        self.validate_references(synchronized, asset_type)
        return synchronized

    def resolve(self, reference: str | Path | DataAssetRef) -> Path:
        """Resolve a project-relative Data Asset reference below the library root."""
        path = Path(reference)
        if path.is_absolute():
            raise DataAssetFormatError(
                "Data Asset references must be project-relative"
            )
        resolved = (self.root / path).resolve()
        if not resolved.is_relative_to(self.root):
            raise DataAssetFormatError(
                "Data Asset reference leaves the project root"
            )
        if not resolved.is_file():
            raise DataAssetFormatError(
                f"missing Data Asset: {path.as_posix()}"
            )
        return resolved

    def validate_references(
        self,
        asset: DataAsset,
        asset_type: DataAssetType,
    ) -> None:
        """Validate every external reference stored in a Data Asset."""
        for field in asset_type.fields:
            self._validate_field_references(
                field,
                asset.values[field.name],
            )

    def _validate_field_references(
        self,
        field: DataAssetField,
        value: DataValue,
    ) -> None:
        if field.kind == "asset" and value:
            path = Path(str(value))
            if path.is_absolute() or not (
                self.root / path
            ).resolve().is_relative_to(self.root):
                raise DataAssetFormatError(
                    f"asset reference leaves the project root: {value}"
                )
            if not (self.root / path).is_file():
                raise DataAssetFormatError(
                    f"missing asset reference: {value}"
                )
        elif field.kind == "data_asset" and value:
            referenced = DataAsset.read(self.resolve(str(value)))
            if referenced.type_id != field.data_asset_type:
                raise DataAssetFormatError(
                    f"Data Asset {value!r} has type "
                    f"{referenced.type_id!r}, expected "
                    f"{field.data_asset_type!r}"
                )
        elif field.kind == "list":
            assert field.item is not None and isinstance(value, list)
            for item in value:
                self._validate_field_references(field.item, item)


def default_data_value(
    kind: str,
    item: DataAssetField | None = None,
) -> DataValue:
    if kind == "boolean":
        return False
    if kind == "integer":
        return 0
    if kind == "float":
        return 0.0
    if kind == "string":
        return ""
    if kind == "asset":
        return AssetPath("")
    if kind == "data_asset":
        return DataAssetRef("")
    if kind == "list":
        if item is None:
            raise DataAssetFormatError("list field requires an item schema")
        return []
    raise DataAssetFormatError(f"unknown data field kind: {kind!r}")


def validate_data_value(field: DataAssetField, value: object) -> None:
    valid = False
    if field.kind == "boolean":
        valid = isinstance(value, bool)
    elif field.kind == "integer":
        valid = isinstance(value, int) and not isinstance(value, bool)
    elif field.kind == "float":
        valid = (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
        )
    elif field.kind == "string":
        valid = isinstance(value, str)
    elif field.kind == "asset":
        valid = isinstance(value, (str, AssetPath))
    elif field.kind == "data_asset":
        valid = isinstance(value, (str, DataAssetRef))
    elif field.kind == "list":
        valid = isinstance(value, list)
        if valid:
            assert field.item is not None
            for item in value:
                validate_data_value(field.item, item)
    if not valid:
        raise DataAssetFormatError(
            f"{field.display_name} must be {field.kind}"
        )


def encode_data_value(value: object) -> object:
    if isinstance(value, DataAssetRef):
        return {"$data_asset": str(value)}
    if isinstance(value, AssetPath):
        return {"$asset": str(value)}
    if isinstance(value, list):
        return [encode_data_value(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): encode_data_value(item)
            for key, item in value.items()
        }
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise DataAssetFormatError(
        f"unsupported Data Asset value: {type(value).__name__}"
    )


def decode_data_value(value: object) -> DataValue:
    if isinstance(value, list):
        return [decode_data_value(item) for item in value]
    if isinstance(value, dict):
        if set(value) == {"$asset"} and isinstance(value["$asset"], str):
            return AssetPath(value["$asset"])
        if (
            set(value) == {"$data_asset"}
            and isinstance(value["$data_asset"], str)
        ):
            return DataAssetRef(value["$data_asset"])
        return {
            str(key): decode_data_value(item)
            for key, item in value.items()
        }
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise DataAssetFormatError(
        f"unsupported JSON Data Asset value: {type(value).__name__}"
    )


def _valid_type_id(value: str) -> bool:
    return bool(value) and all(
        part.isidentifier() for part in value.split(".")
    )


def _read_json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DataAssetFormatError(
            f"could not read {path.name}: {error}"
        ) from error
    if not isinstance(value, dict):
        raise DataAssetFormatError(f"{path.name} must contain an object")
    return value


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)
        json.dump(value, temporary, indent=2)
        temporary.write("\n")
    temporary_path.replace(path)
