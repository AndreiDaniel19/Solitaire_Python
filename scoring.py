"""Timer, Klondike scoring engine, and multi-round session management."""

from dataclasses import dataclass
import random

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
        self.undos_used: int = 0
        self.recycle_count: int = 0
        self.final_score: int | None = None
        self.won_multiplier: float | None = None
        self._history: list[_ScoreStep] = []
        self._reentry_caps: dict[CardKey, int] = {}

    def reset(self) -> None:
        """Clear score, move count, recycle count, and undo history."""
        self.base_score = 0
        self.moves = 0
        self.undos_used = 0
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
        self.undos_used += 1
        return new_score - old_score

    def record_redo(self, record: MoveRecord, draw_count: int = 1) -> int:
        """Re-score a redone board move and return the applied score delta."""
        return self.record_move(record, draw_count=draw_count)


@dataclass(frozen=True)
class RoundSummary:
    """Immutable snapshot of a completed or abandoned round in a session."""

    round_number: int
    won: bool
    final_score: int
    base_score: int
    elapsed: float
    moves: int
    draw_count: int


class GameSession:
    """Manages multi-round session statistics and deal seed replay."""

    def __init__(
        self,
        timer: GameTimer | None = None,
        scorer: ScoreTracker | None = None,
    ) -> None:
        self.timer: GameTimer = timer if timer is not None else GameTimer()
        self.scorer: ScoreTracker = (
            scorer if scorer is not None else ScoreTracker()
        )
        self.current_seed: int | None = None
        self.current_draw_count: int = 1
        self.rounds_played: int = 0
        self.rounds_won: int = 0
        self.current_streak: int = 0
        self.best_streak: int = 0
        self.best_score: int = 0
        self.best_time: float | None = None
        self.total_score: int = 0
        self.is_new_best: bool = False
        self.history: list[RoundSummary] = []
        self._round_active: bool = False
        self._round_won_recorded: bool = False

    def _archive_unfinished_round(self) -> None:
        """Record an active non-winning round before starting another deal."""
        if not self._round_active or self._round_won_recorded:
            return
        self.current_streak = 0
        pts = self.scorer.base_score
        self.total_score += pts
        self.history.append(
            RoundSummary(
                round_number=self.rounds_played,
                won=False,
                final_score=pts,
                base_score=pts,
                elapsed=self.timer.elapsed,
                moves=self.scorer.moves,
                draw_count=self.current_draw_count,
            )
        )

    def begin_round(
        self,
        seed: int | None = None,
        *,
        draw_count: int = 1,
    ) -> int:
        """Archive active round, reset round state, and return deal seed."""
        self._archive_unfinished_round()
        resolved_seed = (
            seed if seed is not None else random.randrange(2**32)
        )
        self.current_seed = resolved_seed
        self.current_draw_count = draw_count
        self._round_active = False
        self._round_won_recorded = False
        self.is_new_best = False
        self.timer.reset()
        self.scorer.reset()
        return resolved_seed

    def restart_round(self) -> int:
        """Restart the current deal with the same seed and draw count."""
        return self.begin_round(
            seed=self.current_seed,
            draw_count=self.current_draw_count,
        )

    def mark_move_made(self) -> None:
        """Count the current round as played once its first move occurs."""
        if not self._round_active:
            self._round_active = True
            self.rounds_played += 1

    def record_win(self) -> int:
        """Finalize victory score and update session-wide records once."""
        self.mark_move_made()
        final_pts = self.scorer.finalize_win(self.timer.multiplier)
        if not self._round_won_recorded:
            self._round_won_recorded = True
            self.rounds_won += 1
            self.current_streak += 1
            if self.current_streak > self.best_streak:
                self.best_streak = self.current_streak
            self.total_score += final_pts
            if final_pts > self.best_score:
                self.best_score = final_pts
                self.is_new_best = True
            if self.best_time is None or self.timer.elapsed < self.best_time:
                self.best_time = self.timer.elapsed
            self.history.append(
                RoundSummary(
                    round_number=self.rounds_played,
                    won=True,
                    final_score=final_pts,
                    base_score=self.scorer.base_score,
                    elapsed=self.timer.elapsed,
                    moves=self.scorer.moves,
                    draw_count=self.current_draw_count,
                )
            )
        return final_pts

    def reset_session(self) -> None:
        """Clear all accumulated session statistics while keeping the deal."""
        self.rounds_played = 0
        self.rounds_won = 0
        self.current_streak = 0
        self.best_streak = 0
        self.best_score = 0
        self.best_time = None
        self.total_score = 0
        self.is_new_best = False
        self.history.clear()
        self._round_active = False
        self._round_won_recorded = self.scorer.final_score is not None

    @property
    def win_rate(self) -> float:
        """Return session win percentage in [0.0, 100.0]."""
        if self.rounds_played == 0:
            return 0.0
        return (self.rounds_won / self.rounds_played) * 100.0

    @property
    def formatted_best_time(self) -> str:
        """Return fastest winning time formatted as MM:SS, or --:--."""
        return self._format_duration(self.best_time)

    @property
    def formatted_avg_time(self) -> str:
        """Return average winning round duration formatted as MM:SS."""
        wins = [item.elapsed for item in self.history if item.won]
        if not wins:
            return "--:--"
        return self._format_duration(sum(wins) / len(wins))

    @staticmethod
    def _format_duration(seconds_val: float | None) -> str:
        """Format optional elapsed seconds as MM:SS (or --:-- if None)."""
        if seconds_val is None:
            return "--:--"
        total_seconds = max(0, int(seconds_val))
        minutes, seconds = divmod(total_seconds, 60)
        if minutes >= 60:
            hours, minutes = divmod(minutes, 60)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

