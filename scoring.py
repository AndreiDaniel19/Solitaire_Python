"""Game timer and Klondike scoring engine with time-based win multiplier."""

from dataclasses import dataclass

from board import MoveKind, MoveRecord
from card import Rank, Suit

PTS_WASTE_TO_TABLEAU = 5
PTS_TO_FOUNDATION = 10
PTS_FLIP_TABLEAU = 5
PENALTY_FOUNDATION_TO_TABLEAU = 15
PENALTY_RECYCLE_DRAW_1 = 100
PENALTY_RECYCLE_MULTI = 20
PENALTY_UNDO = 5

FREE_RECYCLES: dict[int, int] = {
    1: 0,
    2: 2,
    3: 3,
}

MULTIPLIER_WINDOW_MINUTES = 10.0
MIN_MULTIPLIER = 1.0

CardKey = tuple[Suit, Rank]


@dataclass(frozen=True)
class _ScoreStep:
    """Undo snapshot storing the exact applied score delta of one move."""

    applied_delta: int
    prev_reentry_cap: tuple[CardKey, int | None] | None = None


class GameTimer:
    """Elapsed round timer with first-move start, pause, and multiplier."""

    def __init__(self) -> None:
        self.elapsed: float = 0.0
        self.started: bool = False
        self.paused: bool = False
        self.finished: bool = False

    def reset(self) -> None:
        """Reset elapsed time and lifecycle flags for a fresh deal."""
        self.elapsed = 0.0
        self.started = False
        self.paused = False
        self.finished = False

    def start(self) -> None:
        """Mark the timer as started once the first move occurs."""
        if not self.finished:
            self.started = True

    def pause(self) -> None:
        """Temporarily suspend time accumulation (e.g., modal open)."""
        self.paused = True

    def resume(self) -> None:
        """Resume time accumulation if the round has not ended."""
        if not self.finished:
            self.paused = False

    def stop(self) -> None:
        """Freeze the timer when the round ends or auto-complete begins."""
        self.finished = True
        self.paused = False

    def reopen(self) -> None:
        """Unfreeze the timer when undoing out of a deadlocked loss state."""
        self.finished = False

    def tick(self, dt: float) -> None:
        """Advance elapsed seconds by dt while the round is actively played."""
        if dt <= 0.0 or not self.started or self.paused or self.finished:
            return
        self.elapsed += dt

    @property
    def is_running(self) -> bool:
        """Return True when the timer is actively counting up."""
        return self.started and not self.paused and not self.finished

    @property
    def formatted(self) -> str:
        """Return elapsed time formatted as MM:SS (or HH:MM:SS if >= 1h)."""
        total_seconds = max(0, int(self.elapsed))
        minutes, seconds = divmod(total_seconds, 60)
        if minutes >= 60:
            hours, minutes = divmod(minutes, 60)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    @property
    def multiplier(self) -> float:
        """Return live win multiplier in [1.0, 11.0] over a 10-min window."""
        elapsed_minutes = max(0.0, self.elapsed) / 60.0
        remaining = max(0.0, MULTIPLIER_WINDOW_MINUTES - elapsed_minutes)
        return MIN_MULTIPLIER + remaining


