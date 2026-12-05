"""Unit tests and visual console check for Card, Deck, and Board."""

import unittest

from board import TABLEAU_COLUMNS, Board
from card import Card, Color, Rank, Suit
from deck import Deck


class TestCard(unittest.TestCase):
    """Verify Card attributes, colors, flipping, and string formatting."""

    def test_suit_colors(self) -> None:
        """Hearts and Diamonds are red; Clubs and Spades are black."""
        self.assertEqual(Card(Suit.HEARTS, Rank.ACE).color, Color.RED)
        self.assertEqual(Card(Suit.DIAMONDS, Rank.TEN).color, Color.RED)
        self.assertEqual(Card(Suit.CLUBS, Rank.KING).color, Color.BLACK)
        self.assertEqual(Card(Suit.SPADES, Rank.TWO).color, Color.BLACK)

    def test_flip_and_display(self) -> None:
        """Face-down cards render as [##] and face-up cards show rank and suit."""
        card = Card(Suit.SPADES, Rank.ACE, face_up=False)
        self.assertEqual(str(card), "[##]")

        card.flip()
        self.assertTrue(card.face_up)
        self.assertEqual(str(card), "[A♠]")


class TestDeck(unittest.TestCase):
    """Verify 52-card initialization, isolated shuffling, and drawing."""

    def test_populate_creates_52_unique_cards(self) -> None:
        """A new deck contains all 52 unique face-down playing cards."""
        deck = Deck()
        self.assertEqual(len(deck), 52)
        unique_pairs = {(card.suit, card.rank) for card in deck.cards}
        self.assertEqual(len(unique_pairs), 52)
        self.assertTrue(all(not card.face_up for card in deck.cards))

    def test_shuffle_with_same_seed_is_reproducible(self) -> None:
        """Shuffling two decks with the same seed produces the exact same order."""
        deck_one = Deck()
        deck_two = Deck()
        deck_one.shuffle(seed=42)
        deck_two.shuffle(seed=42)
        self.assertEqual(deck_one.cards, deck_two.cards)

    def test_draw_removes_top_card_and_raises_when_empty(self) -> None:
        """Drawing removes cards one by one and raises IndexError when empty."""
        deck = Deck()
        top_card = deck.cards[-1]
        drawn = deck.draw()
        self.assertEqual(drawn, top_card)
        self.assertEqual(len(deck), 51)

        for _ in range(51):
            deck.draw()

        with self.assertRaises(IndexError):
            deck.draw()


class TestBoard(unittest.TestCase):
    """Verify Klondike initial deal layout and board invariants."""

    def test_deal_new_game_layout(self) -> None:
        """Dealing places 28 cards in tableau (1..7) and 24 face-down in stock."""
        board = Board()
        board.deal_new_game(seed=42)

        self.assertEqual(len(board.stock), 24)
        self.assertTrue(all(not card.face_up for card in board.stock))
        self.assertEqual(len(board.waste), 0)
        self.assertTrue(all(len(pile) == 0 for pile in board.foundations.values()))

        self.assertEqual(len(board.tableau), TABLEAU_COLUMNS)
        for col_index, column in enumerate(board.tableau):
            self.assertEqual(len(column), col_index + 1)
            self.assertTrue(all(not card.face_up for card in column[:-1]))
            self.assertTrue(column[-1].face_up)

        all_cards = board.stock + [card for col in board.tableau for card in col]
        self.assertEqual(len({(c.suit, c.rank) for c in all_cards}), 52)

    def test_same_seed_produces_identical_board(self) -> None:
        """Two boards dealt with the same seed render identically."""
        first = Board()
        second = Board()
        first.deal_new_game(seed=42)
        second.deal_new_game(seed=42)
        self.assertEqual(first.render_text(), second.render_text())


if __name__ == "__main__":
    demo_board = Board()
    demo_board.deal_new_game(seed=42)
    print("=== Sample Solitaire Deal (seed=42) ===")
    print(demo_board.render_text())
    print("\n=== Running Unit Tests ===", flush=True)
    unittest.main(verbosity=2)
