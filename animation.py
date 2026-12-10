"""Smooth 60 FPS card movement animation system using cubic ease-out."""

from collections.abc import Callable
from dataclasses import dataclass

import pygame

from card import Card
from card_renderer import CardRenderer

Point = tuple[float, float]


@dataclass
class CardAnimation:
    """Represents a single card gliding between two screen positions."""

    card: Card
    start_pos: Point
    end_pos: Point
    duration: float = 0.22
    delay: float = 0.0
    arc_height: float = 0.0
    elapsed: float = 0.0
    on_complete: Callable[[], None] | None = None

    @property
    def is_started(self) -> bool:
        """Return True once the initial stagger delay has elapsed."""
        return self.elapsed >= self.delay

    @property
    def is_finished(self) -> bool:
        """Return True once both delay and flight duration have elapsed."""
        return self.elapsed >= self.delay + self.duration

    @property
    def current_pos(self) -> tuple[int, int]:
        """Compute current interpolated (x, y) using cubic ease-out."""
        if not self.is_started or self.duration <= 0:
            return (int(self.start_pos[0]), int(self.start_pos[1]))

        raw_t = (self.elapsed - self.delay) / self.duration
        clamped_t = min(max(raw_t, 0.0), 1.0)
        eased_t = 1.0 - (1.0 - clamped_t) ** 3
        arc_lift = 4.0 * self.arc_height * clamped_t * (1.0 - clamped_t)

        x = self.start_pos[0] + (self.end_pos[0] - self.start_pos[0]) * eased_t
        y = (
            self.start_pos[1]
            + (self.end_pos[1] - self.start_pos[1]) * eased_t
            - arc_lift
        )
        return (int(round(x)), int(round(y)))


class AnimationManager:
    """Tracks active card animations and renders cards currently in flight."""

    def __init__(self) -> None:
        self.animations: list[CardAnimation] = []

    @property
    def is_animating(self) -> bool:
        """Return True if at least one card animation is active."""
        return bool(self.animations)

    def clear(self) -> None:
        """Cancel all pending and active animations immediately."""
        self.animations.clear()

    def schedule(
        self,
        card: Card,
        start_pos: tuple[int, int],
        end_pos: tuple[int, int],
        duration: float = 0.22,
        delay: float = 0.0,
        arc_height: float = 0.0,
        on_complete: Callable[[], None] | None = None,
    ) -> None:
        """Queue a smooth flight animation for card."""
        self.animations.append(
            CardAnimation(
                card=card,
                start_pos=(float(start_pos[0]), float(start_pos[1])),
                end_pos=(float(end_pos[0]), float(end_pos[1])),
                duration=duration,
                delay=delay,
                arc_height=arc_height,
                on_complete=on_complete,
            )
        )

    def in_flight_card_ids(self) -> set[int]:
        """Return object IDs of all cards queued or currently flying."""
        return {id(anim.card) for anim in self.animations}

    def update(self, dt: float) -> None:
        """Advance animation timers by dt seconds and fire completion hooks."""
        remaining: list[CardAnimation] = []
        callbacks: list[Callable[[], None]] = []

        for anim in self.animations:
            anim.elapsed += dt
            if anim.is_finished:
                if anim.on_complete is not None:
                    callbacks.append(anim.on_complete)
            else:
                remaining.append(anim)

        self.animations = remaining
        for callback in callbacks:
            callback()

    def draw(
        self,
        renderer: CardRenderer,
        target: pygame.Surface,
    ) -> None:
        """Render all started animations above static board piles."""
        for anim in self.animations:
            if anim.is_started:
                renderer.draw_card(
                    target,
                    anim.card,
                    anim.current_pos,
                    elevated=True,
                )
