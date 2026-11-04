# Animation, particles, and trails

## Property animation

Game objects expose a fluent animation builder:

```python
# Assume player exists.
handle = player.animate().to(0.5, x=400, opacity=255).start()
handle.pause()
handle.resume()

if player.is_animating:
    print("The animation is active")
```

Behaviours support waits, callbacks, easing, parallel work, and repetition.
Numbers, vectors, and RGB/RGBA colors can be interpolated. Starting another
object animation replaces the previous object animation; GUI widgets use
named animation channels instead. `is_animating` remains true while an object
animation is paused and becomes false when it completes or is cancelled.

Use `animate_together()` when multiple game objects or renderer components
should follow the same steps:

```python
handle = g.animate_together(title_text, instruction_text).to(
    1,
    g.Ease.out_quad,
    opacity=0,
).start()

handle.pause()
handle.resume()
```

The returned `AnimationHandle` controls every animation and completes only
after all of them complete. Renderer components can be passed directly to target
their properties explicitly. Each target must belong to a different game
object because an object has one active animation runner. Starting another
animation on one of the objects still replaces that object's active animation.

Use `animate_parallel()` when objects need different timelines that start
together:

```python
handle = g.animate_parallel(
    player.animate().to(0.4, x=enemy.x),
    sword.animate().to(0.2, rotation=-30).to(0.2, rotation=0),
).start()
```

Use `animation_sequence()` to run different-object animations in order.
Parallel stages can be mixed into the sequence:

```python
handle = (
    g.animation_sequence()
    .parallel(player_lunge, sword_swing)
    .then(player_return)
    .start()
)
```

Every builder returns the common `AnimationHandle` type. A composition handle
pauses, resumes, cancels, or restarts the active stage as one unit. A parallel
stage requires unique game objects; combine animations on one object with
`object.animate().parallel(...)` instead.

See the [behaviours API](../api/behaviours.md) for sequencing and cancellation
semantics.

## Particles

`ParticleEffect` attaches reusable `.particle.json` definitions to an object.
Definitions can contain multiple emitters, spawn shapes, bursts, motion,
appearance, and deterministic seeds.

The editor's Particles panel edits assets with isolated play, pause, restart,
stop, and step controls. Built-in presets include fire, smoke, sparks,
explosion, rain, and snow. Presets become ordinary project assets, not hidden
engine state.

The [particle definitions reference](../api/particles.md) documents the data
model; component playback methods are in the
[components reference](../api/components.md).

## Trails

`TrailRenderer` records bounded world-space samples for tire marks and other
motion trails. Width, fade, texture, and lifetime determine their appearance.
Trails are distinct from ordinary sprite animation and do not replace
physics or collision geometry.
