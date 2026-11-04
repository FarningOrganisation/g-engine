from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence as CollectionSequence
from enum import Enum, auto
from typing import TYPE_CHECKING, TypeAlias

from .math import Vec2
from .resources import Color

if TYPE_CHECKING:
    from .components import BehaviourRunner, Component, Renderer
    from .nodes import GameObject


class BehaviourStatus(Enum):
    """Outcome returned by a behaviour update."""

    RUNNING = auto()
    SUCCESS = auto()
    FAILURE = auto()
    CANCELLED = auto()


class Behaviour(ABC):
    """Base class for per-object behaviours updated over time."""

    @abstractmethod
    def update(
        self, game_object: GameObject, delta_time: float
    ) -> BehaviourStatus:
        """Advance the behaviour for one update step.

        Args:
            game_object (GameObject): Object being controlled.
            delta_time (float): Elapsed time in seconds.

        Returns:
            BehaviourStatus: The behaviour's current status.
        """
        pass

    def reset(self) -> None:
        """Restore the behaviour to its initial state."""
        pass


class Sequence(Behaviour):
    """Run behaviours in order, stopping when one is running or fails.

    Args:
        *behaviours (Behaviour): Non-empty ordered set of behaviours to execute.

    Raises:
        ValueError: If no behaviours are supplied.
    """

    def __init__(self, *behaviours: Behaviour) -> None:
        """Initialize an ordered behaviour sequence."""
        if not behaviours:
            raise ValueError("behaviours must not be empty")
        self.behaviours = behaviours
        self._index = 0

    def update(
        self, game_object: GameObject, delta_time: float
    ) -> BehaviourStatus:
        """Advance the current step and any immediately completed steps."""
        while self._index < len(self.behaviours):
            status = self.behaviours[self._index].update(
                game_object, delta_time
            )
            if status is BehaviourStatus.RUNNING:
                return status
            if status is BehaviourStatus.FAILURE:
                return status
            self._index += 1
            delta_time = 0
        return BehaviourStatus.SUCCESS

    def reset(self) -> None:
        """Reset this sequence and all of its steps."""
        self._index = 0
        for behaviour in self.behaviours:
            behaviour.reset()


class Parallel(Behaviour):
    """Run behaviours concurrently and succeed after all succeed.

    Args:
        *behaviours (Behaviour): Non-empty set of behaviours to execute concurrently.

    Raises:
        ValueError: If no behaviours are supplied.
    """

    def __init__(self, *behaviours: Behaviour) -> None:
        """Initialize a concurrent behaviour group."""
        if not behaviours:
            raise ValueError("behaviours must not be empty")
        self.behaviours = behaviours
        self._completed: set[int] = set()

    def update(
        self, game_object: GameObject, delta_time: float
    ) -> BehaviourStatus:
        """Advance each unfinished behaviour and combine their outcomes."""
        for index, behaviour in enumerate(self.behaviours):
            if index in self._completed:
                continue
            status = behaviour.update(game_object, delta_time)
            if status is BehaviourStatus.FAILURE:
                return status
            if status is BehaviourStatus.SUCCESS:
                self._completed.add(index)
        if len(self._completed) == len(self.behaviours):
            return BehaviourStatus.SUCCESS
        return BehaviourStatus.RUNNING

    def reset(self) -> None:
        """Clear completion state and reset every child behaviour."""
        self._completed.clear()
        for behaviour in self.behaviours:
            behaviour.reset()


class Repeat(Behaviour):
    """Repeat a behaviour until it fails or the requested count is reached.

    Args:
        behaviour (Behaviour): Behaviour to run repeatedly.
        times (int | None): Number of successful iterations, or ``None`` to repeat forever.

    Raises:
        ValueError: If ``times`` is not positive when specified.
    """

    def __init__(self, behaviour: Behaviour, times: int | None = None) -> None:
        """Initialize a repeated behaviour."""
        if times is not None and times <= 0:
            raise ValueError("times must be positive or None")
        self.behaviour = behaviour
        self.times = times
        self._completed = 0

    def update(
        self, game_object: GameObject, delta_time: float
    ) -> BehaviourStatus:
        """Advance the current iteration and restart after success if needed."""
        status = self.behaviour.update(game_object, delta_time)
        if status is not BehaviourStatus.SUCCESS:
            return status
        self._completed += 1
        if self.times is not None and self._completed >= self.times:
            return BehaviourStatus.SUCCESS
        self.behaviour.reset()
        return BehaviourStatus.RUNNING

    def reset(self) -> None:
        """Reset the iteration count and child behaviour."""
        self._completed = 0
        self.behaviour.reset()


