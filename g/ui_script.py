from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from .game import Game
    from .gui import UIDraw, UIView, Widget
    from .input import Input
    from .resources import ResourceManager
    from .scene import Scene


WidgetType = TypeVar("WidgetType", bound="Widget")


class UIScript:
    """Behavior owned by a UI view and driven by its lifecycle."""

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled
        self._view: UIView | None = None
        self._loaded = False

    def save_state(self) -> Mapping[str, object]:
        """Return checkpoint-only runtime state."""
        return {}

    def load_state(self, state: Mapping[str, object]) -> None:
        """Restore checkpoint state returned by :meth:`save_state`."""
        if state:
            raise ValueError(
                f"{type(self).__name__} must implement load_state "
                "for its checkpoint state"
            )

    @property
    def view(self) -> UIView:
        """Owning view.

        Raises:
            RuntimeError: The script is not attached to a view.
        """
        if self._view is None:
            raise RuntimeError("UI script is not attached to a view")
        return self._view

    @property
    def scene(self) -> Scene:
        """Scene containing the owning view."""
        manager = self.view.manager
        if manager is None:
            raise RuntimeError("UI script's view is not registered")
        return manager.scene

    @property
    def game(self) -> Game:
        """Game containing the owning scene."""
        return self.scene.game

    @property
    def input(self) -> Input:
        """Current game input manager."""
        return self.game.input

    @property
    def resources(self) -> ResourceManager:
        """Current game resource manager."""
        return self.game.resources

    def get_widget_by_id(
        self,
        identifier: str,
        widget_type: type[WidgetType],
    ) -> WidgetType | None:
        """Return a widget by stable ID when it has the expected type."""
        return self.view.get_widget_by_id(identifier, widget_type)

    def require_widget_by_id(
        self,
        identifier: str,
        widget_type: type[WidgetType],
    ) -> WidgetType:
        """Return a required widget by stable ID and expected type."""
        return self.view.require_widget_by_id(identifier, widget_type)

    def get_widget_by_name(
        self,
        name: str,
        widget_type: type[WidgetType],
    ) -> WidgetType | None:
        """Return the first named widget of the expected type."""
        return self.view.get_widget_by_name(name, widget_type)

    def require_widget_by_name(
        self,
        name: str,
        widget_type: type[WidgetType],
    ) -> WidgetType:
        """Return the first required named widget of the expected type."""
        return self.view.require_widget_by_name(name, widget_type)

    def on_attach(self) -> None:
        """Run after attachment to a view."""

    def on_detach(self) -> None:
        """Run before detachment from a view."""

    def on_load(self) -> None:
        """Run once when the view is first loaded."""

    def on_enter(self, previous: UIView | None) -> None:
        """Run whenever the view enters the active stack."""
        del previous

    def on_shown(self) -> None:
        """Run when the view becomes fully visible."""

    def on_pause(self) -> None:
        """Run when another view is pushed above this view."""

    def on_resume(self) -> None:
        """Run when the view becomes active after a pop."""

    def on_exit(self, next_view: UIView | None) -> None:
        """Run when the view leaves the active stack."""
        del next_view

    def on_unload(self) -> None:
        """Run when the loaded view is unregistered."""

    def update(self, delta_time: float) -> None:
        """Advance behavior while the owning view is updating."""
        del delta_time


class UIElementScript:
    """Behavior attached to one GUI element."""

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled
        self._element: Widget | None = None
        self._loaded = False

    def save_state(self) -> Mapping[str, object]:
        """Return checkpoint-only runtime state."""
        return {}

    def load_state(self, state: Mapping[str, object]) -> None:
        """Restore checkpoint state returned by :meth:`save_state`."""
        if state:
            raise ValueError(
                f"{type(self).__name__} must implement load_state "
                "for its checkpoint state"
            )

    @property
    def element(self) -> Widget:
        """Owning GUI element."""
        if self._element is None:
            raise RuntimeError(
                "UI element script is not attached to an element"
            )
        return self._element

    @property
    def view(self) -> UIView:
        """View containing the owning element."""
        view = self.element.view
        if view is None:
            raise RuntimeError("UI element script's element is not mounted")
        return view

    @property
    def scene(self) -> Scene:
        """Scene containing the owning element."""
        manager = self.view.manager
        if manager is None:
            raise RuntimeError("UI element script's view is not registered")
        return manager.scene

    @property
    def game(self) -> Game:
        """Game containing the owning scene."""
        return self.scene.game

    @property
    def input(self) -> Input:
        """Current game input manager."""
        return self.game.input

    @property
    def resources(self) -> ResourceManager:
        """Current game resource manager."""
        return self.game.resources

    @property
    def width(self) -> float:
        """Arranged element width in virtual UI pixels."""
        return self.element.width

    @property
    def height(self) -> float:
        """Arranged element height in virtual UI pixels."""
        return self.element.height

    def get_widget_by_id(
        self,
        identifier: str,
        widget_type: type[WidgetType],
    ) -> WidgetType | None:
        """Return a widget in the same view by stable ID."""
        return self.view.get_widget_by_id(identifier, widget_type)

    def require_widget_by_id(
        self,
        identifier: str,
        widget_type: type[WidgetType],
    ) -> WidgetType:
        """Return a required widget in the same view by stable ID."""
        return self.view.require_widget_by_id(identifier, widget_type)

    def get_widget_by_name(
        self,
        name: str,
        widget_type: type[WidgetType],
    ) -> WidgetType | None:
        """Return the first named widget in the same view."""
        return self.view.get_widget_by_name(name, widget_type)

    def require_widget_by_name(
        self,
        name: str,
        widget_type: type[WidgetType],
    ) -> WidgetType:
        """Return the first required named widget in the same view."""
        return self.view.require_widget_by_name(name, widget_type)

    def on_attach(self) -> None:
        """Run after attachment to an element."""

    def on_detach(self) -> None:
        """Run before detachment from an element."""

    def on_load(self) -> None:
        """Run when the owning element becomes mounted."""

    def on_unload(self) -> None:
        """Run when the owning element is unmounted."""

    def update(self, delta_time: float) -> None:
        """Advance behavior while the containing view updates."""
        del delta_time

    def draw(self, canvas: UIDraw) -> None:
        """Issue cached drawing commands in element-local coordinates."""
        del canvas
