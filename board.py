"""Solitaire board state holding stock, waste, foundations, and tableau piles."""

from card import Card, Suit
from deck import Deck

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

    def render_text(self) -> str:
        """Return a plain-text representation of the current board state."""
        waste_top = str(self.waste[-1]) if self.waste else "[--]"
        foundations_str = "  ".join(
            f"{suit.symbol}:{str(pile[-1]) if pile else '[--]'}"
            for suit, pile in self.foundations.items()
        )

        lines = [
            f"Stock: {len(self.stock):<2}   Waste: {waste_top:<5}   Foundations: {foundations_str}",
            "-" * 70,
            "".join(f"{f'C{col}':<6}" for col in range(TABLEAU_COLUMNS)).rstrip(),
        ]

        max_height = max((len(col) for col in self.tableau), default=0)
        if max_height == 0:
            lines.append("(empty)")
        else:
            for row in range(max_height):
                row_cells = [
                    str(col[row]) if row < len(col) else ""
                    for col in self.tableau
                ]
                lines.append("".join(f"{cell:<6}" for cell in row_cells).rstrip())

        return "\n".join(lines)

    def __str__(self) -> str:
        return self.render_text()