class Wait(Behaviour):
    """Wait for a duration before succeeding.

    Args:
        duration (float): Wait time in seconds; must not be negative.

    Raises:
        ValueError: If ``duration`` is negative.
    """

    def __init__(self, duration: float) -> None:
        """Initialize a timed wait."""
        if duration < 0:
            raise ValueError("duration must not be negative")
        self.duration = duration
        self._elapsed = 0.0

    def update(
        self, game_object: GameObject, delta_time: float
    ) -> BehaviourStatus:
        """Accumulate elapsed time and report whether the wait has finished."""
        del game_object
        self._elapsed += delta_time
        return (
            BehaviourStatus.SUCCESS
            if self._elapsed >= self.duration
            else BehaviourStatus.RUNNING
        )

    def reset(self) -> None:
        """Set accumulated wait time back to zero."""
        self._elapsed = 0.0


class Call(Behaviour):
    """Invoke a callback once, then complete.

    Args:
        callback (Callable[[GameObject], None]): Function called with the animated game object.
    """

    def __init__(self, callback: Callable[[GameObject], None]) -> None:
        """Initialize a one-shot callback behaviour."""
        self.callback = callback
        self._called = False

    def update(
        self, game_object: GameObject, delta_time: float
    ) -> BehaviourStatus:
        """Run the callback on the first update and return success."""
        del delta_time
        if not self._called:
            self.callback(game_object)
            self._called = True
        return BehaviourStatus.SUCCESS

    def reset(self) -> None:
        """Allow the callback to run again on the next update."""
        self._called = False


class SetState(Behaviour):
    """Set a game object's sprite animation state.

    Args:
        state (str): Animation state name to select.
    """

    def __init__(self, state: str) -> None:
        """Initialize a behaviour that selects an animation state."""
        self.state = state

    def update(
        self, game_object: GameObject, delta_time: float
    ) -> BehaviourStatus:
        """Set the state, returning failure if the object has no animator."""
        del delta_time
        try:
            game_object.set_state(self.state)
        except (AttributeError, ValueError):
            return BehaviourStatus.FAILURE
        return BehaviourStatus.SUCCESS


class Ease:
    """Common easing functions for tween progress values."""

    @staticmethod
    def linear(value: float) -> float:
        """Return progress unchanged."""
        return value

    @staticmethod
    def in_quad(value: float) -> float:
        """Apply quadratic ease-in to progress."""
        return value * value

    @staticmethod
    def out_quad(value: float) -> float:
        """Apply quadratic ease-out to progress."""
        return 1 - (1 - value) * (1 - value)

    @staticmethod
    def in_out_quad(value: float) -> float:
        """Apply quadratic ease-in/ease-out to progress."""
        if value < 0.5:
            return 2 * value * value
        return 1 - ((-2 * value + 2) ** 2) / 2


Easing: TypeAlias = Callable[[float], float]
AnimatableValue: TypeAlias = int | float | Vec2 | Color


def _validate_color(value: Color, name: str) -> None:
    if not all(
        isinstance(channel, int) and 0 <= channel <= 255
        for channel in value
    ):
        raise TypeError(
            f"{name!r} color channels must be integers from 0 to 255"
        )


