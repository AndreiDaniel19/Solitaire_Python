"""Unit tests and console check for Phase 1 (Card, Deck, Board, Rules)."""

import unittest

from board import TABLEAU_COLUMNS, Board
from card import Card, Color, Rank, Suit
from deck import Deck
from rules import (
    can_draw_from_stock,
    can_move_to_foundation,
    can_move_to_tableau,
    is_valid_tableau_sequence,
)


class TestCard(unittest.TestCase):
    """Verify Card attributes, colors, flipping, and string formatting."""

    def test_suit_colors(self) -> None:
        """Hearts and Diamonds are red; Clubs and Spades are black."""
        self.assertEqual(Card(Suit.HEARTS, Rank.ACE).color, Color.RED)
        self.assertEqual(Card(Suit.DIAMONDS, Rank.TEN).color, Color.RED)
        self.assertEqual(Card(Suit.CLUBS, Rank.KING).color, Color.BLACK)
        self.assertEqual(Card(Suit.SPADES, Rank.TWO).color, Color.BLACK)

    def test_flip_and_display(self) -> None:
        """Face-down cards show [##] and face-up cards show rank and suit."""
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
        """Shuffling two decks with the same seed gives the same order."""
        deck_one = Deck()
        deck_two = Deck()
        deck_one.shuffle(seed=42)
        deck_two.shuffle(seed=42)
        self.assertEqual(deck_one.cards, deck_two.cards)

    def test_draw_removes_top_card_and_raises_when_empty(self) -> None:
        """Drawing removes cards and raises IndexError when deck is empty."""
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
        """Dealing puts 28 cards in tableau (1..7) and 24 in stock."""
        board = Board()
        board.deal_new_game(seed=42)

        self.assertEqual(len(board.stock), 24)
        self.assertTrue(all(not card.face_up for card in board.stock))
        self.assertEqual(len(board.waste), 0)
        self.assertTrue(all(not pile for pile in board.foundations.values()))

        self.assertEqual(len(board.tableau), TABLEAU_COLUMNS)
        for col_index, column in enumerate(board.tableau):
            self.assertEqual(len(column), col_index + 1)
            self.assertTrue(all(not card.face_up for card in column[:-1]))
            self.assertTrue(column[-1].face_up)

        tableau_cards = [card for col in board.tableau for card in col]
        all_cards = board.stock + tableau_cards
        self.assertEqual(len({(c.suit, c.rank) for c in all_cards}), 52)

    def test_same_seed_produces_identical_board(self) -> None:
        """Two boards dealt with the same seed render identically."""
        first = Board()
        second = Board()
        first.deal_new_game(seed=42)
        second.deal_new_game(seed=42)
        self.assertEqual(first.render_text(), second.render_text())


