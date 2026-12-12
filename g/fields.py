"""Declarative fields shared by scripts, persistence, and the editor."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from math import isfinite
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Generic,
    Literal,
    TypeVar,
    cast,
    get_origin,
    get_type_hints,
    overload,
)

from .data_assets import DataAsset, DataAssetRef
from .particles import ParticleEffectDefinition
from .resources import Animation, AssetPath, Font, Image, Sound

if TYPE_CHECKING:
    from .components import Component
    from .nodes import GameObject


Value = TypeVar("Value")
ScriptValue = TypeVar("ScriptValue", bound="Component")
Widget = Literal[
    "auto", "asset", "color", "image", "animation", "particle", "font", "mask"
]
AssetKind = Literal["image", "animation", "sound", "font", "particle"]
ReferenceKind = Literal["game_object", "script"]


@dataclass
class InspectorField(Generic[Value]):
    default: Value
    label: str | None = None
    tooltip: str | None = None
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()
    widget: Widget = "auto"
    optional_color: tuple[int, ...] | None = None
    counterpart: str | None = None
    group: str | None = None
    group_expanded: bool = True
    bit_names: tuple[str, ...] = ()
    networked: bool = False
    data_asset_type: str | None = None
    asset_kind: AssetKind | None = None
    reference_kind: ReferenceKind | None = None
    script_type: type[Any] | None = None
    required: bool = False

    def __post_init__(self) -> None:
        for name, text in (("label", self.label), ("tooltip", self.tooltip), ("group", self.group)):
            if text is not None and (not isinstance(text, str) or not text.strip()):
                raise ValueError(f"{name} must be a non-empty string")
        for bound in (self.minimum, self.maximum):
            if bound is not None and not isfinite(bound):
                raise ValueError("field bounds must be finite")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("field minimum must not exceed maximum")
        if self.choices and (
            len(set(self.choices)) != len(self.choices)
            or any(not isinstance(choice, str) or not choice for choice in self.choices)
        ):
            raise ValueError("field choices must be unique non-empty strings")
        if self.widget not in {
            "auto", "asset", "color", "image", "animation", "particle", "font", "mask"
        }:
            raise ValueError(f"unknown inspector widget: {self.widget!r}")
        if self.optional_color is not None and (
            len(self.optional_color) not in {3, 4}
            or any(not 0 <= channel <= 255 for channel in self.optional_color)
        ):
            raise ValueError("optional color must contain three or four byte channels")
        if len(self.bit_names) > 32 or any(not isinstance(name, str) or not name.strip() for name in self.bit_names):
            raise ValueError("bit_names must contain at most 32 non-empty names")
        if not isinstance(self.networked, bool):
            raise ValueError("networked must be a boolean")
        if self.data_asset_type is not None:
            if not self.data_asset_type or not all(
                part.isidentifier()
                for part in self.data_asset_type.split(".")
            ):
                raise ValueError(
                    "data_asset_type must be a dot-separated identifier"
                )
            if not isinstance(self.default, DataAssetRef):
                raise ValueError(
                    "data_asset_type requires a DataAssetRef default"
                )
        if self.asset_kind is not None and not isinstance(
            self.default,
            AssetPath,
        ):
            raise ValueError("typed asset fields require an AssetPath default")
        if self.reference_kind == "script" and self.script_type is None:
            raise ValueError("script reference fields require a script type")
        if self.reference_kind != "script" and self.script_type is not None:
            raise ValueError("script_type is only valid for script references")
        if self.reference_kind is not None and self.default is not None:
            raise ValueError("scene reference fields must default to None")
        if not isinstance(self.required, bool):
            raise ValueError("required must be a boolean")
        if self.required and (
            self.data_asset_type is None
            and self.asset_kind is None
            and self.reference_kind is None
        ):
            raise ValueError(
                "required is only supported for reference fields"
            )
        if self.widget == "mask":
            validate_field_value(self, self.default)

    def __set_name__(self, owner: type, name: str) -> None:
        self._name = name

    def is_required_value_missing(self, value: object) -> bool:
        """Return whether an authored required reference is unassigned."""
        if not self.required:
            return False
        if self.data_asset_type is not None:
            if isinstance(value, dict):
                value = value.get("$data_asset")
            return not isinstance(value, str) or not value
        if self.asset_kind is not None:
            if isinstance(value, dict):
                value = value.get("$asset")
            return not isinstance(value, str) or not value
        if self.reference_kind is not None:
            return not (
                isinstance(value, dict)
                and set(value) == {"$object"}
                and isinstance(value.get("$object"), str)
                and bool(value["$object"])
            )
        return False

    def __get__(self, instance: object | None, owner: type | None = None) -> Value:
        if instance is None:
            return deepcopy(self.default)
        if self.reference_kind == "script":
            script_type = self.script_type
            if script_type is None:
                raise RuntimeError("script reference has no script type")
            source = cast(Any, vars(instance).get(self._source_name))
            if source is None:
                if self.required:
                    raise LookupError(
                        f"required script field {self._name!r} is not assigned"
                    )
                return cast(Value, None)
            component = source.get_component(script_type)
            if component is None and self.required:
                raise LookupError(
                    f"object referenced by {self._name!r} does not have "
                    f"{script_type.__name__}"
                )
            return cast(Value, component)
        if self._name not in vars(instance):
            vars(instance)[self._name] = deepcopy(self.default)
        return vars(instance)[self._name]

    def __set__(self, instance: object, value: Value) -> None:
        vars(instance).pop(self._source_name, None)
        if self.reference_kind == "script" and value is not None:
            script_type = self.script_type
            if script_type is None:
                raise RuntimeError("script reference has no script type")
            if not isinstance(value, script_type):
                raise TypeError(
                    f"{self._name} must be {script_type.__name__} or None"
                )
            vars(instance)[self._source_name] = cast(
                Any,
                value,
            ).game_object
            return
        vars(instance)[self._name] = value

    @property
    def _source_name(self) -> str:
        return f"__g_field_source_{self._name}"

    def restore(
        self,
        instance: object,
        value: object,
        *,
        source: object | None = None,
    ) -> None:
        """Store a resolved runtime value and its serializable source."""
        vars(instance)[self._name] = value
        if source is not None:
            vars(instance)[self._source_name] = source
        else:
            vars(instance).pop(self._source_name, None)

    def serialized_value(self, instance: object) -> object:
        """Return the authored source rather than an eagerly resolved value."""
        source = vars(instance).get(self._source_name)
        if source is not None:
            return source
        value = getattr(instance, self._name)
        if self.reference_kind == "script" and value is not None:
            return cast(Any, value).game_object
        return value


def value(
    default: Value,
    *,
    label: str | None = None,
    tooltip: str | None = None,
    minimum: float | None = None,
    maximum: float | None = None,
    choices: tuple[str, ...] = (),
    widget: Widget = "auto",
    optional_color: tuple[int, ...] | None = None,
    counterpart: str | None = None,
    group: str | None = None,
    group_expanded: bool = True,
    bit_names: tuple[str, ...] = (),
    networked: bool = False,
    data_asset_type: str | None = None,
    asset_kind: AssetKind | None = None,
    reference_kind: ReferenceKind | None = None,
    script_type: type[Any] | None = None,
    required: bool = False,
) -> Value:
    """Declare an editor-inspectable value with a default and UI metadata.

    Use this as a class attribute; the annotation remains the value's type.
    Values are initialized from a deep copy of ``default`` on first instance
    access.

    Args:
        default: Initial value for each instance.
        label: Optional non-empty editor label.
        tooltip: Optional non-empty help text.
        minimum: Optional finite lower bound for numeric values.
        maximum: Optional finite upper bound for numeric values.
        choices: Optional unique, non-empty string choices.
        widget: Requested editor widget kind.
        optional_color: Optional RGB or RGBA fallback color.
        counterpart: Name of a related field, when applicable.
        group: Optional non-empty editor group name.
        group_expanded: Whether the editor group starts expanded.
        bit_names: Optional names for up to 32 mask bits.
        networked: Whether the field is replicated as network state.
        data_asset_type: Internal Data Asset Type constraint used by
            :func:`data_asset`.
        asset_kind: Internal typed asset loader used by asset helpers.
        reference_kind: Internal scene-reference behavior.
        script_type: Required component type for script references.
        required: Whether an empty reference is invalid.

    Returns:
        A descriptor exposed as the declared value type.

    Raises:
        ValueError: If field metadata is invalid.
    """
    # The descriptor reads/writes Value; callers annotate the value, not its storage.
    return cast(Value, InspectorField(
        default=default,
        label=label,
        tooltip=tooltip,
        minimum=minimum,
        maximum=maximum,
        choices=choices,
        widget=widget,
        optional_color=optional_color,
        counterpart=counterpart,
        group=group,
        group_expanded=group_expanded,
        bit_names=bit_names,
        networked=networked,
        data_asset_type=data_asset_type,
        asset_kind=asset_kind,
        reference_kind=reference_kind,
        script_type=script_type,
        required=required,
    ))


def networked(default: Value, **options: Any) -> Value:
    """Declare custom server-owned runtime state for automatic replication.

    Args:
        default: Initial value for each instance.
        **options: Metadata accepted by :func:`value`, except
            ``networked`` which this helper always enables.

    Returns:
        An inspectable descriptor configured for network replication.

    Raises:
        TypeError: If ``networked`` is included in ``options``.
        ValueError: If the supplied field metadata is invalid.
    """
    if "networked" in options:
        raise TypeError("fields.networked always enables network replication")
    return value(default, networked=True, **options)


@overload
def data_asset(
    type_id: str,
    default: str | DataAssetRef = "",
    *,
    required: Literal[True],
    **options: Any,
) -> DataAsset:
    ...


@overload
def data_asset(
    type_id: str,
    default: str | DataAssetRef = "",
    *,
    required: Literal[False] = False,
    **options: Any,
) -> DataAsset | None:
    ...


def data_asset(
    type_id: str,
    default: str | DataAssetRef = "",
    *,
    required: bool = False,
    **options: Any,
) -> DataAsset | None:
    """Declare an eagerly loaded Data Asset of one specific type.

    Args:
        type_id: Stable Data Asset Type identifier shown in its Inspector.
        default: Project-relative default Data Asset path.
        required: Whether an empty reference prevents scene loading.
        **options: Editor metadata accepted by :func:`value`.

    Returns:
        An inspectable Data Asset loaded during scene restoration.
    """
    if "data_asset_type" in options:
        raise TypeError("fields.data_asset sets data_asset_type")
    return value(
        DataAssetRef(default),
        data_asset_type=type_id,
        required=required,
        **options,
    )


@overload
def game_object(
    *,
    required: Literal[True],
    **options: Any,
) -> GameObject:
    ...


@overload
def game_object(
    *,
    required: Literal[False] = False,
    **options: Any,
) -> GameObject | None:
    ...


def game_object(
    *,
    required: bool = False,
    **options: Any,
) -> GameObject | None:
    """Declare a scene-local GameObject reference."""
    return value(
        None,
        reference_kind="game_object",
        required=required,
        **options,
    )


@overload
def script(
    script_type: type[ScriptValue],
    *,
    required: Literal[True],
    **options: Any,
) -> ScriptValue:
    ...


@overload
def script(
    script_type: type[ScriptValue],
    *,
    required: Literal[False] = False,
    **options: Any,
) -> ScriptValue | None:
    ...


def script(
    script_type: type[ScriptValue],
    *,
    required: bool = False,
    **options: Any,
) -> ScriptValue | None:
    """Declare a reference to a script attached to a scene GameObject."""
    from .components import Component

    if not isinstance(script_type, type) or not issubclass(
        script_type,
        Component,
    ):
        raise TypeError("fields.script requires a Component type")
    return value(
        None,
        reference_kind="script",
        script_type=script_type,
        required=required,
        **options,
    )


@overload
def image(
    default: str | AssetPath = "",
    *,
    required: Literal[True],
    **options: Any,
) -> Image:
    ...


@overload
def image(
    default: str | AssetPath = "",
    *,
    required: Literal[False] = False,
    **options: Any,
) -> Image | None:
    ...


def image(
    default: str | AssetPath = "",
    *,
    required: bool = False,
    **options: Any,
) -> Image | None:
    """Declare an eagerly loaded image asset."""
    return _typed_asset("image", default, required, options)


@overload
def animation(
    default: str | AssetPath = "",
    *,
    required: Literal[True],
    **options: Any,
) -> Animation:
    ...


@overload
def animation(
    default: str | AssetPath = "",
    *,
    required: Literal[False] = False,
    **options: Any,
) -> Animation | None:
    ...


def animation(
    default: str | AssetPath = "",
    *,
    required: bool = False,
    **options: Any,
) -> Animation | None:
    """Declare an eagerly loaded image animation asset."""
    return _typed_asset("animation", default, required, options)


@overload
def sound(
    default: str | AssetPath = "",
    *,
    required: Literal[True],
    **options: Any,
) -> Sound:
    ...


@overload
def sound(
    default: str | AssetPath = "",
    *,
    required: Literal[False] = False,
    **options: Any,
) -> Sound | None:
    ...


def sound(
    default: str | AssetPath = "",
    *,
    required: bool = False,
    **options: Any,
) -> Sound | None:
    """Declare an eagerly loaded sound asset."""
    return _typed_asset("sound", default, required, options)


@overload
def font(
    default: str | AssetPath = "",
    *,
    required: Literal[True],
    **options: Any,
) -> Font:
    ...


@overload
def font(
    default: str | AssetPath = "",
    *,
    required: Literal[False] = False,
    **options: Any,
) -> Font | None:
    ...


def font(
    default: str | AssetPath = "",
    *,
    required: bool = False,
    **options: Any,
) -> Font | None:
    """Declare an eagerly loaded font asset."""
    return _typed_asset("font", default, required, options)


@overload
def particle(
    default: str | AssetPath = "",
    *,
    required: Literal[True],
    **options: Any,
) -> ParticleEffectDefinition:
    ...


@overload
def particle(
    default: str | AssetPath = "",
    *,
    required: Literal[False] = False,
    **options: Any,
) -> ParticleEffectDefinition | None:
    ...


def particle(
    default: str | AssetPath = "",
    *,
    required: bool = False,
    **options: Any,
) -> ParticleEffectDefinition | None:
    """Declare an eagerly loaded particle-effect asset."""
    return _typed_asset("particle", default, required, options)


def _typed_asset(
    kind: AssetKind,
    default: str | AssetPath,
    required: bool,
    options: dict[str, Any],
) -> Any:
    if "asset_kind" in options:
        raise TypeError(f"fields.{kind} sets asset_kind")
    return value(
        AssetPath(default),
        asset_kind=kind,
        required=required,
        **options,
    )


def inspector_fields(value_type: type) -> dict[str, InspectorField]:
    fields: dict[str, InspectorField] = {}
    for base in reversed(value_type.__mro__):
        for name, declaration in vars(base).items():
            if not name.startswith("_"):
                if isinstance(declaration, InspectorField):
                    fields[name] = declaration
                else:
                    fields.pop(name, None)
        for name, declaration in vars(base).get("__inspector_fields__", {}).items():
            if not isinstance(declaration, InspectorField):
                raise TypeError(
                    f"{base.__name__}.{name} must use fields.value"
                )
            declaration.__set_name__(base, name)
            fields[name] = declaration
    for name, field in fields.items():
        if field.tooltip is None:
            attribute = getattr(value_type, name, None)
            if isinstance(attribute, property) and attribute.__doc__:
                field = deepcopy(field)
                field.tooltip = attribute.__doc__.strip()
                fields[name] = field
    return fields


def validate_field_value(field: InspectorField, value: object) -> None:
    if field.widget == "mask" and (
        not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 0xFFFFFFFF
    ):
        raise ValueError("mask must be an unsigned 32-bit integer")
    if field.choices and value not in field.choices:
        raise ValueError(f"value must be one of {', '.join(field.choices)}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not isfinite(value):
            raise ValueError("field value must be finite")
        if field.minimum is not None and value < field.minimum:
            raise ValueError(f"value must be at least {field.minimum}")
        if field.maximum is not None and value > field.maximum:
            raise ValueError(f"value must be at most {field.maximum}")
    elif isinstance(value, dict) and set(value) == {"$vec2"}:
        coordinates = value["$vec2"]
        if not isinstance(coordinates, list) or len(coordinates) != 2 or any(
            not isinstance(item, (int, float)) or isinstance(item, bool)
            for item in coordinates
        ):
            raise ValueError("invalid Vec2 value")
        for coordinate in coordinates:
            validate_field_value(field, coordinate)


def public_field_names(value_type: type) -> tuple[str, ...]:
    return tuple(
        name for name, annotation in get_type_hints(value_type).items()
        if not name.startswith("_") and get_origin(annotation) is not ClassVar
        and not isinstance(getattr(value_type, name, None), property)
        and not getattr(
            getattr(value_type, name, None),
            "__component_descriptor__",
            False,
        )
    )