def _interpolate_value(
    name: str,
    start: AnimatableValue,
    target: AnimatableValue,
    progress: float,
) -> AnimatableValue:
    if isinstance(start, (int, float)) and isinstance(
        target, (int, float)
    ):
        value = start + (target - start) * progress
        return round(value) if isinstance(start, int) else value

    if isinstance(start, Vec2) and isinstance(target, Vec2):
        return start.lerp(target, progress)

    if isinstance(start, tuple) and isinstance(target, tuple):
        if len(start) not in (3, 4) or len(target) not in (3, 4):
            raise TypeError(f"{name!r} must be an RGB or RGBA color")
        _validate_color(start, name)
        _validate_color(target, name)
        start_rgba = start if len(start) == 4 else (*start, 255)
        target_rgba = (
            target
            if len(target) == 4
            else (*target, start_rgba[3])
        )
        interpolated = tuple(
            max(0, min(255, round(first + (second - first) * progress)))
            for first, second in zip(start_rgba, target_rgba)
        )
        return (
            interpolated[0],
            interpolated[1],
            interpolated[2],
            interpolated[3],
        )

    if start is None:
        raise TypeError(f"cannot animate {name!r} from None")
    raise TypeError(
        f"{name!r} must use matching numbers, Vec2 values, or colors"
    )


class Tween(Behaviour):
    """Interpolate object or component properties over a duration.

    Args:
        duration (float): Tween duration in seconds; must not be negative.
        properties (Mapping[str, AnimatableValue]): Target property values.
        easing (Easing): Function mapping normalized progress to eased progress.
        target (Component | None): Optional component whose properties are animated explicitly.

    Raises:
        ValueError: If the duration is negative or no properties are provided.
        TypeError: If start and target values cannot be interpolated.
    """

    def __init__(
        self,
        duration: float,
        properties: Mapping[str, AnimatableValue],
        easing: Easing = Ease.linear,
        *,
        target: Component | None = None,
    ) -> None:
        """Initialize property targets, easing, duration, and optional target component."""
        if duration < 0:
            raise ValueError("duration must not be negative")
        if not properties:
            raise ValueError("properties must not be empty")
        self.duration = duration
        self.properties = dict(properties)
        self.easing = easing
        self._elapsed = 0.0
        self._start_values: dict[str, AnimatableValue] | None = None
        self._target = target
        self._property_targets: dict[str, GameObject | Component] = {}

    def update(
        self, game_object: GameObject, delta_time: float
    ) -> BehaviourStatus:
        """Capture starting values as needed and apply the current tween step."""
        from .components import Component

        if self._target is not None and self._target.owner is not game_object:
            raise ValueError("animation component must belong to the animated game object")
        if self._start_values is None:
            self._start_values = {}
            for name in self.properties:
                property_target: GameObject | Component = game_object
                if self._target is not None:
                    property_target = self._target
                elif not hasattr(game_object, name):
                    renderers = [renderer for renderer in game_object.renderers if hasattr(renderer, name)]
                    if len(renderers) != 1:
                        reason = "is ambiguous across renderers" if renderers else "has no matching renderer"
                        raise ValueError(
                            f"animation property {name!r} {reason}; "
                            "use component.animate() to select a target explicitly"
                        )
                    property_target = renderers[0]
                value = getattr(property_target, name)
                if not isinstance(value, (int, float, Vec2, tuple)):
                    if value is None:
                        raise TypeError(f"cannot animate {name!r} from None")
                    raise TypeError(
                        f"{name!r} must be a number, Vec2, or color"
                    )
                self._start_values[name] = (
                    value.copy() if isinstance(value, Vec2) else value
                )
                self._property_targets[name] = property_target

        self._elapsed += delta_time
        progress = 1.0 if self.duration == 0 else min(
            self._elapsed / self.duration, 1.0
        )
        eased_progress = self.easing(progress)
        for name, target in self.properties.items():
            start = self._start_values[name]
            property_target = self._property_targets[name]
            if isinstance(property_target, Component) and property_target.owner is not game_object:
                raise ValueError("animated component was removed from its game object")
            setattr(
                property_target,
                name,
                _interpolate_value(name, start, target, eased_progress),
            )
        return (
            BehaviourStatus.SUCCESS
            if progress >= 1
            else BehaviourStatus.RUNNING
        )

    def reset(self) -> None:
        """Clear elapsed time and recapture starting property values next update."""
        self._elapsed = 0.0
        self._start_values = None
        self._property_targets.clear()


