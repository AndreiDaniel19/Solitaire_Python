"""Standard 52-card deck representation and configurable ordering modes."""

from enum import Enum
import random

from card import Card, Rank, Suit

WINNABLE_SEEDS: tuple[int, ...] = (
    2,
    6,
    13,
    16,
    31,
    171,
    179,
    206,
    256,
    374,
    419,
    523,
    559,
    632,
    678,
    752,
    780,
    834,
    855,
    915,
    1003,
    1009,
    1085,
    1102,
)

ALTERNATING_SUITS: tuple[Suit, ...] = (
    Suit.HEARTS,
    Suit.CLUBS,
    Suit.DIAMONDS,
    Suit.SPADES,
)


class DeckOrder(Enum):
    """Configurable deck ordering modes applied before dealing a round."""

    RANDOM = "random"
    WINNABLE = "winnable"
    ORDERED = "ordered"

    @property
    def label(self) -> str:
        """Return a short human-readable display name for UI controls."""
        labels = {
            DeckOrder.RANDOM: "Random",
            DeckOrder.WINNABLE: "Winnable",
            DeckOrder.ORDERED: "Ordered",
        }
        return labels[self]


class Deck:
    """Manages a standard 52-card deck for dealing a game of Solitaire."""

    def __init__(self) -> None:
        self.cards: list[Card] = []
        self.populate()

    def populate(self) -> None:
        """Fill the deck with all 52 standard cards in canonical order."""
        self.cards = [
            Card(suit=suit, rank=rank, face_up=False)
            for suit in Suit
            for rank in Rank
        ]

    def shuffle(self, seed: int | None = None) -> None:
        """Randomize the order of cards in the deck using an isolated RNG."""
        rng = random.Random(seed)
        rng.shuffle(self.cards)

    def prepare(
        self,
        order: DeckOrder = DeckOrder.RANDOM,
        seed: int | None = None,
    ) -> int | None:
        """Arrange the 52 cards according to order and return active seed."""
        if order == DeckOrder.ORDERED:
            self.cards = [
                Card(suit=suit, rank=rank, face_up=False)
                for rank in Rank
                for suit in ALTERNATING_SUITS
            ]
            return None

        self.populate()
        if order == DeckOrder.WINNABLE:
            if seed in WINNABLE_SEEDS:
                resolved = seed
            elif seed is not None:
                resolved = WINNABLE_SEEDS[seed % len(WINNABLE_SEEDS)]
            else:
                resolved = random.choice(WINNABLE_SEEDS)
            self.shuffle(seed=resolved)
            return resolved

        self.shuffle(seed=seed)
        return seed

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
