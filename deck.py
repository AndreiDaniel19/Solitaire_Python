"""Standard 52-card deck representation."""

import random

from card import Card, Rank, Suit


class Deck:
    """Manages a standard 52-card deck for dealing a game of Solitaire."""

    def __init__(self) -> None:
        self.cards: list[Card] = []
        self.populate()

    def populate(self) -> None:
        """Fill the deck with all 52 standard playing cards in canonical order."""
        self.cards = [
            Card(suit=suit, rank=rank, face_up=False)
            for suit in Suit
            for rank in Rank
        ]

    def shuffle(self, seed: int | None = None) -> None:
        """Randomize the order of cards in the deck using an isolated RNG."""
        rng = random.Random(seed)
        rng.shuffle(self.cards)

    def draw(self) -> Card:
        """Remove and return the top card from the deck.

        Raises:
            IndexError: If the deck is empty.
        """
        if not self.cards:
            raise IndexError("Cannot draw a card from an empty deck.")
        return self.cards.pop()

    def __len__(self) -> int:
        return len(self.cards)