BehaviourInput: TypeAlias = Behaviour | CollectionSequence[Behaviour]


def as_behaviour(value: BehaviourInput) -> Behaviour:
    """Return a behaviour unchanged or wrap a sequence of behaviours.

    Args:
        value (BehaviourInput): Existing behaviour or ordered collection of behaviours.

    Returns:
        Behaviour: A behaviour suitable for direct execution.

    Raises:
        ValueError: If an empty collection is supplied.
    """
    if isinstance(value, Behaviour):
        return value
    return Sequence(*tuple(value))


class AnimationHandle(ABC):
    """Common control interface for running animations."""

    @property
    @abstractmethod
    def status(self) -> BehaviourStatus:
        """Current terminal or running status."""
        pass

    @property
    @abstractmethod
    def running(self) -> bool:
        """Whether the animation is running and not paused."""
        pass

    @property
    @abstractmethod
    def paused(self) -> bool:
        """Whether animation updates are paused."""
        pass

    @property
    @abstractmethod
    def completed(self) -> bool:
        """Whether the animation finished successfully."""
        pass

    @property
    @abstractmethod
    def cancelled(self) -> bool:
        """Whether the animation was cancelled."""
        pass

    @abstractmethod
    def pause(self) -> None:
        """Pause animation updates."""
        pass

    @abstractmethod
    def resume(self) -> None:
        """Resume animation updates."""
        pass

    @abstractmethod
    def cancel(self) -> None:
        """Cancel the animation."""
        pass

    @abstractmethod
    def restart(self) -> None:
        """Reset and restart the animation."""
        pass


class ObjectAnimationHandle(AnimationHandle):
    """Control one animation running on a game object's behaviour runner."""

    def __init__(
        self,
        runner: BehaviourRunner,
        behaviour: Behaviour,
        *,
        loop: bool,
        on_complete: Callable[[GameObject], None] | None,
    ) -> None:
        """Initialize a single-object animation handle."""
        self._runner = runner
        self._behaviour = behaviour
        self._loop = loop
        self._on_complete = on_complete
        self._status = BehaviourStatus.RUNNING
        self._paused = False

    @property
    def status(self) -> BehaviourStatus:
        """Current terminal or running status."""
        return self._status

    @property
    def running(self) -> bool:
        """Whether the animation is running and not paused."""
        return self._status is BehaviourStatus.RUNNING and not self._paused

    @property
    def paused(self) -> bool:
        """Whether updates are currently paused."""
        return self._paused

    @property
    def completed(self) -> bool:
        """Whether the animation finished successfully."""
        return self._status is BehaviourStatus.SUCCESS

    @property
    def cancelled(self) -> bool:
        """Whether the animation was cancelled."""
        return self._status is BehaviourStatus.CANCELLED

    def pause(self) -> None:
        """Pause animation updates."""
        self._runner._pause_handle(self)

    def resume(self) -> None:
        """Resume animation updates."""
        self._runner._resume_handle(self)

    def cancel(self) -> None:
        """Cancel the animation."""
        self._runner._cancel_handle(self)

    def restart(self) -> None:
        """Reset and restart the animation."""
        self._runner._restart_handle(self)


