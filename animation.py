"""Smooth 60 FPS card flights, 3D flips, score popups, and win particles."""

from collections.abc import Callable
from dataclasses import dataclass
import math
import random

import pygame

from card import Card
from card_renderer import CardRenderer

Point = tuple[float, float]
RGBColor = tuple[int, int, int]

VICTORY_COLORS: tuple[RGBColor, ...] = (
    (255, 224, 112),
    (244, 192, 76),
    (255, 246, 214),
    (126, 236, 182),
    (142, 206, 255),
)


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


@dataclass
class CardFlipAnimation:
    """Represents an exposed card turning from face-down to face-up in 3D."""

    card: Card
    pos: tuple[int, int]
    duration: float = 0.16
    delay: float = 0.0
    elapsed: float = 0.0

    @property
    def is_started(self) -> bool:
        """Return True once any stagger delay has elapsed."""
        return self.elapsed >= self.delay

    @property
    def is_finished(self) -> bool:
        """Return True once the flip turn-over has completed."""
        return self.elapsed >= self.delay + self.duration

    @property
    def progress(self) -> float:
        """Return normalized flip progress in [0.0, 1.0]."""
        if not self.is_started or self.duration <= 0:
            return 0.0
        return min(max((self.elapsed - self.delay) / self.duration, 0.0), 1.0)


@dataclass
class ScorePopup:
    """Non-blocking floating point delta (+10, -15) fading upward."""

    text: str
    origin: Point
    color: RGBColor
    duration: float = 0.85
    rise: float = 34.0
    elapsed: float = 0.0

    @property
    def is_finished(self) -> bool:
        """Return True once the floating label has completely faded."""
        return self.elapsed >= self.duration

    @property
    def alpha(self) -> int:
        """Return current opacity in [0, 255] with smooth tail fade."""
        if self.duration <= 0:
            return 0
        t = min(max(self.elapsed / self.duration, 0.0), 1.0)
        if t < 0.35:
            return 255
        return int(round(255 * (1.0 - (t - 0.35) / 0.65)))

    @property
    def current_pos(self) -> tuple[int, int]:
        """Return current center (x, y) as the label glides upward."""
        t = (
            min(max(self.elapsed / self.duration, 0.0), 1.0)
            if self.duration > 0
            else 1.0
        )
        eased = 1.0 - (1.0 - t) ** 2
        return (
            int(round(self.origin[0])),
            int(round(self.origin[1] - self.rise * eased)),
        )


@dataclass
class VictoryParticle:
    """Festive golden ribbon/sparkle particle drifting during Victory."""

    x: float
    y: float
    vy: float
    sway_amp: float
    sway_freq: float
    phase: float
    size: int
    color: RGBColor
    elapsed: float = 0.0


