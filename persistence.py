"""Persistent settings, high-score leaderboard, and full session save/load."""

from dataclasses import dataclass, field
from datetime import date, datetime
import json
import os
from pathlib import Path
from typing import Any
import uuid

from board import (
    TABLEAU_COLUMNS,
    VALID_DRAW_COUNTS,
    Board,
    MoveKind,
    MoveRecord,
)
from card import Card, Rank, Suit
from deck import DeckOrder
from scoring import GameSession, RoundSummary, _ScoreStep

DEFAULT_SAVE_PATH = Path(__file__).resolve().parent / "solitaire_save.json"
SAVE_FORMAT_VERSION = 1
MAX_HIGH_SCORES = 10

VALID_ANIMATION_SPEEDS: tuple[str, ...] = ("normal", "fast", "off")
ANIMATION_SPEED_SCALES: dict[str, float] = {
    "normal": 1.0,
    "fast": 0.48,
    "off": 0.0,
}
VALID_DECK_ORDERS: tuple[str, ...] = tuple(item.value for item in DeckOrder)


def _clamp_int(value: Any, default: int, minimum: int = 0) -> int:
    """Safely convert value to an integer >= minimum, or return default."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(minimum, int(value))


def _clamp_float(value: Any, default: float, minimum: float = 0.0) -> float:
    """Safely convert value to a float >= minimum, or return default."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(minimum, float(value))