class AnimationBuilder:
    """Fluent builder for a game object's sequential and parallel animations.

    Args:
        game_object (GameObject): Object whose properties will be animated.
        target (Component | None): Optional component to receive tween property writes.
    """

    def __init__(self, game_object: GameObject, target: Component | None = None) -> None:
        """Initialize a builder for the selected object or component."""
        self._game_object = game_object
        self._target = target
        self._steps: list[Behaviour] = []

    def to(
        self,
        duration: float,
        easing: Easing = Ease.linear,
        **properties: AnimatableValue,
    ) -> AnimationBuilder:
        """Append a tween step.

        Args:
            duration (float): Tween duration in seconds.
            easing (Easing): Easing function for normalized progress.
            **properties (AnimatableValue): Target property values.

        Returns:
            AnimationBuilder: This builder for chaining.
        """
        self._steps.append(Tween(duration, properties, easing, target=self._target))
        return self

    def wait(self, duration: float) -> AnimationBuilder:
        """Append a delay step and return this builder."""
        self._steps.append(Wait(duration))
        return self

    def call(
        self, callback: Callable[[GameObject], None]
    ) -> AnimationBuilder:
        """Append a callback step and return this builder."""
        self._steps.append(Call(callback))
        return self

    def repeat(self, times: int | None = None) -> AnimationBuilder:
        """Repeat all steps accumulated so far.

        Args:
            times (int | None): Successful repetitions, or ``None`` for an infinite loop.

        Returns:
            AnimationBuilder: This builder for chaining.
        """
        if not self._steps:
            raise ValueError("animation must contain a step before repeat")
        repeated = Repeat(Sequence(*self._steps), times)
        self._steps = [repeated]
        return self

    def parallel(
        self,
        *animations: AnimationBuilder | Behaviour,
    ) -> AnimationBuilder:
        """Append concurrent animations or behaviours as one step.

        Args:
            *animations (AnimationBuilder | Behaviour): Builders for this object or behaviour instances.

        Returns:
            AnimationBuilder: This builder for chaining.

        Raises:
            ValueError: If empty or if a builder targets another object.
        """
        if not animations:
            raise ValueError("animations must not be empty")
        behaviours: list[Behaviour] = []
        for animation in animations:
            if isinstance(animation, AnimationBuilder):
                if animation._game_object is not self._game_object:
                    raise ValueError(
                        "parallel animations must target the same game object"
                    )
                behaviours.append(animation._build())
            else:
                behaviours.append(animation)
        self._steps.append(Parallel(*behaviours))
        return self

    def _build(self) -> Behaviour:
        if not self._steps:
            raise ValueError("animation must contain at least one step")
        return Sequence(*self._steps)

    def start(
        self,
        *,
        loop: bool = False,
        on_complete: Callable[[GameObject], None] | None = None,
    ) -> AnimationHandle:
        """Start the built animation on the object's behaviour runner.

        Args:
            loop (bool): Whether to restart automatically after successful completion.
            on_complete (Callable[[GameObject], None] | None): Optional callback invoked after successful completion.

        Returns:
            AnimationHandle: A handle for controlling and observing the animation.
        """
        from .components import BehaviourRunner

        behaviour = self._build()
        runner = self._game_object.get_component(BehaviourRunner)
        if runner is None:
            runner = self._game_object.add_component(BehaviourRunner())
        return runner.play_animation(
            behaviour,
            loop=loop,
            on_complete=on_complete,
        )


