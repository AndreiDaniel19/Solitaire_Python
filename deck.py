"""Standard 52-card deck representation."""

from card import Card


class Deck:
    """Manages a standard 52-card deck for dealing a game of Solitaire."""

    def __init__(self) -> None:
        self.cards: list[Card] = []

    def populate(self) -> None:
        """Fill the deck with all 52 standard playing cards (face down)."""
        raise NotImplementedError

    def shuffle(self, seed: int | None = None) -> None:
        """Randomize the order of cards in the deck."""
        raise NotImplementedError

    def draw(self) -> Card:
        """Remove and return the top card from the deck."""
        raise NotImplementedError

    def __len__(self) -> int:
        return len(self.cards)
