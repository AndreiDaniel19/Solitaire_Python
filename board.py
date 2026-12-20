"""Solitaire board state, move execution, undo/redo, and end-game checks."""

from dataclasses import dataclass
from enum import Enum

from card import Card, Rank, Suit
from deck import Deck, DeckOrder
from rules import (
    can_draw_from_stock,
    can_move_to_foundation,
    can_move_to_tableau,
)

TABLEAU_COLUMNS = 7
CARDS_PER_SUIT = 13
VALID_DRAW_COUNTS = (1, 2, 3)


class MoveKind(Enum):
    """Atomic board move categories tracked for undo and redo."""

    STOCK_DRAW = "stock_draw"
    STOCK_RECYCLE = "stock_recycle"
    WASTE_TO_FOUNDATION = "waste_to_foundation"
    WASTE_TO_TABLEAU = "waste_to_tableau"
    TABLEAU_TO_FOUNDATION = "tableau_to_foundation"
    TABLEAU_TO_TABLEAU = "tableau_to_tableau"
    FOUNDATION_TO_TABLEAU = "foundation_to_tableau"


@dataclass(frozen=True)
class ProductiveHint:
    """Describes a concrete progress-making move on the board."""

    kind: str
    src_col: int = -1
    card_idx: int = -1
    dst_col: int = -1
    suit: Suit | None = None


@dataclass(frozen=True)
class MoveRecord:
    """Immutable delta describing one executed board move."""

    kind: MoveKind
    cards: tuple[Card, ...] = ()
    source_col: int = -1
    target_col: int = -1
    source_suit: Suit | None = None
    target_suit: Suit | None = None
    flipped_source_top: bool = False