class AnimationSequenceHandle(AnimationHandle):
    """Control animations composed into parallel and sequential stages."""

    def __init__(
        self,
        stages: tuple[
            tuple[tuple[GameObject, Behaviour], ...],
            ...,
        ],
        game_objects: tuple[GameObject, ...],
        *,
        loop: bool,
        on_complete: (
            Callable[[tuple[GameObject, ...]], None] | None
        ),
    ) -> None:
        """Start a prepared animation composition."""
        self._stages = stages
        self._game_objects = game_objects
        self._loop = loop
        self._on_complete = on_complete
        self._handles: tuple[AnimationHandle, ...] = ()
        self._stage_index = 0
        self._completed: set[int] = set()
        self._status = BehaviourStatus.RUNNING
        self._paused = False
        self._generation = 0
        self._start_stage(defer_first_update=False)

    @property
    def handles(self) -> tuple[AnimationHandle, ...]:
        """Handles for the currently active parallel stage."""
        return self._handles

    @property
    def status(self) -> BehaviourStatus:
        """Current aggregate composition status."""
        if (
            self._status is BehaviourStatus.RUNNING
            and self._handles
            and not any(handle.running or handle.paused for handle in self._handles)
            and any(handle.cancelled for handle in self._handles)
        ):
            self._status = BehaviourStatus.CANCELLED
            self._paused = False
        return self._status

    @property
    def running(self) -> bool:
        """Whether the composition is running and not paused."""
        return (
            self.status is BehaviourStatus.RUNNING
            and not self._paused
        )

    @property
    def paused(self) -> bool:
        """Whether the active stage is paused."""
        return self._paused

    @property
    def completed(self) -> bool:
        """Whether every stage completed successfully."""
        return self.status is BehaviourStatus.SUCCESS

    @property
    def cancelled(self) -> bool:
        """Whether the composition was cancelled."""
        return self.status is BehaviourStatus.CANCELLED

    def pause(self) -> None:
        """Pause every animation in the active stage."""
        if self.status is not BehaviourStatus.RUNNING:
            return
        for handle in self._handles:
            handle.pause()
        self._paused = True

    def resume(self) -> None:
        """Resume every animation in the active stage."""
        if self.status is not BehaviourStatus.RUNNING:
            return
        for handle in self._handles:
            handle.resume()
        self._paused = False

    def cancel(self) -> None:
        """Cancel the active stage and the remaining composition."""
        if self.status is not BehaviourStatus.RUNNING:
            return
        self._generation += 1
        for handle in self._handles:
            handle.cancel()
        self._status = BehaviourStatus.CANCELLED
        self._paused = False

    def restart(self) -> None:
        """Cancel the active stage and restart from the first stage."""
        self._generation += 1
        for handle in self._handles:
            handle.cancel()
        self._stage_index = 0
        self._status = BehaviourStatus.RUNNING
        self._paused = False
        self._start_stage(defer_first_update=False)

    def _start_stage(self, *, defer_first_update: bool) -> None:
        from .components import BehaviourRunner

        generation = self._generation
        stage = self._stages[self._stage_index]
        self._completed.clear()
        handles: list[AnimationHandle] = []

        def completion(index: int) -> Callable[[GameObject], None]:
            def complete(_: GameObject) -> None:
                if generation != self._generation:
                    return
                self._completed.add(index)
                if len(self._completed) == len(stage):
                    self._advance()

            return complete

        for index, (game_object, behaviour) in enumerate(stage):
            runner = game_object.get_component(BehaviourRunner)
            if runner is None:
                runner = game_object.add_component(BehaviourRunner())
            scene = game_object.scene
            needs_transition_barrier = (
                defer_first_update
                and scene is not None
                and runner._last_scene_update != scene._update_generation
            )
            stage_behaviour = (
                Sequence(Wait(0), behaviour)
                if needs_transition_barrier
                else behaviour
            )
            handles.append(runner.play_animation(
                stage_behaviour,
                on_complete=completion(index),
            ))
        self._handles = tuple(handles)

    def _advance(self) -> None:
        if self._stage_index + 1 < len(self._stages):
            self._stage_index += 1
            self._start_stage(defer_first_update=True)
            return
        if self._loop:
            self._stage_index = 0
            self._start_stage(defer_first_update=True)
            return
        self._status = BehaviourStatus.SUCCESS
        self._paused = False
        if self._on_complete is not None:
            self._on_complete(self._game_objects)


class AnimationSequenceBuilder:
    """Compose object animations into sequential and parallel stages."""

    def __init__(self) -> None:
        """Create an empty animation composition."""
        self._stages: list[tuple[AnimationBuilder, ...]] = []

    def then(
        self,
        *animations: AnimationBuilder,
    ) -> AnimationSequenceBuilder:
        """Append animations as consecutive stages."""
        if not animations:
            raise ValueError("animations must not be empty")
        for animation in animations:
            if not isinstance(animation, AnimationBuilder):
                raise TypeError("animations must be animation builders")
            self._stages.append((animation,))
        return self

    def parallel(
        self,
        *animations: AnimationBuilder,
    ) -> AnimationSequenceBuilder:
        """Append animations that run together as one stage."""
        if not animations:
            raise ValueError("animations must not be empty")
        if any(
            not isinstance(animation, AnimationBuilder)
            for animation in animations
        ):
            raise TypeError("animations must be animation builders")
        game_objects = tuple(
            animation._game_object for animation in animations
        )
        if len({id(game_object) for game_object in game_objects}) != len(
            game_objects
        ):
            raise ValueError(
                "parallel animations must target unique game objects; "
                "use AnimationBuilder.parallel() for one object"
            )
        self._stages.append(tuple(animations))
        return self

    def start(
        self,
        *,
        loop: bool = False,
        on_complete: (
            Callable[[tuple[GameObject, ...]], None] | None
        ) = None,
    ) -> AnimationSequenceHandle:
        """Start the composition and return one aggregate control handle."""
        if not self._stages:
            raise ValueError(
                "animation sequence must contain at least one stage"
            )
        stages = tuple(
            tuple(
                (animation._game_object, animation._build())
                for animation in stage
            )
            for stage in self._stages
        )
        game_objects = tuple(dict.fromkeys(
            game_object
            for stage in stages
            for game_object, _ in stage
        ))
        return AnimationSequenceHandle(
            stages,
            game_objects,
            loop=loop,
            on_complete=on_complete,
        )