class AnimationManager:
    """Tracks card flights, 3D flips, score popups, and victory particles."""

    def __init__(self) -> None:
        self.animations: list[CardAnimation] = []
        self.flips: list[CardFlipAnimation] = []
        self.popups: list[ScorePopup] = []
        self.particles: list[VictoryParticle] = []
        self.speed_scale: float = 1.0

    @property
    def is_animating(self) -> bool:
        """Return True if at least one card flight or flip is active."""
        return bool(self.animations or self.flips)

    def clear(self) -> None:
        """Cancel all active card animations and visual overlays."""
        self.animations.clear()
        self.flips.clear()
        self.popups.clear()
        self.particles.clear()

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
        """Queue a smooth flight animation scaled by speed_scale."""
        if self.speed_scale <= 0.0:
            if on_complete is not None:
                on_complete()
            return
        self.animations.append(
            CardAnimation(
                card=card,
                start_pos=(float(start_pos[0]), float(start_pos[1])),
                end_pos=(float(end_pos[0]), float(end_pos[1])),
                duration=max(0.03, duration * self.speed_scale),
                delay=max(0.0, delay * self.speed_scale),
                arc_height=arc_height,
                on_complete=on_complete,
            )
        )

    def schedule_flip(
        self,
        card: Card,
        pos: tuple[int, int],
        duration: float = 0.16,
        delay: float = 0.0,
    ) -> None:
        """Queue a 3D horizontal turn-over animation for an exposed card."""
        if self.speed_scale <= 0.0:
            return
        self.flips.append(
            CardFlipAnimation(
                card=card,
                pos=pos,
                duration=max(0.04, duration * self.speed_scale),
                delay=max(0.0, delay * self.speed_scale),
            )
        )

    def spawn_score_popup(
        self,
        delta: int,
        center: tuple[int, int],
    ) -> None:
        """Spawn a floating '+N' or '-N' score indicator at center."""
        if delta == 0 or self.speed_scale <= 0.0:
            return
        sign = "+" if delta > 0 else ""
        color = (255, 224, 98) if delta > 0 else (246, 112, 112)
        self.popups.append(
            ScorePopup(
                text=f"{sign}{delta}",
                origin=(float(center[0]), float(center[1])),
                color=color,
            )
        )

    def spawn_victory_burst(
        self,
        width: int,
        height: int,
        count: int = 44,
    ) -> None:
        """Populate gentle celebratory particles across the screen."""
        self.particles.clear()
        if self.speed_scale <= 0.0:
            return
        rng = random.Random(777)
        span_w = max(200, width)
        span_h = max(200, height)
        for _ in range(count):
            self.particles.append(
                VictoryParticle(
                    x=rng.uniform(24.0, float(span_w - 24)),
                    y=rng.uniform(-float(span_h) * 0.55, float(span_h) * 0.35),
                    vy=rng.uniform(54.0, 118.0),
                    sway_amp=rng.uniform(12.0, 32.0),
                    sway_freq=rng.uniform(1.6, 3.4),
                    phase=rng.uniform(0.0, math.tau),
                    size=rng.randint(3, 6),
                    color=rng.choice(VICTORY_COLORS),
                )
            )

    def in_flight_card_ids(self) -> set[int]:
        """Return object IDs of all cards currently flying or flipping."""
        ids = {id(anim.card) for anim in self.animations}
        ids.update(id(flip.card) for flip in self.flips)
        return ids

    def update(
        self,
        dt: float,
        viewport_size: tuple[int, int] | None = None,
    ) -> None:
        """Advance flights, flips, popups, and particles by dt seconds."""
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

        self.flips = [
            flip
            for flip in self.flips
            if not self._advance_flip(flip, dt)
        ]
        self.popups = [
            popup
            for popup in self.popups
            if not self._advance_popup(popup, dt)
        ]

        if self.particles:
            max_h = float(viewport_size[1]) if viewport_size else 900.0
            for part in self.particles:
                part.elapsed += dt
                part.y += part.vy * dt
                if part.y > max_h + 16.0:
                    part.y = -12.0

    @staticmethod
    def _advance_flip(flip: CardFlipAnimation, dt: float) -> bool:
        """Advance flip timer and return True when finished."""
        flip.elapsed += dt
        return flip.is_finished

    @staticmethod
    def _advance_popup(popup: ScorePopup, dt: float) -> bool:
        """Advance score popup timer and return True when finished."""
        popup.elapsed += dt
        return popup.is_finished

    def draw(
        self,
        renderer: CardRenderer,
        target: pygame.Surface,
    ) -> None:
        """Render active card flips and flying cards above static piles."""
        for flip in self.flips:
            if flip.is_started:
                renderer.draw_card_flip(
                    target, flip.card, flip.pos, flip.progress
                )
            else:
                target.blit(renderer.get_back_surface(), flip.pos)

        for anim in self.animations:
            if anim.is_started:
                renderer.draw_card(
                    target,
                    anim.card,
                    anim.current_pos,
                    elevated=True,
                )

    def draw_popups(
        self,
        target: pygame.Surface,
        font: pygame.font.Font | None,
    ) -> None:
        """Render floating score delta labels with crisp dark drop shadows."""
        if font is None or not self.popups:
            return
        for popup in self.popups:
            alpha = popup.alpha
            if alpha <= 0:
                continue
            cx, cy = popup.current_pos
            shadow = font.render(popup.text, True, (10, 14, 20))
            shadow.set_alpha(min(220, alpha))
            label = font.render(popup.text, True, popup.color)
            label.set_alpha(alpha)
            lx = cx - label.get_width() // 2
            ly = cy - label.get_height() // 2
            target.blit(shadow, (lx + 1, ly + 2))
            target.blit(label, (lx, ly))

    def draw_particles(self, target: pygame.Surface) -> None:
        """Render celebratory golden sparkles behind the Victory modal."""
        if not self.particles:
            return
        for part in self.particles:
            px = int(
                round(
                    part.x
                    + part.sway_amp
                    * math.sin(part.elapsed * part.sway_freq + part.phase)
                )
            )
            py = int(round(part.y))
            sz = part.size
            pts = [
                (px, py - sz),
                (px + sz, py),
                (px, py + sz),
                (px - sz, py),
            ]
            pygame.draw.polygon(target, part.color, pts)