class ScoreTracker:
    """Tracks Klondike move points, undo penalties, and final win bonus."""

    def __init__(self) -> None:
        self.base_score: int = 0
        self.moves: int = 0
        self.recycle_count: int = 0
        self.final_score: int | None = None
        self.won_multiplier: float | None = None
        self._history: list[_ScoreStep] = []
        self._reentry_caps: dict[CardKey, int] = {}

    def reset(self) -> None:
        """Clear score, move count, recycle count, and undo history."""
        self.base_score = 0
        self.moves = 0
        self.recycle_count = 0
        self.final_score = None
        self.won_multiplier = None
        self._history.clear()
        self._reentry_caps.clear()

    @property
    def display_score(self) -> int:
        """Return locked final score on victory, otherwise live base score."""
        if self.final_score is not None:
            return self.final_score
        return self.base_score

    def calculate_final_score(self, multiplier: float) -> int:
        """Compute rounded final victory score for a given time multiplier."""
        clamped = max(MIN_MULTIPLIER, multiplier)
        return int(round(self.base_score * clamped))

    def finalize_win(self, multiplier: float) -> int:
        """Lock in the victory multiplier and final score once won."""
        if self.final_score is None:
            self.won_multiplier = max(MIN_MULTIPLIER, multiplier)
            self.final_score = self.calculate_final_score(self.won_multiplier)
        return self.final_score

    def _recycle_delta(self, draw_count: int) -> int:
        """Return point penalty (<= 0) for the current stock recycle."""
        free_limit = FREE_RECYCLES.get(draw_count, 0)
        if self.recycle_count <= free_limit:
            return 0
        if draw_count == 1:
            return -PENALTY_RECYCLE_DRAW_1
        return -PENALTY_RECYCLE_MULTI

    def record_move(self, record: MoveRecord, draw_count: int = 1) -> int:
        """Score an executed board move and return the applied score delta."""
        kind = record.kind
        raw_delta = 0
        prev_cap: tuple[CardKey, int | None] | None = None

        if kind == MoveKind.WASTE_TO_TABLEAU:
            raw_delta = PTS_WASTE_TO_TABLEAU
        elif kind in (
            MoveKind.WASTE_TO_FOUNDATION,
            MoveKind.TABLEAU_TO_FOUNDATION,
        ):
            foundation_pts = PTS_TO_FOUNDATION
            if record.cards:
                card = record.cards[0]
                key: CardKey = (card.suit, card.rank)
                if key in self._reentry_caps:
                    old_cap = self._reentry_caps.pop(key)
                    foundation_pts = old_cap
                    prev_cap = (key, old_cap)
            flip_pts = (
                PTS_FLIP_TABLEAU
                if (
                    kind == MoveKind.TABLEAU_TO_FOUNDATION
                    and record.flipped_source_top
                )
                else 0
            )
            raw_delta = foundation_pts + flip_pts
        elif kind == MoveKind.TABLEAU_TO_TABLEAU:
            if record.flipped_source_top:
                raw_delta = PTS_FLIP_TABLEAU
        elif kind == MoveKind.FOUNDATION_TO_TABLEAU:
            raw_delta = -PENALTY_FOUNDATION_TO_TABLEAU
        elif kind == MoveKind.STOCK_RECYCLE:
            self.recycle_count += 1
            raw_delta = self._recycle_delta(draw_count)

        old_score = self.base_score
        new_score = max(0, old_score + raw_delta)
        applied_delta = new_score - old_score
        self.base_score = new_score

        if kind == MoveKind.FOUNDATION_TO_TABLEAU and record.cards:
            card = record.cards[0]
            key = (card.suit, card.rank)
            old_cap_val = self._reentry_caps.get(key)
            prev_cap = (key, old_cap_val)
            paid = -applied_delta
            net_pull_cost = PENALTY_FOUNDATION_TO_TABLEAU - PTS_TO_FOUNDATION
            self._reentry_caps[key] = max(0, paid - net_pull_cost)

        self._history.append(
            _ScoreStep(
                applied_delta=applied_delta,
                prev_reentry_cap=prev_cap,
            )
        )
        self.moves += 1
        return applied_delta

    def record_undo(self, record: MoveRecord) -> int:
        """Revert the last move's score delta and apply the undo penalty."""
        if not self._history:
            return 0

        step = self._history.pop()
        if record.kind == MoveKind.STOCK_RECYCLE:
            self.recycle_count = max(0, self.recycle_count - 1)

        if step.prev_reentry_cap is not None:
            key, old_cap = step.prev_reentry_cap
            if old_cap is None:
                self._reentry_caps.pop(key, None)
            else:
                self._reentry_caps[key] = old_cap

        self.final_score = None
        self.won_multiplier = None

        old_score = self.base_score
        restored = max(0, old_score - step.applied_delta)
        new_score = max(0, restored - PENALTY_UNDO)
        self.base_score = new_score
        return new_score - old_score

    def record_redo(self, record: MoveRecord, draw_count: int = 1) -> int:
        """Re-score a redone board move and return the applied score delta."""
        return self.record_move(record, draw_count=draw_count)