class AnimationGroupHandle(AnimationHandle):
    """Control and inspect animations started together on multiple targets."""

    def __init__(
        self,
        handles: tuple[AnimationHandle, ...],
        game_objects: tuple[GameObject, ...],
        on_complete: (
            Callable[[tuple[GameObject, ...]], None] | None
        ),
    ) -> None:
        """Initialize a group handle from active object animation handles."""
        if not handles or len(handles) != len(game_objects):
            raise ValueError(
                "animation group handles and objects must be non-empty "
                "and have matching lengths"
            )
        self._handles = handles
        self._game_objects = game_objects
        self._on_complete = on_complete
        self._completed: set[int] = set()
        self._completion_reported = False

    @property
    def handles(self) -> tuple[AnimationHandle, ...]:
        """Individual object animation handles in target order."""
        return self._handles

    @property
    def status(self) -> BehaviourStatus:
        """Aggregate status of all animations in the group."""
        if any(
            handle.status is BehaviourStatus.RUNNING
            for handle in self._handles
        ):
            return BehaviourStatus.RUNNING
        if all(handle.completed for handle in self._handles):
            return BehaviourStatus.SUCCESS
        return BehaviourStatus.CANCELLED

    @property
    def running(self) -> bool:
        """Whether at least one group animation is actively updating."""
        return any(handle.running for handle in self._handles)

    @property
    def paused(self) -> bool:
        """Whether every still-active animation is paused."""
        active = [
            handle
            for handle in self._handles
            if handle.status is BehaviourStatus.RUNNING
        ]
        return bool(active) and all(handle.paused for handle in active)

    @property
    def completed(self) -> bool:
        """Whether every animation completed successfully."""
        return all(handle.completed for handle in self._handles)

    @property
    def cancelled(self) -> bool:
        """Whether a group animation was cancelled and none remain active."""
        return (
            not any(
                handle.status is BehaviourStatus.RUNNING
                for handle in self._handles
            )
            and any(handle.cancelled for handle in self._handles)
        )

    def pause(self) -> None:
        """Pause every active animation in the group."""
        for handle in self._handles:
            handle.pause()

    def resume(self) -> None:
        """Resume every paused animation in the group."""
        for handle in self._handles:
            handle.resume()

    def cancel(self) -> None:
        """Cancel every active animation in the group."""
        for handle in self._handles:
            handle.cancel()

    def restart(self) -> None:
        """Reset and restart every animation in the group."""
        self._completed.clear()
        self._completion_reported = False
        for handle in self._handles:
            handle.restart()

    def _complete(self, index: int) -> None:
        self._completed.add(index)
        if (
            not self._completion_reported
            and self._on_complete is not None
            and len(self._completed) == len(self._handles)
        ):
            self._completion_reported = True
            self._on_complete(self._game_objects)