@dataclass
class GameSettings:
    """User-configurable gameplay, visual feedback, and theme preferences."""

    draw_count: int = 1
    deck_order: str = DeckOrder.RANDOM.value
    animation_speed: str = "normal"
    auto_complete_prompt: bool = True
    drop_highlights: bool = True
    palette_index: int = 0
    background_index: int = 0
    back_index: int = 0

    def __post_init__(self) -> None:
        if self.draw_count not in VALID_DRAW_COUNTS:
            self.draw_count = 1
        if self.deck_order not in VALID_DECK_ORDERS:
            self.deck_order = DeckOrder.RANDOM.value
        if self.animation_speed not in VALID_ANIMATION_SPEEDS:
            self.animation_speed = "normal"
        self.auto_complete_prompt = bool(self.auto_complete_prompt)
        self.drop_highlights = bool(self.drop_highlights)
        self.palette_index = max(0, int(self.palette_index))
        self.background_index = max(0, int(self.background_index))
        self.back_index = max(0, int(self.back_index))

    @property
    def deck_order_enum(self) -> DeckOrder:
        """Return the active DeckOrder enum corresponding to deck_order."""
        try:
            return DeckOrder(self.deck_order)
        except ValueError:
            return DeckOrder.RANDOM

    @property
    def speed_scale(self) -> float:
        """Return duration multiplier for card and flip animations."""
        return ANIMATION_SPEED_SCALES.get(self.animation_speed, 1.0)

    def to_dict(self) -> dict[str, Any]:
        """Serialize settings into a JSON-compatible dictionary."""
        return {
            "draw_count": self.draw_count,
            "deck_order": self.deck_order,
            "animation_speed": self.animation_speed,
            "auto_complete_prompt": self.auto_complete_prompt,
            "drop_highlights": self.drop_highlights,
            "palette_index": self.palette_index,
            "background_index": self.background_index,
            "back_index": self.back_index,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> "GameSettings":
        """Deserialize settings safely with fallback defaults."""
        if not isinstance(raw, dict):
            return cls()
        draw_raw = _clamp_int(raw.get("draw_count"), 1, minimum=1)
        draw_count = draw_raw if draw_raw in VALID_DRAW_COUNTS else 1
        deck_raw = raw.get("deck_order")
        deck_order = (
            deck_raw
            if deck_raw in VALID_DECK_ORDERS
            else DeckOrder.RANDOM.value
        )
        speed_raw = raw.get("animation_speed")
        speed = (
            speed_raw if speed_raw in VALID_ANIMATION_SPEEDS else "normal"
        )
        auto_prompt = raw.get("auto_complete_prompt")
        drop_hl = raw.get("drop_highlights")
        return cls(
            draw_count=draw_count,
            deck_order=deck_order,
            animation_speed=speed,
            auto_complete_prompt=(
                auto_prompt if isinstance(auto_prompt, bool) else True
            ),
            drop_highlights=drop_hl if isinstance(drop_hl, bool) else True,
            palette_index=_clamp_int(raw.get("palette_index"), 0),
            background_index=_clamp_int(raw.get("background_index"), 0),
            back_index=_clamp_int(raw.get("back_index"), 0),
        )


@dataclass(frozen=True)
class HighScoreEntry:
    """Single all-time high score entry recorded upon winning a round."""

    score: int
    elapsed: float
    moves: int
    draw_count: int
    played_on: str

    @property
    def formatted_time(self) -> str:
        """Return elapsed duration formatted as MM:SS (or HH:MM:SS)."""
        total = max(0, int(self.elapsed))
        minutes, seconds = divmod(total, 60)
        if minutes >= 60:
            hours, minutes = divmod(minutes, 60)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    def to_dict(self) -> dict[str, Any]:
        """Serialize high score entry to a JSON dictionary."""
        return {
            "score": self.score,
            "elapsed": round(self.elapsed, 3),
            "moves": self.moves,
            "draw_count": self.draw_count,
            "played_on": self.played_on,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> "HighScoreEntry | None":
        """Parse a HighScoreEntry from raw JSON data, or None if invalid."""
        if not isinstance(raw, dict):
            return None
        score = _clamp_int(raw.get("score"), -1, minimum=-1)
        if score < 0:
            return None
        elapsed = _clamp_float(raw.get("elapsed"), 0.0)
        moves = _clamp_int(raw.get("moves"), 0)
        dc_raw = _clamp_int(raw.get("draw_count"), 1, minimum=1)
        draw_count = dc_raw if dc_raw in VALID_DRAW_COUNTS else 1
        played_raw = raw.get("played_on")
        played_on = (
            played_raw
            if isinstance(played_raw, str) and played_raw
            else date.today().isoformat()
        )
        return cls(
            score=score,
            elapsed=elapsed,
            moves=moves,
            draw_count=draw_count,
            played_on=played_on,
        )


def update_high_scores(
    existing: list[HighScoreEntry],
    score: int,
    elapsed: float,
    moves: int,
    draw_count: int,
    played_on: str | None = None,
) -> tuple[list[HighScoreEntry], bool]:
    """Insert a winning result into top high scores; return (list, is_best)."""
    stamp = played_on if played_on is not None else date.today().isoformat()
    candidate = HighScoreEntry(
        score=max(0, score),
        elapsed=max(0.0, elapsed),
        moves=max(0, moves),
        draw_count=draw_count if draw_count in VALID_DRAW_COUNTS else 1,
        played_on=stamp,
    )
    previous_best = existing[0].score if existing else -1
    merged = sorted(
        [*existing, candidate],
        key=lambda item: (-item.score, item.elapsed, item.moves),
    )[:MAX_HIGH_SCORES]
    is_new_record = candidate.score > previous_best and merged[0] == candidate
    return (merged, is_new_record)


def _serialize_card(card: Card) -> dict[str, Any]:
    """Serialize a Card instance into a compact JSON mapping."""
    return {
        "suit": card.suit.value,
        "rank": int(card.rank),
        "face_up": bool(card.face_up),
    }


def _deserialize_card(raw: Any) -> Card | None:
    """Reconstruct a Card instance from a JSON mapping, or None if invalid."""
    if not isinstance(raw, dict):
        return None
    try:
        suit = Suit(raw.get("suit"))
        rank = Rank(int(raw.get("rank")))
    except (TypeError, ValueError):
        return None
    return Card(suit=suit, rank=rank, face_up=bool(raw.get("face_up", False)))


def _serialize_move_record(record: MoveRecord) -> dict[str, Any]:
    """Serialize an atomic MoveRecord for undo/redo persistence."""
    return {
        "kind": record.kind.value,
        "cards": [_serialize_card(c) for c in record.cards],
        "source_col": record.source_col,
        "target_col": record.target_col,
        "source_suit": (
            record.source_suit.value
            if record.source_suit is not None
            else None
        ),
        "target_suit": (
            record.target_suit.value
            if record.target_suit is not None
            else None
        ),
        "flipped_source_top": record.flipped_source_top,
    }


def _deserialize_move_record(
    raw: Any,
    card_pool: dict[tuple[Suit, Rank], Card],
) -> MoveRecord | None:
    """Reconstruct a MoveRecord, resolving cards against live pile objects."""
    if not isinstance(raw, dict):
        return None
    try:
        kind = MoveKind(raw.get("kind"))
        src_suit_raw = raw.get("source_suit")
        dst_suit_raw = raw.get("target_suit")
        src_suit = Suit(src_suit_raw) if src_suit_raw is not None else None
        dst_suit = Suit(dst_suit_raw) if dst_suit_raw is not None else None
    except ValueError:
        return None

    cards_raw = raw.get("cards", [])
    if not isinstance(cards_raw, list):
        return None
    resolved_cards: list[Card] = []
    for item in cards_raw:
        parsed = _deserialize_card(item)
        if parsed is None:
            return None
        shared = card_pool.get((parsed.suit, parsed.rank))
        resolved_cards.append(shared if shared is not None else parsed)

    return MoveRecord(
        kind=kind,
        cards=tuple(resolved_cards),
        source_col=_clamp_int(raw.get("source_col"), -1, minimum=-1),
        target_col=_clamp_int(raw.get("target_col"), -1, minimum=-1),
        source_suit=src_suit,
        target_suit=dst_suit,
        flipped_source_top=bool(raw.get("flipped_source_top", False)),
    )


def serialize_session(session: GameSession) -> dict[str, Any]:
    """Serialize multi-round GameSession statistics and history."""
    return {
        "current_seed": session.current_seed,
        "current_draw_count": session.current_draw_count,
        "rounds_played": session.rounds_played,
        "rounds_won": session.rounds_won,
        "current_streak": session.current_streak,
        "best_streak": session.best_streak,
        "best_score": session.best_score,
        "best_time": session.best_time,
        "total_score": session.total_score,
        "is_new_best": session.is_new_best,
        "round_active": session._round_active,
        "round_won_recorded": session._round_won_recorded,
        "history": [
            {
                "round_number": item.round_number,
                "won": item.won,
                "final_score": item.final_score,
                "base_score": item.base_score,
                "elapsed": round(item.elapsed, 3),
                "moves": item.moves,
                "draw_count": item.draw_count,
            }
            for item in session.history
        ],
    }


def apply_session_data(session: GameSession, raw: Any) -> None:
    """Populate GameSession statistics and round history from JSON data."""
    if not isinstance(raw, dict):
        return
    seed_raw = raw.get("current_seed")
    session.current_seed = (
        int(seed_raw)
        if isinstance(seed_raw, int) and not isinstance(seed_raw, bool)
        else None
    )
    dc_raw = _clamp_int(raw.get("current_draw_count"), 1, minimum=1)
    session.current_draw_count = (
        dc_raw if dc_raw in VALID_DRAW_COUNTS else 1
    )
    session.rounds_played = _clamp_int(raw.get("rounds_played"), 0)
    session.rounds_won = _clamp_int(raw.get("rounds_won"), 0)
    session.current_streak = _clamp_int(raw.get("current_streak"), 0)
    session.best_streak = _clamp_int(raw.get("best_streak"), 0)
    session.best_score = _clamp_int(raw.get("best_score"), 0)
    bt_raw = raw.get("best_time")
    session.best_time = (
        float(bt_raw)
        if isinstance(bt_raw, (int, float))
        and not isinstance(bt_raw, bool)
        and bt_raw >= 0.0
        else None
    )
    session.total_score = _clamp_int(raw.get("total_score"), 0)
    session.is_new_best = bool(raw.get("is_new_best", False))
    session._round_active = bool(raw.get("round_active", False))
    session._round_won_recorded = bool(raw.get("round_won_recorded", False))

    session.history.clear()
    hist_raw = raw.get("history", [])
    if isinstance(hist_raw, list):
        for entry in hist_raw:
            if not isinstance(entry, dict):
                continue
            hdc = _clamp_int(entry.get("draw_count"), 1, minimum=1)
            session.history.append(
                RoundSummary(
                    round_number=_clamp_int(entry.get("round_number"), 1, 1),
                    won=bool(entry.get("won", False)),
                    final_score=_clamp_int(entry.get("final_score"), 0),
                    base_score=_clamp_int(entry.get("base_score"), 0),
                    elapsed=_clamp_float(entry.get("elapsed"), 0.0),
                    moves=_clamp_int(entry.get("moves"), 0),
                    draw_count=hdc if hdc in VALID_DRAW_COUNTS else 1,
                )
            )


def serialize_active_game(
    board: Board,
    session: GameSession,
    seen_stock_ids: set[int],
    *,
    auto_complete_dismissed: bool = False,
    initial_snapshot: Board | None = None,
) -> dict[str, Any] | None:
    """Serialize live board piles, undo/redo stacks, timer, and scorer."""
    has_cards = bool(
        board.stock
        or board.waste
        or any(board.tableau)
        or any(board.foundations.values())
    )
    if not has_cards or board.is_won():
        return None

    seen_keys: list[list[Any]] = []
    for card in [*board.stock, *board.waste]:
        if id(card) in seen_stock_ids:
            seen_keys.append([card.suit.value, int(card.rank)])

    scorer = session.scorer
    timer = session.timer
    score_steps = [
        {
            "applied_delta": step.applied_delta,
            "prev_cap": (
                [
                    step.prev_reentry_cap[0][0].value,
                    int(step.prev_reentry_cap[0][1]),
                    step.prev_reentry_cap[1],
                ]
                if step.prev_reentry_cap is not None
                else None
            ),
        }
        for step in scorer._history
    ]
    reentry_caps = [
        [suit.value, int(rank), cap]
        for (suit, rank), cap in scorer._reentry_caps.items()
    ]

    snap_payload: dict[str, Any] | None = None
    if session.current_seed is None and initial_snapshot is not None:
        snap_payload = {
            "stock": [_serialize_card(c) for c in initial_snapshot.stock],
            "waste": [_serialize_card(c) for c in initial_snapshot.waste],
            "foundations": {
                s.value: [_serialize_card(c) for c in p]
                for s, p in initial_snapshot.foundations.items()
            },
            "tableau": [
                [_serialize_card(c) for c in col]
                for col in initial_snapshot.tableau
            ],
        }

    return {
        "draw_count": board.draw_count,
        "deck_order": board.deck_order.value,
        "recycle_count": board.recycle_count,
        "stock": [_serialize_card(c) for c in board.stock],
        "waste": [_serialize_card(c) for c in board.waste],
        "foundations": {
            suit.value: [_serialize_card(c) for c in pile]
            for suit, pile in board.foundations.items()
        },
        "tableau": [
            [_serialize_card(c) for c in col] for col in board.tableau
        ],
        "undo_stack": [_serialize_move_record(r) for r in board.undo_stack],
        "redo_stack": [_serialize_move_record(r) for r in board.redo_stack],
        "seen_stock": seen_keys,
        "auto_complete_dismissed": bool(auto_complete_dismissed),
        "initial_snapshot": snap_payload,
        "timer": {
            "elapsed": round(timer.elapsed, 3),
            "started": timer.started,
            "finished": timer.finished,
        },
        "scorer": {
            "base_score": scorer.base_score,
            "moves": scorer.moves,
            "undos_used": scorer.undos_used,
            "recycle_count": scorer.recycle_count,
            "final_score": scorer.final_score,
            "won_multiplier": scorer.won_multiplier,
            "history": score_steps,
            "reentry_caps": reentry_caps,
        },
    }


def _parse_card_list(raw: Any) -> list[Card] | None:
    """Parse a JSON list of card dicts, returning None if any item fails."""
    if not isinstance(raw, list):
        return None
    cards: list[Card] = []
    for item in raw:
        card = _deserialize_card(item)
        if card is None:
            return None
        cards.append(card)
    return cards


def restore_active_game(
    raw: Any,
    board: Board,
    session: GameSession,
) -> tuple[set[int], bool, Board | None] | None:
    """Restore an in-progress board, timer, and scorer from saved JSON data.

    Returns:
        Tuple of (seen_stock_ids, auto_complete_dismissed, initial_snapshot)
        on success, or None if no valid active game is stored.
    """
    if not isinstance(raw, dict):
        return None

    stock = _parse_card_list(raw.get("stock"))
    waste = _parse_card_list(raw.get("waste"))
    fnd_raw = raw.get("foundations")
    tab_raw = raw.get("tableau")
    if (
        stock is None
        or waste is None
        or not isinstance(fnd_raw, dict)
        or not isinstance(tab_raw, list)
        or len(tab_raw) != TABLEAU_COLUMNS
    ):
        return None

    foundations: dict[Suit, list[Card]] = {}
    for suit in Suit:
        pile = _parse_card_list(fnd_raw.get(suit.value, []))
        if pile is None:
            return None
        foundations[suit] = pile

    tableau: list[list[Card]] = []
    for col_data in tab_raw:
        col = _parse_card_list(col_data)
        if col is None:
            return None
        tableau.append(col)

    all_cards = [
        *stock,
        *waste,
        *(c for p in foundations.values() for c in p),
        *(c for col in tableau for c in col),
    ]
    if not all_cards:
        return None

    card_pool: dict[tuple[Suit, Rank], Card] = {
        (c.suit, c.rank): c for c in all_cards
    }

    dc_raw = _clamp_int(raw.get("draw_count"), 1, minimum=1)
    draw_count = dc_raw if dc_raw in VALID_DRAW_COUNTS else 1
    do_raw = raw.get("deck_order")
    try:
        deck_order = DeckOrder(do_raw)
    except ValueError:
        deck_order = DeckOrder.RANDOM

    undo_stack: list[MoveRecord] = []
    for item in raw.get("undo_stack", []):
        rec = _deserialize_move_record(item, card_pool)
        if rec is None:
            undo_stack.clear()
            break
        undo_stack.append(rec)

    redo_stack: list[MoveRecord] = []
    for item in raw.get("redo_stack", []):
        rec = _deserialize_move_record(item, card_pool)
        if rec is None:
            redo_stack.clear()
            break
        redo_stack.append(rec)

    board.reset()
    board.set_draw_count(draw_count)
    board.set_deck_order(deck_order)
    board.recycle_count = _clamp_int(raw.get("recycle_count"), 0)
    board.stock = stock
    board.waste = waste
    board.foundations = foundations
    board.tableau = tableau
    board.undo_stack = undo_stack
    board.redo_stack = redo_stack

    timer_raw = raw.get("timer", {})
    if isinstance(timer_raw, dict):
        session.timer.reset()
        session.timer.elapsed = _clamp_float(timer_raw.get("elapsed"), 0.0)
        session.timer.started = bool(timer_raw.get("started", False))
        session.timer.finished = bool(timer_raw.get("finished", False))

    scorer_raw = raw.get("scorer", {})
    if isinstance(scorer_raw, dict):
        scorer = session.scorer
        scorer.reset()
        scorer.base_score = _clamp_int(scorer_raw.get("base_score"), 0)
        scorer.moves = _clamp_int(scorer_raw.get("moves"), 0)
        scorer.undos_used = _clamp_int(scorer_raw.get("undos_used"), 0)
        scorer.recycle_count = _clamp_int(scorer_raw.get("recycle_count"), 0)
        fs_raw = scorer_raw.get("final_score")
        scorer.final_score = (
            int(fs_raw)
            if isinstance(fs_raw, int) and not isinstance(fs_raw, bool)
            else None
        )
        wm_raw = scorer_raw.get("won_multiplier")
        scorer.won_multiplier = (
            float(wm_raw)
            if isinstance(wm_raw, (int, float))
            and not isinstance(wm_raw, bool)
            else None
        )
        for item in scorer_raw.get("reentry_caps", []):
            if isinstance(item, list) and len(item) == 3:
                try:
                    c_suit = Suit(item[0])
                    c_rank = Rank(int(item[1]))
                    c_val = _clamp_int(item[2], 0)
                    scorer._reentry_caps[(c_suit, c_rank)] = c_val
                except (TypeError, ValueError):
                    continue
        for step_raw in scorer_raw.get("history", []):
            if not isinstance(step_raw, dict):
                continue
            delta = int(step_raw.get("applied_delta", 0))
            prev_raw = step_raw.get("prev_cap")
            prev_cap: tuple[tuple[Suit, Rank], int | None] | None = None
            if isinstance(prev_raw, list) and len(prev_raw) == 3:
                try:
                    p_suit = Suit(prev_raw[0])
                    p_rank = Rank(int(prev_raw[1]))
                    p_val = (
                        int(prev_raw[2])
                        if isinstance(prev_raw[2], int)
                        else None
                    )
                    prev_cap = ((p_suit, p_rank), p_val)
                except (TypeError, ValueError):
                    prev_cap = None
            scorer._history.append(
                _ScoreStep(applied_delta=delta, prev_reentry_cap=prev_cap)
            )

    seen_pairs: set[tuple[str, int]] = set()
    for pair in raw.get("seen_stock", []):
        if isinstance(pair, list) and len(pair) == 2:
            try:
                seen_pairs.add((str(pair[0]), int(pair[1])))
            except (TypeError, ValueError):
                continue

    seen_ids = {id(c) for c in board.waste}
    for card in [*board.stock, *board.waste]:
        if (card.suit.value, int(card.rank)) in seen_pairs:
            seen_ids.add(id(card))

    initial_snapshot: Board | None = None
    snap_raw = raw.get("initial_snapshot")
    if isinstance(snap_raw, dict):
        s_stock = _parse_card_list(snap_raw.get("stock"))
        s_waste = _parse_card_list(snap_raw.get("waste"))
        s_fnd = snap_raw.get("foundations")
        s_tab = snap_raw.get("tableau")
        if (
            s_stock is not None
            and s_waste is not None
            and isinstance(s_fnd, dict)
            and isinstance(s_tab, list)
            and len(s_tab) == TABLEAU_COLUMNS
        ):
            snap = Board(draw_count=draw_count, deck_order=deck_order)
            snap.stock = s_stock
            snap.waste = s_waste
            ok = True
            for suit in Suit:
                sp = _parse_card_list(s_fnd.get(suit.value, []))
                if sp is None:
                    ok = False
                    break
                snap.foundations[suit] = sp
            for idx, col_d in enumerate(s_tab):
                sc = _parse_card_list(col_d)
                if sc is None:
                    ok = False
                    break
                snap.tableau[idx] = sc
            if ok:
                initial_snapshot = snap

    dismissed = bool(raw.get("auto_complete_dismissed", False))
    return (seen_ids, dismissed, initial_snapshot)


@dataclass
class SavedSessionSlot:
    """Named saved session snapshot with stats and optional live board."""

    slot_id: str
    name: str
    saved_at: str
    draw_count: int
    deck_order: str
    rounds_played: int
    rounds_won: int
    best_score: int
    current_score: int
    has_active_board: bool
    session_data: dict[str, Any]
    active_game_data: dict[str, Any] | None

    @property
    def summary_line(self) -> str:
        """Return a concise one-line status summary for the UI list."""
        order_lbl = self.deck_order.capitalize()
        status = "In Progress" if self.has_active_board else "No Active Deal"
        return (
            f"Draw {self.draw_count} ({order_lbl})  •  "
            f"Score: {self.current_score:,}  •  "
            f"Wins: {self.rounds_won}/{self.rounds_played}  •  {status}"
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize this saved session slot into a JSON dictionary."""
        return {
            "slot_id": self.slot_id,
            "name": self.name,
            "saved_at": self.saved_at,
            "draw_count": self.draw_count,
            "deck_order": self.deck_order,
            "rounds_played": self.rounds_played,
            "rounds_won": self.rounds_won,
            "best_score": self.best_score,
            "current_score": self.current_score,
            "has_active_board": self.has_active_board,
            "session": self.session_data,
            "active_game": self.active_game_data,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> "SavedSessionSlot | None":
        """Reconstruct a SavedSessionSlot from JSON, or None if invalid."""
        if not isinstance(raw, dict):
            return None
        slot_id = raw.get("slot_id")
        name = raw.get("name")
        if not isinstance(slot_id, str) or not slot_id:
            return None
        clean_name = (
            name.strip()[:28]
            if isinstance(name, str) and name.strip()
            else "Saved Session"
        )
        saved_raw = raw.get("saved_at")
        saved_at = (
            saved_raw
            if isinstance(saved_raw, str) and saved_raw
            else datetime.now().strftime("%Y-%m-%d %H:%M")
        )
        dc_raw = _clamp_int(raw.get("draw_count"), 1, minimum=1)
        draw_count = dc_raw if dc_raw in VALID_DRAW_COUNTS else 1
        do_raw = raw.get("deck_order")
        deck_order = (
            do_raw
            if do_raw in VALID_DECK_ORDERS
            else DeckOrder.RANDOM.value
        )
        sess_raw = raw.get("session")
        session_data = sess_raw if isinstance(sess_raw, dict) else {}
        game_raw = raw.get("active_game")
        active_game = game_raw if isinstance(game_raw, dict) else None
        return cls(
            slot_id=slot_id,
            name=clean_name,
            saved_at=saved_at,
            draw_count=draw_count,
            deck_order=deck_order,
            rounds_played=_clamp_int(raw.get("rounds_played"), 0),
            rounds_won=_clamp_int(raw.get("rounds_won"), 0),
            best_score=_clamp_int(raw.get("best_score"), 0),
            current_score=_clamp_int(raw.get("current_score"), 0),
            has_active_board=active_game is not None,
            session_data=session_data,
            active_game_data=active_game,
        )


def build_session_slot(
    name: str,
    board: Board,
    session: GameSession,
    seen_stock_ids: set[int],
    *,
    slot_id: str | None = None,
    auto_complete_dismissed: bool = False,
    initial_snapshot: Board | None = None,
) -> SavedSessionSlot:
    """Create a named SavedSessionSlot capturing current session and board."""
    resolved_id = slot_id if slot_id else uuid.uuid4().hex[:8]
    clean_name = name.strip()[:28] if name.strip() else "Saved Session"
    active_payload = serialize_active_game(
        board,
        session,
        seen_stock_ids,
        auto_complete_dismissed=auto_complete_dismissed,
        initial_snapshot=initial_snapshot,
    )
    return SavedSessionSlot(
        slot_id=resolved_id,
        name=clean_name,
        saved_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        draw_count=board.draw_count,
        deck_order=board.deck_order.value,
        rounds_played=session.rounds_played,
        rounds_won=session.rounds_won,
        best_score=session.best_score,
        current_score=session.scorer.display_score,
        has_active_board=active_payload is not None,
        session_data=serialize_session(session),
        active_game_data=active_payload,
    )


@dataclass
class SavePayload:
    """Top-level parsed snapshot loaded from disk by PersistenceManager."""

    settings: GameSettings
    high_scores: list[HighScoreEntry]
    session_data: dict[str, Any]
    active_game_data: dict[str, Any] | None
    saved_sessions: list[SavedSessionSlot] = field(default_factory=list)
    active_slot_id: str | None = None


class PersistenceManager:
    """Reads and atomically writes JSON save files for Solitaire."""

    def __init__(self, path: Path | None = DEFAULT_SAVE_PATH) -> None:
        self.path: Path | None = path

    @property
    def enabled(self) -> bool:
        """Return True when disk persistence has a target file path."""
        return self.path is not None

    def exists(self) -> bool:
        """Return True if a save file currently exists on disk."""
        return self.path is not None and self.path.is_file()

    def load(self) -> SavePayload | None:
        """Load and validate save data from disk, or return None on error."""
        if self.path is None or not self.path.is_file():
            return None
        try:
            content = self.path.read_text(encoding="utf-8")
            raw = json.loads(content)
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(raw, dict):
            return None

        settings = GameSettings.from_dict(raw.get("settings"))
        scores_raw = raw.get("high_scores", [])
        high_scores: list[HighScoreEntry] = []
        if isinstance(scores_raw, list):
            for item in scores_raw:
                parsed = HighScoreEntry.from_dict(item)
                if parsed is not None:
                    high_scores.append(parsed)
        high_scores.sort(
            key=lambda entry: (-entry.score, entry.elapsed, entry.moves)
        )
        high_scores = high_scores[:MAX_HIGH_SCORES]

        sess_raw = raw.get("session")
        session_data = sess_raw if isinstance(sess_raw, dict) else {}
        game_raw = raw.get("active_game")
        active_game = game_raw if isinstance(game_raw, dict) else None

        slots_raw = raw.get("saved_sessions", [])
        saved_sessions: list[SavedSessionSlot] = []
        seen_slot_ids: set[str] = set()
        if isinstance(slots_raw, list):
            for item in slots_raw:
                slot = SavedSessionSlot.from_dict(item)
                if slot is not None and slot.slot_id not in seen_slot_ids:
                    seen_slot_ids.add(slot.slot_id)
                    saved_sessions.append(slot)

        active_id_raw = raw.get("active_slot_id")
        active_slot_id = (
            active_id_raw
            if isinstance(active_id_raw, str)
            and active_id_raw in seen_slot_ids
            else None
        )

        return SavePayload(
            settings=settings,
            high_scores=high_scores,
            session_data=session_data,
            active_game_data=active_game,
            saved_sessions=saved_sessions,
            active_slot_id=active_slot_id,
        )

    def save(
        self,
        *,
        settings: GameSettings,
        high_scores: list[HighScoreEntry],
        session: GameSession,
        board: Board,
        seen_stock_ids: set[int],
        saved_sessions: list[SavedSessionSlot] | None = None,
        active_slot_id: str | None = None,
        auto_complete_dismissed: bool = False,
        initial_snapshot: Board | None = None,
    ) -> bool:
        """Atomically write settings, high scores, slots, and live board."""
        if self.path is None:
            return False

        slots_list = saved_sessions if saved_sessions is not None else []
        payload = {
            "version": SAVE_FORMAT_VERSION,
            "settings": settings.to_dict(),
            "high_scores": [item.to_dict() for item in high_scores],
            "active_slot_id": active_slot_id,
            "saved_sessions": [slot.to_dict() for slot in slots_list],
            "session": serialize_session(session),
            "active_game": serialize_active_game(
                board,
                session,
                seen_stock_ids,
                auto_complete_dismissed=auto_complete_dismissed,
                initial_snapshot=initial_snapshot,
            ),
        }
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            serialized = json.dumps(payload, indent=2)
            tmp_path.write_text(serialized, encoding="utf-8")
            os.replace(tmp_path, self.path)
            return True
        except OSError:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            return False