class Board:
    """Logical representation of the Klondike Solitaire table."""

    def __init__(
        self,
        draw_count: int = 1,
        deck_order: DeckOrder = DeckOrder.RANDOM,
    ) -> None:
        if draw_count not in VALID_DRAW_COUNTS:
            raise ValueError(f"draw_count must be one of {VALID_DRAW_COUNTS}.")
        if not isinstance(deck_order, DeckOrder):
            raise ValueError("deck_order must be a DeckOrder enum member.")
        self.draw_count: int = draw_count
        self.deck_order: DeckOrder = deck_order
        self.recycle_count: int = 0
        self.stock: list[Card] = []
        self.waste: list[Card] = []
        self.foundations: dict[Suit, list[Card]] = {suit: [] for suit in Suit}
        self.tableau: list[list[Card]] = [[] for _ in range(TABLEAU_COLUMNS)]
        self.undo_stack: list[MoveRecord] = []
        self.redo_stack: list[MoveRecord] = []

    def set_draw_count(self, draw_count: int) -> None:
        """Configure how many cards are drawn per stock click (1, 2, or 3)."""
        if draw_count not in VALID_DRAW_COUNTS:
            raise ValueError(f"draw_count must be one of {VALID_DRAW_COUNTS}.")
        self.draw_count = draw_count

    def set_deck_order(self, deck_order: DeckOrder) -> None:
        """Configure the deck ordering mode used for new deals."""
        if not isinstance(deck_order, DeckOrder):
            raise ValueError("deck_order must be a DeckOrder enum member.")
        self.deck_order = deck_order

    def reset(self) -> None:
        """Clear all piles, recycle counter, and move history stacks."""
        self.stock.clear()
        self.waste.clear()
        for pile in self.foundations.values():
            pile.clear()
        for column in self.tableau:
            column.clear()
        self.recycle_count = 0
        self.undo_stack.clear()
        self.redo_stack.clear()

    def deal_new_game(
        self,
        seed: int | None = None,
        *,
        deck_order: DeckOrder | None = None,
    ) -> int | None:
        """Initialize a 52-card deck in configured order and deal cards."""
        if deck_order is not None:
            self.set_deck_order(deck_order)
        self.reset()
        deck = Deck()
        resolved_seed = deck.prepare(order=self.deck_order, seed=seed)

        for row in range(TABLEAU_COLUMNS):
            for col in range(row, TABLEAU_COLUMNS):
                card = deck.draw()
                card.face_up = col == row
                self.tableau[col].append(card)

        self.stock = list(deck.cards)
        deck.cards.clear()
        return resolved_seed

    def _is_valid_column(self, col_index: int) -> bool:
        """Check if a tableau column index is within valid bounds."""
        return 0 <= col_index < TABLEAU_COLUMNS

    def _reveal_tableau_top(self, col_index: int) -> bool:
        """Flip the exposed bottommost card of col_index if it is face down."""
        column = self.tableau[col_index]
        if column and not column[-1].face_up:
            column[-1].face_up = True
            return True
        return False

    # --- Move Validation Queries ---

    def can_draw_stock(self) -> bool:
        """Check if drawing from stock or recycling waste is allowed."""
        return can_draw_from_stock(self.stock, self.waste)

    def can_move_waste_to_foundation(
        self,
        target_suit: Suit | None = None,
    ) -> bool:
        """Check if the top waste card can move to a foundation pile."""
        if not self.waste:
            return False
        card = self.waste[-1]
        suit = target_suit if target_suit is not None else card.suit
        return can_move_to_foundation(card, suit, self.foundations[suit])

    def can_move_waste_to_tableau(self, target_col: int) -> bool:
        """Check if the top waste card can move onto a tableau column."""
        if not self.waste or not self._is_valid_column(target_col):
            return False
        return can_move_to_tableau([self.waste[-1]], self.tableau[target_col])

    def can_move_tableau_to_foundation(
        self,
        source_col: int,
        target_suit: Suit | None = None,
    ) -> bool:
        """Check if the top card of a tableau column fits a foundation."""
        if (
            not self._is_valid_column(source_col)
            or not self.tableau[source_col]
        ):
            return False
        card = self.tableau[source_col][-1]
        suit = target_suit if target_suit is not None else card.suit
        return can_move_to_foundation(card, suit, self.foundations[suit])

    def can_move_tableau_to_tableau(
        self,
        source_col: int,
        start_index: int,
        target_col: int,
    ) -> bool:
        """Check if a slice of cards can move between two tableau columns."""
        if (
            source_col == target_col
            or not self._is_valid_column(source_col)
            or not self._is_valid_column(target_col)
        ):
            return False

        column = self.tableau[source_col]
        if not (0 <= start_index < len(column)):
            return False

        moving_cards = column[start_index:]
        return can_move_to_tableau(moving_cards, self.tableau[target_col])

    def can_move_foundation_to_tableau(
        self,
        source_suit: Suit,
        target_col: int,
    ) -> bool:
        """Check if the top card of a foundation pile can move to tableau."""
        pile = self.foundations[source_suit]
        if not pile or not self._is_valid_column(target_col):
            return False
        return can_move_to_tableau([pile[-1]], self.tableau[target_col])

    # --- Move Execution & Undo/Redo ---

    def _record_move(self, record: MoveRecord) -> None:
        """Push a new move onto undo history and clear redo history."""
        self.undo_stack.append(record)
        self.redo_stack.clear()

    def can_undo(self) -> bool:
        """Return True if at least one move can be undone."""
        return bool(self.undo_stack)

    def can_redo(self) -> bool:
        """Return True if at least one undone move can be reapplied."""
        return bool(self.redo_stack)

    def draw_from_stock(self) -> list[Card]:
        """Draw up to draw_count cards from stock, or recycle waste."""
        if not self.can_draw_stock():
            return []

        if self.stock:
            count = min(self.draw_count, len(self.stock))
            drawn: list[Card] = []
            for _ in range(count):
                card = self.stock.pop()
                card.face_up = True
                self.waste.append(card)
                drawn.append(card)
            self._record_move(
                MoveRecord(kind=MoveKind.STOCK_DRAW, cards=tuple(drawn))
            )
            return drawn

        recycled: list[Card] = []
        while self.waste:
            card = self.waste.pop()
            card.face_up = False
            self.stock.append(card)
            recycled.append(card)
        self.recycle_count += 1
        self._record_move(
            MoveRecord(kind=MoveKind.STOCK_RECYCLE, cards=tuple(recycled))
        )
        return []

    def move_waste_to_foundation(
        self,
        target_suit: Suit | None = None,
    ) -> bool:
        """Move the top waste card onto a foundation pile if legal."""
        if not self.can_move_waste_to_foundation(target_suit):
            return False
        card = self.waste.pop()
        suit = target_suit if target_suit is not None else card.suit
        self.foundations[suit].append(card)
        self._record_move(
            MoveRecord(
                kind=MoveKind.WASTE_TO_FOUNDATION,
                cards=(card,),
                target_suit=suit,
            )
        )
        return True

    def move_waste_to_tableau(self, target_col: int) -> bool:
        """Move the top waste card onto target_col if legal."""
        if not self.can_move_waste_to_tableau(target_col):
            return False
        card = self.waste.pop()
        self.tableau[target_col].append(card)
        self._record_move(
            MoveRecord(
                kind=MoveKind.WASTE_TO_TABLEAU,
                cards=(card,),
                target_col=target_col,
            )
        )
        return True

    def move_tableau_to_foundation(
        self,
        source_col: int,
        target_suit: Suit | None = None,
    ) -> bool:
        """Move the exposed card of source_col to a foundation if legal."""
        if not self.can_move_tableau_to_foundation(source_col, target_suit):
            return False
        card = self.tableau[source_col].pop()
        suit = target_suit if target_suit is not None else card.suit
        self.foundations[suit].append(card)
        flipped = self._reveal_tableau_top(source_col)
        self._record_move(
            MoveRecord(
                kind=MoveKind.TABLEAU_TO_FOUNDATION,
                cards=(card,),
                source_col=source_col,
                target_suit=suit,
                flipped_source_top=flipped,
            )
        )
        return True

    def move_tableau_to_tableau(
        self,
        source_col: int,
        start_index: int,
        target_col: int,
    ) -> bool:
        """Move cards from start_index..end of source_col onto target_col."""
        if not self.can_move_tableau_to_tableau(
            source_col, start_index, target_col
        ):
            return False
        moving_cards = self.tableau[source_col][start_index:]
        del self.tableau[source_col][start_index:]
        self.tableau[target_col].extend(moving_cards)
        flipped = self._reveal_tableau_top(source_col)
        self._record_move(
            MoveRecord(
                kind=MoveKind.TABLEAU_TO_TABLEAU,
                cards=tuple(moving_cards),
                source_col=source_col,
                target_col=target_col,
                flipped_source_top=flipped,
            )
        )
        return True

    def move_foundation_to_tableau(
        self,
        source_suit: Suit,
        target_col: int,
    ) -> bool:
        """Move the top card of source_suit foundation onto target_col."""
        if not self.can_move_foundation_to_tableau(source_suit, target_col):
            return False
        card = self.foundations[source_suit].pop()
        self.tableau[target_col].append(card)
        self._record_move(
            MoveRecord(
                kind=MoveKind.FOUNDATION_TO_TABLEAU,
                cards=(card,),
                source_suit=source_suit,
                target_col=target_col,
            )
        )
        return True

    def undo(self) -> MoveRecord | None:
        """Revert the most recent move and push it onto redo_stack."""
        if not self.undo_stack:
            return None

        record = self.undo_stack.pop()
        kind = record.kind

        if kind == MoveKind.STOCK_DRAW:
            for _ in range(len(record.cards)):
                card = self.waste.pop()
                card.face_up = False
                self.stock.append(card)
        elif kind == MoveKind.STOCK_RECYCLE:
            for _ in range(len(record.cards)):
                card = self.stock.pop()
                card.face_up = True
                self.waste.append(card)
            self.recycle_count = max(0, self.recycle_count - 1)
        elif (
            kind == MoveKind.WASTE_TO_FOUNDATION
            and record.target_suit is not None
        ):
            card = self.foundations[record.target_suit].pop()
            self.waste.append(card)
        elif kind == MoveKind.WASTE_TO_TABLEAU:
            card = self.tableau[record.target_col].pop()
            self.waste.append(card)
        elif (
            kind == MoveKind.TABLEAU_TO_FOUNDATION
            and record.target_suit is not None
        ):
            if record.flipped_source_top:
                self.tableau[record.source_col][-1].face_up = False
            card = self.foundations[record.target_suit].pop()
            self.tableau[record.source_col].append(card)
        elif kind == MoveKind.TABLEAU_TO_TABLEAU:
            if record.flipped_source_top:
                self.tableau[record.source_col][-1].face_up = False
            count = len(record.cards)
            moved = self.tableau[record.target_col][-count:]
            del self.tableau[record.target_col][-count:]
            self.tableau[record.source_col].extend(moved)
        elif (
            kind == MoveKind.FOUNDATION_TO_TABLEAU
            and record.source_suit is not None
        ):
            card = self.tableau[record.target_col].pop()
            self.foundations[record.source_suit].append(card)

        self.redo_stack.append(record)
        return record

    def redo(self) -> MoveRecord | None:
        """Reapply the most recently undone move and return its record."""
        if not self.redo_stack:
            return None

        record = self.redo_stack.pop()
        kind = record.kind

        if kind == MoveKind.STOCK_DRAW:
            for _ in range(len(record.cards)):
                card = self.stock.pop()
                card.face_up = True
                self.waste.append(card)
        elif kind == MoveKind.STOCK_RECYCLE:
            for _ in range(len(record.cards)):
                card = self.waste.pop()
                card.face_up = False
                self.stock.append(card)
            self.recycle_count += 1
        elif (
            kind == MoveKind.WASTE_TO_FOUNDATION
            and record.target_suit is not None
        ):
            card = self.waste.pop()
            self.foundations[record.target_suit].append(card)
        elif kind == MoveKind.WASTE_TO_TABLEAU:
            card = self.waste.pop()
            self.tableau[record.target_col].append(card)
        elif (
            kind == MoveKind.TABLEAU_TO_FOUNDATION
            and record.target_suit is not None
        ):
            card = self.tableau[record.source_col].pop()
            self.foundations[record.target_suit].append(card)
            if record.flipped_source_top:
                self.tableau[record.source_col][-1].face_up = True
        elif kind == MoveKind.TABLEAU_TO_TABLEAU:
            count = len(record.cards)
            moved = self.tableau[record.source_col][-count:]
            del self.tableau[record.source_col][-count:]
            self.tableau[record.target_col].extend(moved)
            if record.flipped_source_top:
                self.tableau[record.source_col][-1].face_up = True
        elif (
            kind == MoveKind.FOUNDATION_TO_TABLEAU
            and record.source_suit is not None
        ):
            card = self.foundations[record.source_suit].pop()
            self.tableau[record.target_col].append(card)

        self.undo_stack.append(record)
        return record

    # --- Auto-Move Target Resolution ---

    def find_auto_move_for_waste(self) -> tuple[str, Suit | int] | None:
        """Find best destination for top waste card (foundation first)."""
        if not self.waste:
            return None
        if self.can_move_waste_to_foundation():
            return ("foundation", self.waste[-1].suit)

        non_empty = [c for c in range(TABLEAU_COLUMNS) if self.tableau[c]]
        empty = [c for c in range(TABLEAU_COLUMNS) if not self.tableau[c]]
        for col in non_empty + empty:
            if self.can_move_waste_to_tableau(col):
                return ("tableau", col)
        return None

    def find_auto_move_for_tableau(
        self,
        source_col: int,
        start_index: int,
    ) -> tuple[str, Suit | int] | None:
        """Find best destination for a tableau card or sub-stack."""
        if not self._is_valid_column(source_col):
            return None
        column = self.tableau[source_col]
        if not (0 <= start_index < len(column)):
            return None

        if (
            start_index == len(column) - 1
            and self.can_move_tableau_to_foundation(source_col)
        ):
            return ("foundation", column[-1].suit)

        ring = [
            (source_col + step) % TABLEAU_COLUMNS
            for step in range(1, TABLEAU_COLUMNS)
        ]
        non_empty = [c for c in ring if self.tableau[c]]
        empty = [c for c in ring if not self.tableau[c]]
        for col in non_empty + empty:
            if self.can_move_tableau_to_tableau(source_col, start_index, col):
                return ("tableau", col)
        return None

    def find_auto_move_for_foundation(
        self,
        source_suit: Suit,
    ) -> tuple[str, int] | None:
        """Find first valid tableau column for top card of source_suit."""
        non_empty = [c for c in range(TABLEAU_COLUMNS) if self.tableau[c]]
        empty = [c for c in range(TABLEAU_COLUMNS) if not self.tableau[c]]
        for col in non_empty + empty:
            if self.can_move_foundation_to_tableau(source_suit, col):
                return ("tableau", col)
        return None

    # --- End-of-Game Detection ---

    def is_won(self) -> bool:
        """Return True when all four foundation piles contain 13 cards."""
        return all(
            len(pile) == CARDS_PER_SUIT for pile in self.foundations.values()
        )

    def _clone(self) -> "Board":
        """Create a lightweight logical copy of the board for simulation."""
        copy_board = Board(
            draw_count=self.draw_count,
            deck_order=self.deck_order,
        )
        copy_board.recycle_count = self.recycle_count
        copy_board.stock = [
            Card(c.suit, c.rank, c.face_up) for c in self.stock
        ]
        copy_board.waste = [
            Card(c.suit, c.rank, c.face_up) for c in self.waste
        ]
        for suit, pile in self.foundations.items():
            copy_board.foundations[suit] = [
                Card(c.suit, c.rank, c.face_up) for c in pile
            ]
        for idx, col in enumerate(self.tableau):
            copy_board.tableau[idx] = [
                Card(c.suit, c.rank, c.face_up) for c in col
            ]
        return copy_board

    def can_auto_complete(self) -> bool:
        """Return True when all tableau cards are up and game can auto-win."""
        if self.is_won():
            return False
        has_remaining = (
            bool(self.stock) or bool(self.waste) or any(self.tableau)
        )
        if not has_remaining:
            return False
        for col in self.tableau:
            if any(not card.face_up for card in col):
                return False
            for upper, lower in zip(col, col[1:]):
                if upper.rank <= lower.rank:
                    return False

        sim = self._clone()
        draws_since_play = 0
        while not sim.is_won():
            source = sim.next_auto_complete_source()
            if source is not None:
                zone, col_idx = source
                if zone == "waste":
                    sim.move_waste_to_foundation()
                else:
                    sim.move_tableau_to_foundation(col_idx)
                draws_since_play = 0
            else:
                max_cycle = 2 * (len(sim.stock) + len(sim.waste)) + 4
                if not sim.can_draw_stock() or draws_since_play >= max_cycle:
                    return False
                sim.draw_from_stock()
                draws_since_play += 1
        return True

    def next_auto_complete_source(self) -> tuple[str, int] | None:
        """Return ('waste', -1) or ('tableau', col) for lowest next card."""
        candidates: list[tuple[Rank, str, int]] = []
        if self.can_move_waste_to_foundation():
            candidates.append((self.waste[-1].rank, "waste", -1))
        for col in range(TABLEAU_COLUMNS):
            if self.can_move_tableau_to_foundation(col):
                card = self.tableau[col][-1]
                candidates.append((card.rank, "tableau", col))
        if not candidates:
            return None
        _, zone, col_idx = min(candidates, key=lambda item: item[0])
        return (zone, col_idx)

    def _reachable_stock_waste_cards(self) -> list[Card]:
        """Return stock/waste cards reachable as waste top via cycling."""
        if self.draw_count == 1:
            return self.stock + self.waste

        sim_stock = list(self.stock)
        sim_waste = list(self.waste)
        if not sim_stock and not sim_waste:
            return []

        reachable: list[Card] = []
        seen_cards: set[int] = set()
        visited_states: set[
            tuple[tuple[int, ...], tuple[int, ...]]
        ] = set()

        while True:
            if sim_waste:
                top = sim_waste[-1]
                if id(top) not in seen_cards:
                    seen_cards.add(id(top))
                    reachable.append(top)

            state = (
                tuple(id(c) for c in sim_stock),
                tuple(id(c) for c in sim_waste),
            )
            if state in visited_states:
                break
            visited_states.add(state)

            if sim_stock:
                count = min(self.draw_count, len(sim_stock))
                for _ in range(count):
                    sim_waste.append(sim_stock.pop())
            else:
                while sim_waste:
                    sim_stock.append(sim_waste.pop())

        return reachable

    def _exposed_card_unlocks_move(
        self,
        src_col: int,
        dst_col: int,
        exposed: Card,
    ) -> bool:
        """Check if uncovering exposed on src_col unlocks progress."""
        pile = self.foundations[exposed.suit]
        if can_move_to_foundation(exposed, exposed.suit, pile):
            return True

        target = [exposed]
        if self.waste:
            w_top = Card(self.waste[-1].suit, self.waste[-1].rank, True)
            if not any(
                self.can_move_waste_to_tableau(c)
                for c in range(TABLEAU_COLUMNS)
            ) and can_move_to_tableau([w_top], target):
                return True

        for other in range(TABLEAU_COLUMNS):
            if other in (src_col, dst_col):
                continue
            o_col = self.tableau[other]
            if not o_col:
                continue
            o_first = next(
                (i for i, c in enumerate(o_col) if c.face_up), len(o_col)
            )
            if o_first >= len(o_col):
                continue
            if o_first == 0 and not self.tableau[src_col]:
                continue
            already_movable = any(
                self.can_move_tableau_to_tableau(other, o_first, c)
                and (o_first > 0 or bool(self.tableau[c]))
                for c in range(TABLEAU_COLUMNS)
            )
            if not already_movable and can_move_to_tableau(
                o_col[o_first:], target
            ):
                return True
        return False

    def is_tableau_move_productive(
        self,
        src_col: int,
        card_idx: int,
        dst_col: int,
    ) -> bool:
        """Return True if moving src_col[card_idx:] -> dst_col progresses."""
        if not self.can_move_tableau_to_tableau(src_col, card_idx, dst_col):
            return False
        column = self.tableau[src_col]
        first_up = next(
            (i for i, card in enumerate(column) if card.face_up),
            len(column),
        )
        if card_idx == first_up:
            return first_up > 0 or bool(self.tableau[dst_col])
        if card_idx > first_up:
            return self._exposed_card_unlocks_move(
                src_col, dst_col, column[card_idx - 1]
            )
        return False

    def find_productive_hint(
        self,
        *,
        foundation_only: bool = False,
    ) -> ProductiveHint | None:
        """Return the highest-priority progress-making move, or None."""
        # 1. Tableau -> Foundation
        for col in range(TABLEAU_COLUMNS):
            if self.can_move_tableau_to_foundation(col):
                return ProductiveHint(
                    kind="tableau_to_foundation",
                    src_col=col,
                    suit=self.tableau[col][-1].suit,
                )

        # 2. Current Waste top -> Foundation
        if self.can_move_waste_to_foundation():
            return ProductiveHint(
                kind="waste_to_foundation",
                suit=self.waste[-1].suit,
            )

        if foundation_only:
            return None

        # 3a. Tableau -> Tableau that flips a hidden card or frees a column
        for src in range(TABLEAU_COLUMNS):
            column = self.tableau[src]
            if not column:
                continue
            first_up = next(
                (i for i, card in enumerate(column) if card.face_up),
                len(column),
            )
            if first_up >= len(column):
                continue
            for dst in range(TABLEAU_COLUMNS):
                if self.can_move_tableau_to_tableau(src, first_up, dst) and (
                    first_up > 0 or bool(self.tableau[dst])
                ):
                    return ProductiveHint(
                        kind="tableau_to_tableau",
                        src_col=src,
                        card_idx=first_up,
                        dst_col=dst,
                    )

        # 3b. Tableau -> Tableau sub-stack move that unblocks foundation/card
        for src in range(TABLEAU_COLUMNS):
            column = self.tableau[src]
            if not column:
                continue
            first_up = next(
                (i for i, card in enumerate(column) if card.face_up),
                len(column),
            )
            for idx in range(first_up + 1, len(column)):
                exposed = column[idx - 1]
                for dst in range(TABLEAU_COLUMNS):
                    if self.can_move_tableau_to_tableau(
                        src, idx, dst
                    ) and self._exposed_card_unlocks_move(src, dst, exposed):
                        return ProductiveHint(
                            kind="tableau_to_tableau",
                            src_col=src,
                            card_idx=idx,
                            dst_col=dst,
                        )

        # 4. Current Waste top -> Tableau
        if self.waste:
            for dst in range(TABLEAU_COLUMNS):
                if self.can_move_waste_to_tableau(dst):
                    return ProductiveHint(
                        kind="waste_to_tableau",
                        dst_col=dst,
                    )

        # 5. Another reachable Stock/Waste card can play via drawing/cycling
        for card in self._reachable_stock_waste_cards():
            probe = Card(card.suit, card.rank, face_up=True)
            if can_move_to_foundation(
                probe, probe.suit, self.foundations[probe.suit]
            ):
                return ProductiveHint(kind="stock_draw")
            for col in range(TABLEAU_COLUMNS):
                if can_move_to_tableau([probe], self.tableau[col]):
                    return ProductiveHint(kind="stock_draw")

        # 6. Pulling card(s) from foundation to tableau unlocks progress
        unlock = self._find_foundation_unlock()
        if unlock is not None:
            suit, dst = unlock
            return ProductiveHint(
                kind="foundation_to_tableau",
                dst_col=dst,
                suit=suit,
            )
        return None

    def has_productive_moves(self) -> bool:
        """Return True if at least one progress-making move remains."""
        return self.find_productive_hint() is not None

    def _pulled_card_unlocks_progress(
        self,
        pulled_card: Card,
        dst_col: int,
        heights: dict[Suit, int],
        pulled_on_col: list[int],
        total_pulled: int,
    ) -> bool:
        """Check if pulled_card placed onto dst_col unlocks real progress."""
        target = [pulled_card]
        for card in self._reachable_stock_waste_cards():
            probe = Card(card.suit, card.rank, face_up=True)
            if can_move_to_tableau([probe], target):
                return True

        dst_had_cards = bool(self.tableau[dst_col])
        for src in range(TABLEAU_COLUMNS):
            if src == dst_col or pulled_on_col[src] > 0:
                continue
            column = self.tableau[src]
            if not column:
                continue
            first_up = next(
                (i for i, card in enumerate(column) if card.face_up),
                len(column),
            )
            for idx in range(first_up, len(column)):
                if not can_move_to_tableau(column[idx:], target):
                    continue
                if idx == first_up:
                    if first_up > 0 or dst_had_cards:
                        return True
                else:
                    temp_heights = dict(heights)
                    gained = 0
                    pos = idx - 1
                    while pos >= first_up:
                        cand = column[pos]
                        if int(cand.rank) != temp_heights[cand.suit] + 1:
                            break
                        temp_heights[cand.suit] += 1
                        gained += 1
                        pos -= 1
                    if gained > total_pulled:
                        return True
                    if pos < first_up and (first_up > 0 or dst_had_cards):
                        return True

        return False

    def _find_foundation_unlock(self) -> tuple[Suit, int] | None:
        """Return first (suit, dst_col) foundation pull that unlocks moves."""
        heights: dict[Suit, int] = {
            suit: len(pile) for suit, pile in self.foundations.items()
        }
        if all(height < int(Rank.TWO) for height in heights.values()):
            return None

        tops: list[Card | None] = [
            col[-1] if col else None for col in self.tableau
        ]
        pulled_on_col = [0] * TABLEAU_COLUMNS
        visited: set[
            tuple[
                tuple[int, ...],
                tuple[tuple[Suit, Rank] | None, ...],
            ]
        ] = set()

        def search(total_pulled: int) -> tuple[Suit, int] | None:
            if total_pulled >= 4:
                return None
            state_key = (
                tuple(heights[suit] for suit in Suit),
                tuple(
                    (card.suit, card.rank) if card is not None else None
                    for card in tops
                ),
            )
            if state_key in visited:
                return None
            visited.add(state_key)

            for suit in Suit:
                height = heights[suit]
                if height < int(Rank.TWO):
                    continue
                pulled = Card(suit, Rank(height), face_up=True)
                for dst in range(TABLEAU_COLUMNS):
                    top_card = tops[dst]
                    target = [top_card] if top_card is not None else []
                    if not can_move_to_tableau([pulled], target):
                        continue

                    heights[suit] -= 1
                    tops[dst] = pulled
                    pulled_on_col[dst] += 1
                    new_total = total_pulled + 1

                    unlocked = self._pulled_card_unlocks_progress(
                        pulled, dst, heights, pulled_on_col, new_total
                    ) or (search(new_total) is not None)

                    pulled_on_col[dst] -= 1
                    tops[dst] = top_card
                    heights[suit] += 1

                    if unlocked:
                        return (suit, dst)
            return None

        return search(0)

    def _has_foundation_unlock(self) -> bool:
        """Check if pulling foundation card(s) down unlocks a valid move."""
        return self._find_foundation_unlock() is not None

    def is_lost(self) -> bool:
        """Return True when the board is active, not won, and deadlocked."""
        has_cards = bool(
            self.stock
            or self.waste
            or any(self.tableau)
            or any(self.foundations.values())
        )
        if not has_cards or self.is_won():
            return False
        return not self.has_productive_moves()

    def render_text(self) -> str:
        """Return a plain-text representation of the current board state."""
        waste_top = str(self.waste[-1]) if self.waste else "[--]"
        foundations_str = "  ".join(
            f"{suit.symbol}:{str(pile[-1]) if pile else '[--]'}"
            for suit, pile in self.foundations.items()
        )
        header = (
            f"Stock: {len(self.stock):<2}   "
            f"Waste: {waste_top:<5}   "
            f"Foundations: {foundations_str}"
        )
        col_labels = "".join(
            f"{f'C{col}':<6}" for col in range(TABLEAU_COLUMNS)
        ).rstrip()

        lines = [header, "-" * 70, col_labels]

        max_height = max((len(col) for col in self.tableau), default=0)
        if max_height == 0:
            lines.append("(empty)")
        else:
            for row in range(max_height):
                row_cells = [
                    str(col[row]) if row < len(col) else ""
                    for col in self.tableau
                ]
                row_str = "".join(f"{cell:<6}" for cell in row_cells).rstrip()
                lines.append(row_str)

        return "\n".join(lines)

    def __str__(self) -> str:
        return self.render_text()