class AnimationGroupBuilder:
    """Build identical animation steps for game objects or renderers."""

    def __init__(
        self,
        targets: tuple[GameObject | Renderer, ...],
    ) -> None:
        """Initialize builders for unique targets on live game objects."""
        from .components import Renderer
        from .nodes import GameObject

        if not targets:
            raise ValueError("animate_together requires at least one object")
        if len({id(target) for target in targets}) != len(targets):
            raise ValueError("animate_together targets must be unique")
        if any(
            not isinstance(target, GameObject | Renderer)
            for target in targets
        ):
            raise TypeError(
                "animate_together targets must be game objects or renderers"
            )
        game_object_list: list[GameObject] = []
        for target in targets:
            game_object = (
                target if isinstance(target, GameObject) else target.owner
            )
            if game_object is None:
                raise ValueError(
                    "animate_together cannot target an unattached renderer"
                )
            if game_object.is_deleted:
                raise ValueError(
                    "animate_together cannot target a deleted object"
                )
            game_object_list.append(game_object)
        game_objects = tuple(game_object_list)
        if len({id(game_object) for game_object in game_objects}) != len(
            game_objects
        ):
            raise ValueError(
                "animate_together targets must belong to unique game objects"
            )
        self._game_objects = game_objects
        self._builders = tuple(
            AnimationBuilder(
                game_object,
                target if isinstance(target, Renderer) else None,
            )
            for target, game_object in zip(
                targets, game_objects, strict=True
            )
        )

    def to(
        self,
        duration: float,
        easing: Easing = Ease.linear,
        **properties: AnimatableValue,
    ) -> AnimationGroupBuilder:
        """Append the same tween step for every target object."""
        for builder in self._builders:
            builder.to(duration, easing, **properties)
        return self

    def wait(self, duration: float) -> AnimationGroupBuilder:
        """Append the same delay for every target object."""
        for builder in self._builders:
            builder.wait(duration)
        return self

    def call(
        self,
        callback: Callable[[GameObject], None],
    ) -> AnimationGroupBuilder:
        """Append a callback invoked once for each target object."""
        for builder in self._builders:
            builder.call(callback)
        return self

    def repeat(
        self,
        times: int | None = None,
    ) -> AnimationGroupBuilder:
        """Repeat all accumulated steps for every target object."""
        for builder in self._builders:
            builder.repeat(times)
        return self

    def start(
        self,
        *,
        loop: bool = False,
        on_complete: (
            Callable[[tuple[GameObject, ...]], None] | None
        ) = None,
    ) -> AnimationGroupHandle:
        """Start all object animations and return one group control handle."""
        behaviours = tuple(
            builder._build() for builder in self._builders
        )
        group: AnimationGroupHandle | None = None

        def completion(index: int) -> Callable[[GameObject], None]:
            def complete(_: GameObject) -> None:
                if group is not None:
                    group._complete(index)

            return complete

        from .components import BehaviourRunner

        handles: list[AnimationHandle] = []
        for index, (game_object, behaviour) in enumerate(
            zip(self._game_objects, behaviours, strict=True)
        ):
            runner = game_object.get_component(BehaviourRunner)
            if runner is None:
                runner = game_object.add_component(BehaviourRunner())
            handles.append(runner.play_animation(
                behaviour,
                loop=loop,
                on_complete=completion(index),
            ))
        group = AnimationGroupHandle(
            tuple(handles),
            self._game_objects,
            on_complete,
        )
        return group


def animate_together(
    *targets: GameObject | Renderer,
) -> AnimationGroupBuilder:
    """Create one fluent animation builder for game objects or renderers."""
    from .nodes import GameObject
    from .components import Renderer

    if any(
        not isinstance(target, GameObject | Renderer)
        for target in targets
    ):
        raise TypeError(
            "animate_together targets must be game objects or renderers"
        )
    return AnimationGroupBuilder(targets)


def animate_parallel(
    *animations: AnimationBuilder,
) -> AnimationSequenceBuilder:
    """Compose different-object animations into one parallel stage."""
    return AnimationSequenceBuilder().parallel(*animations)


def animation_sequence(
    *animations: AnimationBuilder,
) -> AnimationSequenceBuilder:
    """Compose animations into consecutive stages."""
    builder = AnimationSequenceBuilder()
    if animations:
        builder.then(*animations)
    return builder
