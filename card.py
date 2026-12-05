"""Card model and enumerations for standard 52-card Solitaire."""

from dataclasses import dataclass
from enum import Enum, IntEnum


class Color(Enum):
    """Card suit color used for alternating tableau rules."""

    RED = "red"
    BLACK = "black"


class Suit(Enum):
    """Standard playing card suits."""

    HEARTS = "hearts"
    DIAMONDS = "diamonds"
    CLUBS = "clubs"
    SPADES = "spades"

    @property
    def color(self) -> Color:
        """Return the color associated with this suit."""
        if self in (Suit.HEARTS, Suit.DIAMONDS):
            return Color.RED
        return Color.BLACK

    @property
    def symbol(self) -> str:
        """Return the Unicode symbol for console/UI display."""
        symbols = {
            Suit.HEARTS: "♥",
            Suit.DIAMONDS: "♦",
            Suit.CLUBS: "♣",
            Suit.SPADES: "♠",
        }
        return symbols[self]


class Rank(IntEnum):
    """Card ranks ordered from Ace (1) to King (13)."""

    ACE = 1
    TWO = 2
    THREE = 3
    FOUR = 4
    FIVE = 5
    SIX = 6
    SEVEN = 7
    EIGHT = 8
    NINE = 9
    TEN = 10
    JACK = 11
    QUEEN = 12
    KING = 13

    @property
    def label(self) -> str:
        """Return the short display label for this rank."""
        labels = {
            Rank.ACE: "A",
            Rank.JACK: "J",
            Rank.QUEEN: "Q",
            Rank.KING: "K",
        }
        return labels.get(self, str(int(self)))


@dataclass
class Card:
    """Represents a single playing card on the board."""

    suit: Suit
    rank: Rank
    face_up: bool = False

    @property
    def color(self) -> Color:
        """Return the color of the card based on its suit."""
        return self.suit.color

    def flip(self) -> None:
        """Toggle the visibility state of the card."""
        self.face_up = not self.face_up

    def __str__(self) -> str:
        if not self.face_up:
            return "[##]"
        return f"[{self.rank.label}{self.suit.symbol}]"