class TestRules(unittest.TestCase):
    """Verify pure Solitaire move rules and Board move-check helpers."""

    def test_foundation_rules(self) -> None:
        """Foundations accept matching-suit Ace first, then ascending ranks."""
        pile: list[Card] = []
        ace_hearts = Card(Suit.HEARTS, Rank.ACE, face_up=True)
        two_hearts = Card(Suit.HEARTS, Rank.TWO, face_up=True)
        three_hearts = Card(Suit.HEARTS, Rank.THREE, face_up=True)
        two_diamonds = Card(Suit.DIAMONDS, Rank.TWO, face_up=True)
        hidden_ace = Card(Suit.HEARTS, Rank.ACE, face_up=False)

        self.assertTrue(can_move_to_foundation(ace_hearts, Suit.HEARTS, pile))
        self.assertFalse(can_move_to_foundation(ace_hearts, Suit.SPADES, pile))
        self.assertFalse(can_move_to_foundation(two_hearts, Suit.HEARTS, pile))
        self.assertFalse(can_move_to_foundation(hidden_ace, Suit.HEARTS, pile))

        pile.append(ace_hearts)
        self.assertTrue(can_move_to_foundation(two_hearts, Suit.HEARTS, pile))
        self.assertFalse(
            can_move_to_foundation(three_hearts, Suit.HEARTS, pile)
        )
        self.assertFalse(
            can_move_to_foundation(two_diamonds, Suit.HEARTS, pile)
        )

    def test_tableau_empty_column_requires_king(self) -> None:
        """Only a face-up King (or valid King-led stack) fits empty columns."""
        king_spades = Card(Suit.SPADES, Rank.KING, face_up=True)
        queen_hearts = Card(Suit.HEARTS, Rank.QUEEN, face_up=True)

        self.assertTrue(can_move_to_tableau([king_spades], []))
        self.assertTrue(can_move_to_tableau([king_spades, queen_hearts], []))
        self.assertFalse(can_move_to_tableau([queen_hearts], []))

    def test_tableau_alternating_colors_and_descending_ranks(self) -> None:
        """Tableau requires opposite color, rank - 1, and valid stacks."""
        target = [Card(Suit.DIAMONDS, Rank.EIGHT, face_up=True)]
        seven_spades = Card(Suit.SPADES, Rank.SEVEN, face_up=True)
        six_hearts = Card(Suit.HEARTS, Rank.SIX, face_up=True)
        seven_hearts = Card(Suit.HEARTS, Rank.SEVEN, face_up=True)
        six_clubs = Card(Suit.CLUBS, Rank.SIX, face_up=True)

        stack = [seven_spades, six_hearts]
        self.assertTrue(can_move_to_tableau(stack, target))
        self.assertFalse(can_move_to_tableau([seven_hearts], target))
        self.assertFalse(can_move_to_tableau([six_clubs], target))

        invalid_stack = [seven_spades, six_clubs]
        self.assertFalse(is_valid_tableau_sequence(invalid_stack))
        self.assertFalse(can_move_to_tableau(invalid_stack, target))

    def test_stock_draw_availability(self) -> None:
        """Stock action is valid when either stock or waste has cards."""
        down_card = Card(Suit.CLUBS, Rank.FIVE, face_up=False)
        up_card = Card(Suit.CLUBS, Rank.FIVE, face_up=True)
        self.assertTrue(can_draw_from_stock([down_card], []))
        self.assertTrue(can_draw_from_stock([], [up_card]))
        self.assertFalse(can_draw_from_stock([], []))

    def test_board_move_check_methods(self) -> None:
        """Board move checks enforce indices, face-up state, and top rules."""
        board = Board()
        board.tableau[0] = [
            Card(Suit.CLUBS, Rank.TEN, face_up=False),
            Card(Suit.SPADES, Rank.SEVEN, face_up=True),
            Card(Suit.HEARTS, Rank.SIX, face_up=True),
        ]
        board.tableau[1] = [Card(Suit.DIAMONDS, Rank.EIGHT, face_up=True)]
        board.waste = [Card(Suit.HEARTS, Rank.ACE, face_up=True)]

        # Moving face-up sub-stack [7♠, 6♥] onto [8♦] is legal
        self.assertTrue(board.can_move_tableau_to_tableau(0, 1, 1))
        # Moving face-down card at index 0 is illegal
        self.assertFalse(board.can_move_tableau_to_tableau(0, 0, 1))
        # Moving onto the same column is illegal
        self.assertFalse(board.can_move_tableau_to_tableau(0, 1, 0))
        # Waste Ace of Hearts can move to Hearts foundation (auto or explicit)
        self.assertTrue(board.can_move_waste_to_foundation())
        self.assertFalse(board.can_move_waste_to_foundation(Suit.SPADES))


if __name__ == "__main__":
    demo_board = Board()
    demo_board.deal_new_game(seed=42)
    print("=== Sample Solitaire Deal (seed=42) ===")
    print(demo_board.render_text())
    print("\n=== Running Unit Tests ===", flush=True)
    unittest.main(verbosity=2)
