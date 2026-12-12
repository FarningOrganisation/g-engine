from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Generic, ParamSpec, TypeVar, cast, overload

if TYPE_CHECKING:
    from .components import Component
    from .nodes import GameObject


ComponentType = TypeVar("ComponentType", bound="Component")
Parameters = ParamSpec("Parameters")


class ComponentReference(Generic[ComponentType]):
    """Typed reference to an attached component."""

    __component_descriptor__ = True

    def __init__(
        self,
        component_type: (
            type[ComponentType]
            | Callable[[], type[ComponentType]]
            | None
        ),
    ) -> None:
        self._component_type = component_type
        self._resolved_type: type[ComponentType] | None = None
        self.name: str | None = None

    def __set_name__(self, owner: type[object], name: str) -> None:
        del owner
        self.name = name

    def resolve_type(self) -> type[ComponentType]:
        if self._resolved_type is None:
            candidate = self._component_type
            if candidate is None:
                raise RuntimeError("component reference has no component type")
            self._resolved_type = (
                candidate if isinstance(candidate, type) else candidate()
            )
        return self._resolved_type

    @overload
    def __get__(
        self,
        instance: None,
        owner: type[GameObject],
    ) -> ComponentReference[ComponentType]: ...

    @overload
    def __get__(
        self,
        instance: GameObject,
        owner: type[GameObject],
    ) -> ComponentType: ...

    def __get__(
        self,
        instance: GameObject | None,
        owner: type[GameObject],
    ) -> ComponentReference[ComponentType] | ComponentType:
        del owner
        if instance is None:
            return self
        component_type = self.resolve_type()
        try:
            return instance.require_component(component_type)
        except LookupError:
            reference = f".{self.name}" if self.name is not None else "reference"
            raise LookupError(
                f"{type(instance).__name__} {instance.name!r} does not have "
                f"component {component_type.__name__} required by {reference}"
            ) from None


class ComponentField(ComponentReference[ComponentType]):
    """Per-object component declaration with typed direct access."""

    def __init__(
        self,
        factory: Callable[..., ComponentType],
        args: tuple[object, ...],
        kwargs: dict[str, object],
    ) -> None:
        super().__init__(None)
        self.factory = factory
        self.args = args
        self.kwargs = kwargs

    def create(self) -> ComponentType:
        from .components import Component

        component = self.factory(*self.args, **self.kwargs)
        if not isinstance(component, Component):
            raise TypeError(
                "component factory must return a Component, got "
                f"{type(component).__name__}"
            )
        return component

    @overload
    def __get__(
        self,
        instance: None,
        owner: type[GameObject],
    ) -> ComponentField[ComponentType]: ...

    @overload
    def __get__(
        self,
        instance: GameObject,
        owner: type[GameObject],
    ) -> ComponentType: ...

    def __get__(
        self,
        instance: GameObject | None,
        owner: type[GameObject],
    ) -> ComponentField[ComponentType] | ComponentType:
        del owner
        if instance is None:
            return self
        return cast(
            ComponentType,
            instance._resolve_component_field(cast(Any, self)),
        )


def component_ref(
    component_type: type[ComponentType] | Callable[[], type[ComponentType]],
) -> ComponentReference[ComponentType]:
    """Declare a typed reference to an attached component."""
    return ComponentReference(component_type)


def component(
    factory: Callable[Parameters, ComponentType],
    /,
    *args: Parameters.args,
    **kwargs: Parameters.kwargs,
) -> ComponentField[ComponentType]:
    """Declare a fresh component that is attached to every object instance."""
    return ComponentField(
        factory,
        args,
        dict(kwargs),
    )
