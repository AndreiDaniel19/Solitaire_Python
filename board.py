"""Solitaire board state, move execution, auto-move, and end-game detection."""

from card import Card, Rank, Suit
from deck import Deck
from rules import (
    can_draw_from_stock,
    can_move_to_foundation,
    can_move_to_tableau,
)

TABLEAU_COLUMNS = 7
CARDS_PER_SUIT = 13


class Board:
    """Logical representation of the Klondike Solitaire table."""

    def __init__(self) -> None:
        self.stock: list[Card] = []
        self.waste: list[Card] = []
        self.foundations: dict[Suit, list[Card]] = {suit: [] for suit in Suit}
        self.tableau: list[list[Card]] = [[] for _ in range(TABLEAU_COLUMNS)]

    def reset(self) -> None:
        """Clear all piles on the board."""
        self.stock.clear()
        self.waste.clear()
        for pile in self.foundations.values():
            pile.clear()
        for column in self.tableau:
            column.clear()

    def deal_new_game(self, seed: int | None = None) -> None:
        """Initialize a shuffled 52-card deck and deal cards onto the board."""
        self.reset()
        deck = Deck()
        deck.shuffle(seed=seed)

        for row in range(TABLEAU_COLUMNS):
            for col in range(row, TABLEAU_COLUMNS):
                card = deck.draw()
                card.face_up = col == row
                self.tableau[col].append(card)

        self.stock = list(deck.cards)
        deck.cards.clear()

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

    # --- Move Execution ---

    def draw_from_stock(self) -> list[Card]:
        """Draw one card from stock to waste, or recycle waste into stock."""
        if not self.can_draw_stock():
            return []

        if self.stock:
            card = self.stock.pop()
            card.face_up = True
            self.waste.append(card)
            return [card]

        while self.waste:
            card = self.waste.pop()
            card.face_up = False
            self.stock.append(card)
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
        return True

    def move_waste_to_tableau(self, target_col: int) -> bool:
        """Move the top waste card onto target_col if legal."""
        if not self.can_move_waste_to_tableau(target_col):
            return False
        card = self.waste.pop()
        self.tableau[target_col].append(card)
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
        self._reveal_tableau_top(source_col)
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
        self._reveal_tableau_top(source_col)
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
        return True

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
        copy_board = Board()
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
                max_cycle = len(sim.stock) + len(sim.waste) + 2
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

    def has_productive_moves(self) -> bool:
        """Return True if at least one progress-making move remains."""
        # 1. Any tableau card can move up to its foundation
        for col in range(TABLEAU_COLUMNS):
            if self.can_move_tableau_to_foundation(col):
                return True

        # 2. Any tableau move reveals a hidden card, frees a column, or
        #    exposes a card that can immediately move to a foundation
        for src in range(TABLEAU_COLUMNS):
            column = self.tableau[src]
            if not column:
                continue
            first_up = next(
                (i for i, card in enumerate(column) if card.face_up),
                len(column),
            )
            for idx in range(first_up, len(column)):
                for dst in range(TABLEAU_COLUMNS):
                    if not self.can_move_tableau_to_tableau(src, idx, dst):
                        continue
                    if idx == first_up:
                        if first_up > 0 or bool(self.tableau[dst]):
                            return True
                    else:
                        exposed = column[idx - 1]
                        pile = self.foundations[exposed.suit]
                        if can_move_to_foundation(exposed, exposed.suit, pile):
                            return True

        # 3. Any card in stock or waste can play to foundation or tableau
        for card in self.stock + self.waste:
            probe = Card(card.suit, card.rank, face_up=True)
            if can_move_to_foundation(
                probe, probe.suit, self.foundations[probe.suit]
            ):
                return True
            for col in range(TABLEAU_COLUMNS):
                if can_move_to_tableau([probe], self.tableau[col]):
                    return True

        # 4. Pulling card(s) from foundation to tableau unlocks progress
        return self._has_foundation_unlock()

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
        for card in self.stock + self.waste:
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

    def _has_foundation_unlock(self) -> bool:
        """Check if pulling foundation card(s) down unlocks a valid move."""
        heights: dict[Suit, int] = {
            suit: len(pile) for suit, pile in self.foundations.items()
        }
        if all(height < int(Rank.TWO) for height in heights.values()):
            return False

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

        def search(total_pulled: int) -> bool:
            if total_pulled >= 4:
                return False
            state_key = (
                tuple(heights[suit] for suit in Suit),
                tuple(
                    (card.suit, card.rank) if card is not None else None
                    for card in tops
                ),
            )
            if state_key in visited:
                return False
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
                    ) or search(new_total)

                    pulled_on_col[dst] -= 1
                    tops[dst] = top_card
                    heights[suit] += 1

                    if unlocked:
                        return True
            return False

        return search(0)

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
