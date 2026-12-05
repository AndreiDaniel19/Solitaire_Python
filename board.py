"""Solitaire board state holding stock, waste, foundations, and tableau piles."""

from card import Card, Suit

TABLEAU_COLUMNS = 7


class Board:
    """Logical representation of the Klondike Solitaire table."""

    def __init__(self) -> None:
        self.stock: list[Card] = []
        self.waste: list[Card] = []
        self.foundations: dict[Suit, list[Card]] = {suit: [] for suit in Suit}
        self.tableau: list[list[Card]] = [[] for _ in range(TABLEAU_COLUMNS)]

    def deal_new_game(self, seed: int | None = None) -> None:
        """Initialize a shuffled 52-card deck and deal cards onto the board."""
        raise NotImplementedError

    def render_text(self) -> str:
        """Return a plain-text representation of the current board state."""
        raise NotImplementedError
