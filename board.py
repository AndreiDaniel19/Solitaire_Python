"""Solitaire board state holding stock, waste, foundations, and tableau."""

from card import Card, Suit
from deck import Deck
from rules import (
    can_draw_from_stock,
    can_move_to_foundation,
    can_move_to_tableau,
)

TABLEAU_COLUMNS = 7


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
