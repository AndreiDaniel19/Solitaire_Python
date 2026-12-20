"""Unit tests and console check for Phases 1 through 6 of Solitaire."""

import os
from pathlib import Path
import tempfile
import unittest

import pygame

from animation import AnimationManager
from board import TABLEAU_COLUMNS, Board, MoveKind, MoveRecord
from card import Card, Color, Rank, Suit
from deck import WINNABLE_SEEDS, Deck, DeckOrder
from gui import SolitaireGUI
from persistence import (
    GameSettings,
    HighScoreEntry,
    PersistenceManager,
    update_high_scores,
)
from rules import (
    can_draw_from_stock,
    can_move_to_foundation,
    can_move_to_tableau,
    is_valid_tableau_sequence,
)
from scoring import GameSession, GameTimer, ScoreTracker
from theme import ThemeManager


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


class TestPhase2GUI(unittest.TestCase):
    """Verify ThemeManager, AnimationManager, and headless GUI hit-testing."""

    @classmethod
    def setUpClass(cls) -> None:
        """Configure headless SDL video driver for GUI unit tests."""
        cls._prev_driver = os.environ.get("SDL_VIDEODRIVER")
        os.environ["SDL_VIDEODRIVER"] = "dummy"

    @classmethod
    def tearDownClass(cls) -> None:
        """Shut down Pygame and restore previous SDL video driver."""
        pygame.quit()
        if cls._prev_driver is None:
            os.environ.pop("SDL_VIDEODRIVER", None)
        else:
            os.environ["SDL_VIDEODRIVER"] = cls._prev_driver

    def test_theme_discovers_all_bundled_assets_and_cycles(self) -> None:
        """ThemeManager finds 16 3D tables, 16 card backs, and 12 faces."""
        theme = ThemeManager()
        self.assertEqual(len(theme.card_backs), 16)
        self.assertEqual(len(theme.backgrounds), 16)
        self.assertEqual(len(theme.palettes), 12)

        initial_palette = theme.palette.name
        theme.next_palette()
        self.assertNotEqual(theme.palette.name, initial_palette)

    def test_animation_interpolates_and_completes(self) -> None:
        """CardAnimation eases between endpoints and fires completion hook."""
        manager = AnimationManager()
        card = Card(Suit.SPADES, Rank.ACE, face_up=True)
        completed: list[bool] = []

        manager.schedule(
            card=card,
            start_pos=(0, 0),
            end_pos=(100, 200),
            duration=0.2,
            on_complete=lambda: completed.append(True),
        )
        self.assertTrue(manager.is_animating)
        self.assertIn(id(card), manager.in_flight_card_ids())

        manager.update(0.1)
        mid_x, mid_y = manager.animations[0].current_pos
        self.assertTrue(0 < mid_x < 100)
        self.assertTrue(0 < mid_y < 200)

        manager.update(0.2)
        self.assertFalse(manager.is_animating)
        self.assertEqual(completed, [True])

    def test_gui_hit_testing_and_non_spoiler_hover(self) -> None:
        """GUI selects face-up cards, rejects face-down, and draws cleanly."""
        gui = SolitaireGUI()
        gui.start_new_deal(seed=42)
        gui.animations.update(2.0)

        c0_pos = gui.tableau_positions(0)[0]
        sel = gui.hit_test((c0_pos[0] + 10, c0_pos[1] + 10))
        self.assertIsNotNone(sel)
        assert sel is not None
        self.assertEqual(sel.zone, "tableau")

        hx, hy = gui.tableau_positions(6)[0]
        hidden_sel = gui.hit_test((hx + 10, hy + 5))
        self.assertIsNone(hidden_sel)

        gui.hovered = sel
        gui.draw()

    def test_gui_click_auto_move_and_drag_drop(self) -> None:
        """Clicking auto-moves cards and dragging drops onto valid piles."""
        gui = SolitaireGUI()
        gui.start_new_deal(seed=42)
        gui.animations.update(2.0)

        # Seed 42: C0=[2♠], C1=[##, 9♥], C2=[##, ##, 3♥], C4=[..., 8♦],
        # C5=[..., 10♣]. Click C0 [2♠] -> auto-moves onto C2 [3♥]
        c0_x, c0_y = gui.tableau_positions(0)[0]
        click_pt = (c0_x + 15, c0_y + 15)
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": click_pt}
            )
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONUP, {"button": 1, "pos": click_pt}
            )
        )
        self.assertEqual(len(gui.board.tableau[0]), 0)
        self.assertEqual(len(gui.board.tableau[2]), 4)
        gui.animations.update(1.0)

        # Drag C1 [9♥] onto C5 [10♣] and verify exposed card flips face up
        c1_x, c1_y = gui.tableau_positions(1)[-1]
        c5_x, c5_y = gui.tableau_positions(5)[-1]
        start_pt = (c1_x + 20, c1_y + 20)
        drop_pt = (c5_x + 20, c5_y + 20)

        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": start_pt}
            )
        )
        gui.handle_event(
            pygame.event.Event(pygame.MOUSEMOTION, {"pos": drop_pt})
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONUP, {"button": 1, "pos": drop_pt}
            )
        )
        self.assertEqual(len(gui.board.tableau[1]), 1)
        self.assertTrue(gui.board.tableau[1][0].face_up)
        self.assertEqual(gui.board.tableau[5][-1].rank, Rank.NINE)

    def test_gui_defers_loss_banner_until_stock_cycled(self) -> None:
        """Loss overlay waits until all stock cards have been turned over."""
        board = Board()
        board.tableau[0] = [
            Card(Suit.HEARTS, Rank.SEVEN, face_up=True),
            Card(Suit.SPADES, Rank.SIX, face_up=True),
        ]
        board.tableau[1] = [Card(Suit.DIAMONDS, Rank.SEVEN, face_up=True)]
        board.stock = [
            Card(Suit.CLUBS, Rank.TEN, face_up=False),
            Card(Suit.SPADES, Rank.JACK, face_up=False),
        ]
        self.assertTrue(board.is_lost())

        gui = SolitaireGUI(board=board)
        sx, sy = gui.stock_pos
        stock_pt = (sx + 20, sy + 20)

        # Even though board.is_lost() is True, player hasn't checked stock yet
        self.assertIsNone(gui.game_result)

        # Draw card 1 and card 2 from stock: still no premature loss banner
        for _ in range(2):
            gui.handle_event(
                pygame.event.Event(
                    pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": stock_pt}
                )
            )
            gui.handle_event(
                pygame.event.Event(
                    pygame.MOUSEBUTTONUP, {"button": 1, "pos": stock_pt}
                )
            )
            gui.animations.update(1.0)
            self.assertIsNone(gui.game_result)

        # Clicking the now-empty stock slot triggers the loss banner
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": stock_pt}
            )
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONUP, {"button": 1, "pos": stock_pt}
            )
        )
        self.assertEqual(gui.game_result, "loss")

    def test_gui_auto_complete_popup_and_cascade(self) -> None:
        """Auto-complete popup supports manual dismiss and cascades to win."""
        board = Board()
        for suit in Suit:
            board.foundations[suit] = [
                Card(suit, rank, face_up=True)
                for rank in Rank
                if rank <= Rank.JACK
            ]
        # Remaining Queens and Kings split across tableau, waste, and stock
        board.tableau[0] = [
            Card(Suit.SPADES, Rank.KING, face_up=True),
            Card(Suit.HEARTS, Rank.QUEEN, face_up=True),
        ]
        board.tableau[1] = [
            Card(Suit.HEARTS, Rank.KING, face_up=True),
            Card(Suit.SPADES, Rank.QUEEN, face_up=True),
        ]
        board.tableau[2] = [Card(Suit.DIAMONDS, Rank.KING, face_up=True)]
        board.waste = [
            Card(Suit.DIAMONDS, Rank.QUEEN, face_up=True),
            Card(Suit.CLUBS, Rank.KING, face_up=True),
        ]
        board.stock = [Card(Suit.CLUBS, Rank.QUEEN, face_up=False)]

        gui = SolitaireGUI(board=board)
        self.assertTrue(gui.show_auto_complete_prompt)
        gui.draw()

        # Click "Play Manually" button to dismiss the popup
        _, _, manual_btn = gui._auto_complete_dialog_rects()
        manual_pt = manual_btn.center
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": manual_pt}
            )
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONUP, {"button": 1, "pos": manual_pt}
            )
        )
        self.assertFalse(gui.show_auto_complete_prompt)
        self.assertTrue(gui.auto_complete_dismissed)

        # Press [A] to trigger the curved auto-complete cascade
        gui.handle_event(
            pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_a})
        )
        self.assertTrue(gui.auto_completing)

        # Mid-flight arc lifts the first card above a straight horizontal line
        first_anim = gui.animations.animations[0]
        first_anim.start_pos = (100.0, 100.0)
        first_anim.end_pos = (300.0, 100.0)
        first_anim.elapsed = first_anim.duration * 0.5
        self.assertLess(first_anim.current_pos[1], 100)

        gui.update(2.0)
        gui.draw()
        gui.update(1.0)
        self.assertTrue(gui.board.is_won())
        self.assertEqual(gui.game_result, "win")


class TestPhase3MovesAndEndgame(unittest.TestCase):
    """Verify move execution, circular auto-move, and win/loss detection."""

    def test_stock_draw_and_waste_recycle(self) -> None:
        """Drawing empties stock into waste, then recycles in same order."""
        board = Board()
        c1 = Card(Suit.SPADES, Rank.FOUR, face_up=False)
        c2 = Card(Suit.HEARTS, Rank.SEVEN, face_up=False)
        board.stock = [c2, c1]

        drawn_first = board.draw_from_stock()
        self.assertEqual(drawn_first, [c1])
        self.assertTrue(c1.face_up)

        drawn_second = board.draw_from_stock()
        self.assertEqual(drawn_second, [c2])
        self.assertEqual(len(board.stock), 0)

        recycled = board.draw_from_stock()
        self.assertEqual(recycled, [])
        self.assertEqual(board.stock, [c2, c1])
        self.assertTrue(all(not c.face_up for c in board.stock))

    def test_tableau_sub_stack_move_and_auto_flip(self) -> None:
        """Moving a sub-stack transfers all cards and flips hidden top."""
        board = Board()
        hidden = Card(Suit.CLUBS, Rank.TWO, face_up=False)
        seven_s = Card(Suit.SPADES, Rank.SEVEN, face_up=True)
        six_h = Card(Suit.HEARTS, Rank.SIX, face_up=True)
        eight_d = Card(Suit.DIAMONDS, Rank.EIGHT, face_up=True)

        board.tableau[0] = [hidden, seven_s, six_h]
        board.tableau[1] = [eight_d]

        self.assertTrue(board.move_tableau_to_tableau(0, 1, 1))
        self.assertEqual(board.tableau[0], [hidden])
        self.assertTrue(hidden.face_up)
        self.assertEqual(board.tableau[1], [eight_d, seven_s, six_h])

    def test_auto_move_priority_and_circular_switching(self) -> None:
        """Auto-move prioritizes foundation and cycles valid tableau cols."""
        board = Board()
        board.tableau[0] = [Card(Suit.HEARTS, Rank.ACE, face_up=True)]
        board.tableau[1] = [Card(Suit.SPADES, Rank.TWO, face_up=True)]

        # Ace goes to Hearts foundation rather than onto [2♠]
        self.assertEqual(
            board.find_auto_move_for_tableau(0, 0),
            ("foundation", Suit.HEARTS),
        )

        # Circular tableau switching: [6♠] jumps to col 3, then to col 5
        board.reset()
        six_s = Card(Suit.SPADES, Rank.SIX, face_up=True)
        board.tableau[1] = [six_s]
        board.tableau[3] = [Card(Suit.HEARTS, Rank.SEVEN, face_up=True)]
        board.tableau[5] = [Card(Suit.DIAMONDS, Rank.SEVEN, face_up=True)]

        first_target = board.find_auto_move_for_tableau(1, 0)
        self.assertEqual(first_target, ("tableau", 3))
        board.move_tableau_to_tableau(1, 0, 3)

        second_target = board.find_auto_move_for_tableau(3, 1)
        self.assertEqual(second_target, ("tableau", 5))

    def test_win_and_deadlock_loss_detection(self) -> None:
        """Detect victory at 52 cards and deadlock while ignoring loops."""
        board = Board()
        for suit in Suit:
            board.foundations[suit] = [
                Card(suit, rank, face_up=True) for rank in Rank
            ]
        self.assertTrue(board.is_won())
        self.assertFalse(board.is_lost())

        # Deadlocked board where [6♠] could bounce between [7♥] and [7♦]
        # forever without revealing any face-down card or freeing a column
        board.reset()
        board.tableau[0] = [
            Card(Suit.HEARTS, Rank.SEVEN, face_up=True),
            Card(Suit.SPADES, Rank.SIX, face_up=True),
        ]
        board.tableau[1] = [Card(Suit.DIAMONDS, Rank.SEVEN, face_up=True)]
        self.assertFalse(board.is_won())
        self.assertTrue(board.is_lost())

        # Adding a playable Ace to stock makes the board NOT lost
        board.stock = [Card(Suit.CLUBS, Rank.ACE, face_up=False)]
        self.assertFalse(board.is_lost())

    def test_foundation_to_tableau_unlock_and_loop_rejection(self) -> None:
        """Foundation pull counts only when it unlocks real progress."""
        board = Board()
        board.foundations[Suit.SPADES] = [
            Card(Suit.SPADES, rank, face_up=True)
            for rank in (
                Rank.ACE,
                Rank.TWO,
                Rank.THREE,
                Rank.FOUR,
                Rank.FIVE,
            )
        ]
        board.tableau[0] = [
            Card(Suit.CLUBS, Rank.KING, face_up=False),
            Card(Suit.DIAMONDS, Rank.FOUR, face_up=True),
        ]
        board.tableau[1] = [
            Card(Suit.CLUBS, Rank.TEN, face_up=False),
            Card(Suit.HEARTS, Rank.SIX, face_up=True),
        ]

        # Pulling 5♠ onto 6♥ allows 4♦ to move and reveal hidden K♣
        self.assertFalse(board.is_lost())

        # Without 4♦ (nothing can use 5♠), bouncing 5♠ <-> 6♥ is NOT progress
        board.tableau[0] = []
        self.assertTrue(board.is_lost())

        # Equal-rank foundation swap (5♠ down, 4♦ over, 5♣ up) without hidden
        # card or net foundation gain is rejected as a deadlocked cycle
        board.foundations[Suit.CLUBS] = [
            Card(Suit.CLUBS, rank, face_up=True)
            for rank in (Rank.ACE, Rank.TWO, Rank.THREE, Rank.FOUR)
        ]
        board.tableau[0] = [
            Card(Suit.DIAMONDS, Rank.SIX, face_up=True),
            Card(Suit.CLUBS, Rank.FIVE, face_up=True),
            Card(Suit.DIAMONDS, Rank.FOUR, face_up=True),
        ]
        board.tableau[1] = [Card(Suit.HEARTS, Rank.SIX, face_up=True)]
        self.assertTrue(board.is_lost())

    def test_auto_complete_eligibility_and_lowest_rank_order(self) -> None:
        """Auto-complete requires revealed cards and picks lowest rank next."""
        board = Board()
        for suit in Suit:
            board.foundations[suit] = [
                Card(suit, rank, face_up=True)
                for rank in Rank
                if rank <= Rank.TEN
            ]
        board.tableau[0] = [
            Card(Suit.SPADES, Rank.KING, face_up=True),
            Card(Suit.HEARTS, Rank.QUEEN, face_up=True),
            Card(Suit.SPADES, Rank.JACK, face_up=True),
        ]
        board.tableau[1] = [
            Card(Suit.HEARTS, Rank.KING, face_up=True),
            Card(Suit.SPADES, Rank.QUEEN, face_up=True),
            Card(Suit.HEARTS, Rank.JACK, face_up=True),
        ]
        board.tableau[2] = [
            Card(Suit.CLUBS, Rank.KING, face_up=True),
            Card(Suit.DIAMONDS, Rank.QUEEN, face_up=True),
        ]
        board.tableau[3] = [
            Card(Suit.DIAMONDS, Rank.KING, face_up=True),
            Card(Suit.CLUBS, Rank.QUEEN, face_up=True),
        ]
        board.waste = [Card(Suit.DIAMONDS, Rank.JACK, face_up=True)]
        board.stock = [Card(Suit.CLUBS, Rank.JACK, face_up=False)]
        self.assertTrue(board.can_auto_complete())

        # Any face-down card on the tableau blocks auto-complete
        board.tableau[3][0].face_up = False
        self.assertFalse(board.can_auto_complete())
        board.tableau[3][0].face_up = True

        # Waste J♦ is tied at lowest rank (11), so Jacks move before Queens
        first_src = board.next_auto_complete_source()
        self.assertEqual(first_src, ("waste", -1))


class TestPhase4UndoRedo(unittest.TestCase):
    """Verify Board undo/redo deltas and GUI mouse-driven Undo/Redo buttons."""

    @staticmethod
    def _click(gui: SolitaireGUI, pos: tuple[int, int]) -> None:
        """Simulate a full left-mouse button press and release at pos."""
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": pos}
            )
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONUP, {"button": 1, "pos": pos}
            )
        )

    def test_undo_and_redo_all_move_types(self) -> None:
        """All 7 move categories revert and reapply piles and face_up flags."""
        board = Board()
        ace_h = Card(Suit.HEARTS, Rank.ACE, face_up=False)
        six_s = Card(Suit.SPADES, Rank.SIX, face_up=False)
        board.stock = [six_s, ace_h]

        hidden_k = Card(Suit.CLUBS, Rank.KING, face_up=False)
        seven_d = Card(Suit.DIAMONDS, Rank.SEVEN, face_up=True)
        board.tableau[0] = [hidden_k, seven_d]
        board.tableau[1] = [
            Card(Suit.HEARTS, Rank.NINE, face_up=False),
            Card(Suit.CLUBS, Rank.EIGHT, face_up=True),
        ]

        # 1 & 2: Stock draw twice, then recycle waste back into stock
        board.draw_from_stock()
        board.draw_from_stock()
        self.assertEqual(board.waste, [ace_h, six_s])
        board.draw_from_stock()
        self.assertEqual(board.undo_stack[-1].kind, MoveKind.STOCK_RECYCLE)

        # Undo recycle -> restores waste face-up in exact order
        board.undo()
        self.assertEqual(board.stock, [])
        self.assertEqual(board.waste, [ace_h, six_s])
        self.assertTrue(all(c.face_up for c in board.waste))

        # Redo recycle, then undo recycle + undo second draw -> waste=[ace_h]
        board.redo()
        self.assertEqual(board.stock, [six_s, ace_h])
        board.undo()
        board.undo()
        self.assertEqual(board.stock, [six_s])
        self.assertFalse(six_s.face_up)
        self.assertEqual(board.waste, [ace_h])

        # 3: Waste to foundation (A♥), then undo & redo
        self.assertTrue(board.move_waste_to_foundation())
        board.undo()
        self.assertEqual(board.waste, [ace_h])
        self.assertEqual(board.foundations[Suit.HEARTS], [])
        board.redo()
        self.assertEqual(board.foundations[Suit.HEARTS], [ace_h])

        # 4: Draw 6♠ and move waste -> tableau[0] onto 7♦
        board.draw_from_stock()
        self.assertTrue(board.move_waste_to_tableau(0))
        board.undo()
        self.assertEqual(board.waste, [six_s])
        self.assertEqual(board.tableau[0], [hidden_k, seven_d])
        board.redo()

        # 5: Move sub-stack [7♦, 6♠] from col 0 -> col 1 onto 8♣ (flips K♣)
        self.assertTrue(board.move_tableau_to_tableau(0, 1, 1))
        self.assertTrue(hidden_k.face_up)
        board.undo()
        self.assertFalse(hidden_k.face_up)
        self.assertEqual(board.tableau[0], [hidden_k, seven_d, six_s])
        self.assertEqual(len(board.tableau[1]), 2)
        board.redo()
        self.assertTrue(hidden_k.face_up)

        # 6 & 7: Tableau -> foundation and foundation -> tableau
        two_h = Card(Suit.HEARTS, Rank.TWO, face_up=True)
        hidden_q = Card(Suit.SPADES, Rank.QUEEN, face_up=False)
        board.tableau[2] = [hidden_q, two_h]
        board.tableau[3] = [Card(Suit.CLUBS, Rank.THREE, face_up=True)]

        self.assertTrue(board.move_tableau_to_foundation(2))
        self.assertTrue(hidden_q.face_up)
        board.undo()
        self.assertFalse(hidden_q.face_up)
        self.assertEqual(board.tableau[2], [hidden_q, two_h])
        board.redo()

        self.assertTrue(board.move_foundation_to_tableau(Suit.HEARTS, 3))
        board.undo()
        self.assertEqual(board.foundations[Suit.HEARTS][-1], two_h)
        self.assertEqual(len(board.tableau[3]), 1)
        board.redo()
        self.assertEqual(board.tableau[3][-1], two_h)

    def test_new_move_clears_redo_and_deal_clears_history(self) -> None:
        """Branching with a new move clears redo; new deal clears all."""
        board = Board()
        board.stock = [
            Card(Suit.CLUBS, Rank.FIVE, face_up=False),
            Card(Suit.HEARTS, Rank.ACE, face_up=False),
        ]
        board.draw_from_stock()
        board.undo()
        self.assertTrue(board.can_redo())

        board.draw_from_stock()
        self.assertFalse(board.can_redo())
        self.assertTrue(board.can_undo())

        board.deal_new_game(seed=42)
        self.assertFalse(board.can_undo())
        self.assertFalse(board.can_redo())

    def test_gui_bottom_bar_undo_redo_and_new_deal_buttons(self) -> None:
        """Bottom bar buttons execute Undo, Redo, and New Deal via mouse."""
        gui = SolitaireGUI()
        gui.start_new_deal(seed=42)
        gui.animations.update(2.0)

        btns = gui._bottom_bar_rects()
        self.assertFalse(gui.can_undo_ui)
        self.assertFalse(gui.can_redo_ui)

        # Drag C1 [9♥] onto C5 [10♣], exposing hidden card in C1
        c1_x, c1_y = gui.tableau_positions(1)[-1]
        c5_x, c5_y = gui.tableau_positions(5)[-1]
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN,
                {"button": 1, "pos": (c1_x + 20, c1_y + 20)},
            )
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEMOTION, {"pos": (c5_x + 20, c5_y + 20)}
            )
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONUP,
                {"button": 1, "pos": (c5_x + 20, c5_y + 20)},
            )
        )
        gui.animations.update(1.0)
        self.assertTrue(gui.board.tableau[1][0].face_up)
        self.assertTrue(gui.can_undo_ui)

        # Click bottom Undo button -> re-hides C1[0] and schedules reverse anim
        self._click(gui, btns["undo"].center)
        self.assertTrue(gui.animations.is_animating)
        self.assertEqual(len(gui.board.tableau[1]), 2)
        self.assertFalse(gui.board.tableau[1][0].face_up)
        self.assertTrue(gui.can_redo_ui)
        gui.draw()
        gui.animations.update(1.0)

        # Click bottom Redo button -> reapplies move and flips C1[0] face-up
        self._click(gui, btns["redo"].center)
        self.assertTrue(gui.animations.is_animating)
        self.assertEqual(len(gui.board.tableau[1]), 1)
        self.assertTrue(gui.board.tableau[1][0].face_up)
        gui.animations.update(1.0)

        # Click bottom New Deal button -> opens chooser; confirm deals fresh
        self._click(gui, btns["new_deal"].center)
        self.assertEqual(gui._pending_draw_count, 1)
        _, _, deal_btn, _ = gui._new_deal_dialog_rects()
        self._click(gui, deal_btn.center)
        self.assertFalse(gui.board.can_undo())
        self.assertFalse(gui.board.can_redo())

    def test_gui_loss_modal_undo_allows_chained_rollback(self) -> None:
        """Loss modal Undo closes banner and permits multiple chained Undos."""
        board = Board()
        board.tableau[0] = [Card(Suit.HEARTS, Rank.SEVEN, face_up=True)]
        board.tableau[1] = [Card(Suit.DIAMONDS, Rank.SEVEN, face_up=True)]
        board.tableau[2] = [Card(Suit.SPADES, Rank.SIX, face_up=True)]

        gui = SolitaireGUI(board=board)
        # Move 1: click C2 [6♠] -> onto C0 [7♥] (frees col 2, still deadlocked
        # once done because no Kings exist, and stock/waste are empty!)
        c2_x, c2_y = gui.tableau_positions(2)[0]
        self._click(gui, (c2_x + 15, c2_y + 15))
        gui.animations.update(1.0)
        self.assertEqual(gui.game_result, "loss")
        gui.draw()

        # Click Undo directly on the Loss modal -> closes modal and rolls back
        _, modal_undo, _ = gui._end_dialog_rects()
        assert modal_undo is not None
        self._click(gui, modal_undo.center)
        gui.animations.update(1.0)
        self.assertIsNone(gui.game_result)
        self.assertEqual(len(gui.board.tableau[2]), 1)

        # Redo from bottom bar re-applies the move and triggers Loss modal
        btns = gui._bottom_bar_rects()
        self._click(gui, btns["redo"].center)
        gui.animations.update(1.0)
        self.assertEqual(gui.game_result, "loss")

        # Click New Deal on the Loss modal -> opens chooser; confirm deals
        _, _, modal_deal = gui._end_dialog_rects()
        self._click(gui, modal_deal.center)
        self.assertIsNotNone(gui._pending_draw_count)
        _, opt_rects, deal_btn, _ = gui._new_deal_dialog_rects()
        self._click(gui, opt_rects[3].center)
        self._click(gui, deal_btn.center)
        self.assertIsNone(gui.game_result)
        self.assertEqual(gui.board.draw_count, 3)
        self.assertEqual(len(gui.board.stock), 24)

    def test_multi_draw_partial_batch_recycle_and_undo_redo(self) -> None:
        """Draw-3 pulls 3 then 2, tracks recycles, and undoes/redoes."""
        with self.assertRaises(ValueError):
            Board(draw_count=4)

        board = Board(draw_count=3)
        cards = [
            Card(Suit.CLUBS, Rank(r), face_up=False) for r in range(2, 7)
        ]
        board.stock = list(cards)

        first = board.draw_from_stock()
        self.assertEqual(len(first), 3)
        self.assertEqual(first, [cards[4], cards[3], cards[2]])
        self.assertTrue(all(c.face_up for c in board.waste))

        second = board.draw_from_stock()
        self.assertEqual(len(second), 2)
        self.assertEqual(second, [cards[1], cards[0]])
        self.assertEqual(len(board.stock), 0)

        recycled = board.draw_from_stock()
        self.assertEqual(recycled, [])
        self.assertEqual(board.recycle_count, 1)
        self.assertEqual(board.stock, cards)

        # Undo recycle -> recycle_count drops back to 0 and waste has 5 cards
        board.undo()
        self.assertEqual(board.recycle_count, 0)
        self.assertEqual(len(board.waste), 5)

        # Undo partial 2-card draw -> 2 face-down cards back on stock
        board.undo()
        self.assertEqual(len(board.waste), 3)
        self.assertEqual(board.stock, [cards[0], cards[1]])
        self.assertTrue(all(not c.face_up for c in board.stock))

        # Redo both steps -> stock full again and recycle_count == 1
        board.redo()
        board.redo()
        self.assertEqual(board.recycle_count, 1)
        self.assertEqual(len(board.stock), 5)

    def test_multi_draw_reachability_buried_vs_parity_shift(self) -> None:
        """Draw-3 flags buried Ace as lost unless recycle parity exposes it."""
        board = Board(draw_count=3)
        board.tableau[0] = [
            Card(Suit.HEARTS, Rank.SEVEN, face_up=True),
            Card(Suit.SPADES, Rank.SIX, face_up=True),
        ]
        board.tableau[1] = [Card(Suit.DIAMONDS, Rank.SEVEN, face_up=True)]

        # Stock (top is rightmost A♣): drawing 3 puts [A♣, J♠, 10♣] in waste
        # so only 10♣ ever surfaces; A♣ stays permanently buried -> lost!
        ace_c = Card(Suit.CLUBS, Rank.ACE, face_up=False)
        jack_s = Card(Suit.SPADES, Rank.JACK, face_up=False)
        ten_c = Card(Suit.CLUBS, Rank.TEN, face_up=False)
        board.stock = [ten_c, jack_s, ace_c]
        self.assertTrue(board.is_lost())

        # With [9♣] already in waste, pass 1 yields [9♣, J♠, A♣, 10♣], recycle
        # yields stock=[10♣, A♣, J♠, 9♣], and pass 2 draws [9♣, J♠, A♣] ->
        # A♣ surfaces on top of waste! Not lost!
        board.waste = [Card(Suit.CLUBS, Rank.NINE, face_up=True)]
        board.stock = [ten_c, ace_c, jack_s]
        self.assertFalse(board.is_lost())

    def test_gui_fanned_waste_and_new_deal_draw_chooser(self) -> None:
        """New Deal popup picks Draw 1/2/3 without mid-game draw button."""
        gui = SolitaireGUI()
        btns = gui._bottom_bar_rects()
        self.assertNotIn("draw_mode", btns)

        # Initial empty-board dialog has no Cancel button; pick Draw 3 & deal
        gui.open_new_deal_dialog()
        _, opt_rects, deal_btn, cancel_btn = gui._new_deal_dialog_rects()
        self.assertIsNone(cancel_btn)
        self._click(gui, opt_rects[3].center)
        self._click(gui, deal_btn.center)
        gui.animations.update(2.0)
        self.assertEqual(gui.board.draw_count, 3)

        # Draw 3 cards from stock -> waste fans out horizontally
        sx, sy = gui.stock_pos
        self._click(gui, (sx + 20, sy + 20))
        gui.animations.update(1.0)
        self.assertEqual(len(gui.board.waste), 3)
        fan_pos = gui.waste_fan_positions()
        self.assertEqual(len(fan_pos), 3)
        self.assertGreater(fan_pos[2][0], fan_pos[0][0])

        # Left edge of buried 1st fanned card is not selectable; top card is
        buried_pt = (fan_pos[0][0] + 5, fan_pos[0][1] + 20)
        self.assertIsNone(gui.hit_test(buried_pt))
        top_hit = gui.hit_test((fan_pos[2][0] + 20, fan_pos[2][1] + 20))
        self.assertIsNotNone(top_hit)
        assert top_hit is not None
        self.assertEqual(top_hit.zone, "waste")

        # Mid-game New Deal pre-selects Draw 3 and offers Cancel to keep game
        self._click(gui, btns["new_deal"].center)
        self.assertEqual(gui._pending_draw_count, 3)
        gui.draw()
        _, opt_rects, deal_btn, cancel_btn = gui._new_deal_dialog_rects()
        self.assertIsNotNone(cancel_btn)
        assert cancel_btn is not None
        self._click(gui, cancel_btn.center)
        self.assertIsNone(gui._pending_draw_count)
        self.assertEqual(gui.board.draw_count, 3)
        self.assertEqual(len(gui.board.waste), 3)

        # Reopen New Deal, choose Draw 2, and click Deal Cards
        self._click(gui, btns["new_deal"].center)
        _, opt_rects, deal_btn, _ = gui._new_deal_dialog_rects()
        self._click(gui, opt_rects[2].center)
        self._click(gui, deal_btn.center)
        self.assertIsNone(gui._pending_draw_count)
        self.assertEqual(gui.board.draw_count, 2)
        self.assertEqual(len(gui.board.waste), 0)
        self.assertFalse(gui.board.can_undo())


class TestPhase5TimerAndScoring(unittest.TestCase):
    """Verify GameTimer, ScoreTracker rules, anti-exploits, and GUI HUD."""

    @staticmethod
    def _click(gui: SolitaireGUI, pos: tuple[int, int]) -> None:
        """Simulate a full left-mouse button press and release at pos."""
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": pos}
            )
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONUP, {"button": 1, "pos": pos}
            )
        )

    def test_timer_lazy_start_pause_stop_and_multiplier(self) -> None:
        """Timer waits for first move, pauses cleanly, and scales 11x..1x."""
        timer = GameTimer()
        timer.tick(25.0)
        self.assertEqual(timer.elapsed, 0.0)
        self.assertEqual(timer.formatted, "00:00")
        self.assertAlmostEqual(timer.multiplier, 11.0)

        timer.start()
        timer.tick(180.0)
        self.assertEqual(timer.formatted, "03:00")
        self.assertAlmostEqual(timer.multiplier, 8.0)

        timer.pause()
        timer.tick(60.0)
        self.assertEqual(timer.elapsed, 180.0)

        timer.resume()
        timer.tick(120.0)
        self.assertEqual(timer.formatted, "05:00")
        self.assertAlmostEqual(timer.multiplier, 6.0)

        timer.tick(300.0)
        self.assertEqual(timer.formatted, "10:00")
        self.assertAlmostEqual(timer.multiplier, 1.0)

        timer.tick(3061.0)
        self.assertEqual(timer.formatted, "01:01:01")
        self.assertAlmostEqual(timer.multiplier, 1.0)

        timer.stop()
        timer.tick(30.0)
        self.assertEqual(timer.elapsed, 3661.0)
        timer.reopen()
        timer.tick(4.0)
        self.assertEqual(timer.elapsed, 3665.0)

    def test_microsoft_move_points_and_non_flip_tableau_zero(self) -> None:
        """Move types award Microsoft values and repeated non-flips give 0."""
        scorer = ScoreTracker()
        c_ace = Card(Suit.SPADES, Rank.ACE, face_up=True)
        c_six = Card(Suit.HEARTS, Rank.SIX, face_up=True)

        # Waste -> Tableau: +5
        scorer.record_move(
            MoveRecord(kind=MoveKind.WASTE_TO_TABLEAU, cards=(c_six,))
        )
        self.assertEqual(scorer.base_score, 5)

        # Waste -> Foundation: +10 (total 15)
        scorer.record_move(
            MoveRecord(
                kind=MoveKind.WASTE_TO_FOUNDATION,
                cards=(c_ace,),
                target_suit=Suit.SPADES,
            )
        )
        self.assertEqual(scorer.base_score, 15)

        # Tableau -> Tableau without flip: 0 (no farming back and forth)
        scorer.record_move(
            MoveRecord(
                kind=MoveKind.TABLEAU_TO_TABLEAU,
                cards=(c_six,),
                flipped_source_top=False,
            )
        )
        scorer.record_move(
            MoveRecord(
                kind=MoveKind.TABLEAU_TO_TABLEAU,
                cards=(c_six,),
                flipped_source_top=False,
            )
        )
        self.assertEqual(scorer.base_score, 15)

        # Tableau -> Tableau with flip: +5 (total 20)
        scorer.record_move(
            MoveRecord(
                kind=MoveKind.TABLEAU_TO_TABLEAU,
                cards=(c_six,),
                flipped_source_top=True,
            )
        )
        self.assertEqual(scorer.base_score, 20)

        # Tableau -> Foundation with flip: +10 + 5 = +15 (total 35)
        c_two = Card(Suit.SPADES, Rank.TWO, face_up=True)
        scorer.record_move(
            MoveRecord(
                kind=MoveKind.TABLEAU_TO_FOUNDATION,
                cards=(c_two,),
                target_suit=Suit.SPADES,
                flipped_source_top=True,
            )
        )
        self.assertEqual(scorer.base_score, 35)

        # Foundation -> Tableau (-15 -> 20) then back up (+10 -> 30, net -5)
        scorer.record_move(
            MoveRecord(
                kind=MoveKind.FOUNDATION_TO_TABLEAU,
                cards=(c_two,),
                source_suit=Suit.SPADES,
            )
        )
        self.assertEqual(scorer.base_score, 20)
        scorer.record_move(
            MoveRecord(
                kind=MoveKind.TABLEAU_TO_FOUNDATION,
                cards=(c_two,),
                target_suit=Suit.SPADES,
            )
        )
        self.assertEqual(scorer.base_score, 30)

    def test_foundation_zero_floor_anti_exploit_and_undo_redo(self) -> None:
        """Pulling from foundation near 0 points cannot farm points back."""
        scorer = ScoreTracker()
        ace = Card(Suit.HEARTS, Rank.ACE, face_up=True)

        # Case 1: score is 0 -> pull down (stays 0) -> push back up (stays 0!)
        pull = MoveRecord(
            kind=MoveKind.FOUNDATION_TO_TABLEAU,
            cards=(ace,),
            source_suit=Suit.HEARTS,
        )
        push = MoveRecord(
            kind=MoveKind.TABLEAU_TO_FOUNDATION,
            cards=(ace,),
            target_suit=Suit.HEARTS,
        )
        scorer.record_move(pull)
        self.assertEqual(scorer.base_score, 0)
        scorer.record_move(push)
        self.assertEqual(scorer.base_score, 0)

        # Case 2: score is 8 -> pull down pays 8 (score 0) -> push up gets 3
        scorer.reset()
        scorer.base_score = 8
        scorer.record_move(pull)
        self.assertEqual(scorer.base_score, 0)
        scorer.record_move(push)
        self.assertEqual(scorer.base_score, 3)

        # Undoing push restores cap and deducts undo penalty (clamped at 0);
        # redoing push still awards only 3, never 10.
        scorer.record_undo(push)
        self.assertEqual(scorer.base_score, 0)
        scorer.record_redo(push)
        self.assertEqual(scorer.base_score, 3)

    def test_recycle_penalties_draw_1_2_3_and_clamped_undo(self) -> None:
        """Draw 1/2/3 enforce 0/2/3 free recycles and clamped undo deltas."""
        rec = MoveRecord(kind=MoveKind.STOCK_RECYCLE)

        # Draw 1: 0 free recycles (-100 immediately, clamped at 0)
        s1 = ScoreTracker()
        s1.base_score = 35
        s1.record_move(rec, draw_count=1)
        self.assertEqual(s1.base_score, 0)
        # Undo restores 35 (not +100) minus 5 undo penalty = 30
        s1.record_undo(rec)
        self.assertEqual(s1.base_score, 30)

        # Draw 2: 2 free recycles, then -20 on 3rd recycle
        s2 = ScoreTracker()
        s2.base_score = 50
        s2.record_move(rec, draw_count=2)
        s2.record_move(rec, draw_count=2)
        self.assertEqual(s2.base_score, 50)
        s2.record_move(rec, draw_count=2)
        self.assertEqual(s2.base_score, 30)
        s2.record_undo(rec)
        self.assertEqual(s2.base_score, 45)
        s2.record_redo(rec, draw_count=2)
        self.assertEqual(s2.base_score, 25)

        # Draw 3: 3 free recycles, then -20 on 4th recycle
        s3 = ScoreTracker()
        s3.base_score = 50
        for _ in range(3):
            s3.record_move(rec, draw_count=3)
        self.assertEqual(s3.base_score, 50)
        s3.record_move(rec, draw_count=3)
        self.assertEqual(s3.base_score, 30)

    def test_gui_timer_pause_undo_penalty_and_win_multiplier(self) -> None:
        """GUI starts timer on 1st move, pauses on modals, and locks win xN."""
        gui = SolitaireGUI()
        gui.start_new_deal(seed=42)
        gui.update(2.0)
        self.assertEqual(gui.timer.elapsed, 0.0)
        self.assertEqual(gui.scorer.base_score, 0)

        # Drag C1 [9♥] onto C5 [10♣], flipping hidden card (+5 pts) & starting
        c1_x, c1_y = gui.tableau_positions(1)[-1]
        c5_x, c5_y = gui.tableau_positions(5)[-1]
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN,
                {"button": 1, "pos": (c1_x + 20, c1_y + 20)},
            )
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEMOTION, {"pos": (c5_x + 20, c5_y + 20)}
            )
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONUP,
                {"button": 1, "pos": (c5_x + 20, c5_y + 20)},
            )
        )
        self.assertEqual(gui.scorer.base_score, 5)
        self.assertEqual(gui.scorer.moves, 1)
        self.assertTrue(gui.timer.started)

        gui.update(60.0)
        self.assertAlmostEqual(gui.timer.elapsed, 60.0)
        self.assertAlmostEqual(gui.timer.multiplier, 10.0)

        # Opening New Deal modal pauses timer; canceling resumes
        gui.open_new_deal_dialog()
        gui.update(45.0)
        self.assertAlmostEqual(gui.timer.elapsed, 60.0)
        gui._pending_draw_count = None
        gui.update(60.0)
        self.assertAlmostEqual(gui.timer.elapsed, 120.0)

        # Undo reverts +5 and applies -5 penalty (clamped at 0); Redo gives +5
        btns = gui._bottom_bar_rects()
        self._click(gui, btns["undo"].center)
        self.assertEqual(gui.scorer.base_score, 0)
        self._click(gui, btns["redo"].center)
        self.assertEqual(gui.scorer.base_score, 5)

        # Set up nearly won board with 1 card left in tableau for auto-complete
        win_board = Board()
        for suit in Suit:
            limit = 12 if suit == Suit.SPADES else 13
            win_board.foundations[suit] = [
                Card(suit, Rank(r), face_up=True) for r in range(1, limit + 1)
            ]
        win_board.tableau[0] = [Card(Suit.SPADES, Rank.KING, face_up=True)]

        win_gui = SolitaireGUI(board=win_board)
        win_gui.scorer.base_score = 190
        win_gui.timer.start()
        win_gui.timer.elapsed = 120.0  # 02:00 -> x9.00 multiplier

        self.assertTrue(win_gui.start_auto_complete())
        win_gui.update(1.0)
        self.assertEqual(win_gui.game_result, "win")
        self.assertAlmostEqual(win_gui.timer.elapsed, 120.0)
        self.assertEqual(win_gui.scorer.base_score, 200)
        self.assertEqual(win_gui.scorer.display_score, 1800)
        win_gui.draw()

    def test_session_multi_round_stats_restart_seed_and_history(self) -> None:
        """GameSession tracks played/won rounds, bests, and seed restarts."""
        session = GameSession()
        seed_unused = session.begin_round(seed=111, draw_count=1)
        self.assertEqual(seed_unused, 111)
        # Replacing an untouched deal (0 moves) does not count a played round
        seed_one = session.begin_round(seed=222, draw_count=2)
        self.assertEqual(seed_one, 222)
        self.assertEqual(session.rounds_played, 0)
        self.assertEqual(len(session.history), 0)

        # Round 1: play and win at 04:00 (x7.0) with base 100 -> final 700
        session.mark_move_made()
        session.scorer.base_score = 100
        session.scorer.moves = 12
        session.timer.start()
        session.timer.tick(240.0)
        final_one = session.record_win()
        self.assertEqual(final_one, 700)
        self.assertEqual(session.rounds_played, 1)
        self.assertEqual(session.rounds_won, 1)
        self.assertEqual(session.best_score, 700)
        self.assertTrue(session.is_new_best)
        self.assertEqual(session.formatted_best_time, "04:00")
        self.assertAlmostEqual(session.win_rate, 100.0)

        # Round 2: restart same seed (222), make 1 move, then abandon for Rd 3
        restarted_seed = session.restart_round()
        self.assertEqual(restarted_seed, 222)
        self.assertEqual(session.current_draw_count, 2)
        self.assertFalse(session.is_new_best)
        self.assertEqual(session.scorer.base_score, 0)
        session.mark_move_made()
        session.scorer.base_score = 15
        session.begin_round(seed=333, draw_count=3)
        self.assertEqual(session.rounds_played, 2)
        self.assertEqual(session.rounds_won, 1)
        self.assertAlmostEqual(session.win_rate, 50.0)
        self.assertEqual(len(session.history), 2)
        self.assertFalse(session.history[-1].won)
        self.assertEqual(session.total_score, 715)

        # Round 3: faster win (02:00 -> x9.0) with base 50 -> final 450 (< 700)
        session.mark_move_made()
        session.scorer.base_score = 50
        session.timer.start()
        session.timer.tick(120.0)
        session.record_win()
        self.assertFalse(session.is_new_best)
        self.assertEqual(session.best_score, 700)
        self.assertEqual(session.formatted_best_time, "02:00")
        self.assertEqual(session.rounds_won, 2)
        self.assertEqual(session.rounds_played, 3)

        session.reset_session()
        self.assertEqual(session.rounds_played, 0)
        self.assertEqual(session.rounds_won, 0)
        self.assertEqual(session.best_score, 0)
        self.assertEqual(session.formatted_best_time, "--:--")
        self.assertEqual(len(session.history), 0)

    def test_gui_restart_deal_and_session_modal_controls(self) -> None:
        """Restart replays exact layout and Session modal pauses/resets."""
        gui = SolitaireGUI()
        gui.start_new_deal(seed=77)
        gui.animations.update(2.0)
        initial_layout = gui.board.render_text()

        # Draw from stock -> starts round 1 and alters board state
        sx, sy = gui.stock_pos
        self._click(gui, (sx + 20, sy + 20))
        gui.update(30.0)
        self.assertNotEqual(gui.board.render_text(), initial_layout)
        self.assertEqual(gui.session.rounds_played, 1)
        self.assertAlmostEqual(gui.timer.elapsed, 30.0)

        # Click top-bar SESSION pill -> opens modal and pauses timer
        self._click(gui, gui._session_pill_rect().center)
        self.assertTrue(gui._show_session_modal)
        gui.draw()
        gui.update(45.0)
        self.assertAlmostEqual(gui.timer.elapsed, 30.0)

        # Close Session modal, then click bottom Restart button
        _, reset_btn, close_btn = gui._session_dialog_rects()
        self._click(gui, close_btn.center)
        self.assertFalse(gui._show_session_modal)

        btns = gui._bottom_bar_rects()
        self._click(gui, btns["restart"].center)
        gui.animations.update(2.0)
        self.assertEqual(gui.board.render_text(), initial_layout)
        self.assertEqual(gui.timer.elapsed, 0.0)
        self.assertEqual(gui.scorer.base_score, 0)
        self.assertEqual(len(gui.session.history), 1)
        self.assertFalse(gui.session.history[0].won)

        # Reopen Session modal via [S] key and reset session stats
        gui.handle_event(
            pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_s})
        )
        self.assertTrue(gui._show_session_modal)
        _, reset_btn, close_btn = gui._session_dialog_rects()
        self._click(gui, reset_btn.center)
        self.assertEqual(gui.session.rounds_played, 0)
        self.assertEqual(len(gui.session.history), 0)
        self._click(gui, close_btn.center)
        self.assertFalse(gui._show_session_modal)

    def test_two_step_themes_menu_felt_bounds_hint_and_rules(self) -> None:
        """2-step Themes menu switches assets and cards stay inside felt."""
        gui = SolitaireGUI()
        gui.start_new_deal(seed=42)
        gui.animations.update(2.0)

        layout = gui._layout()
        # Step 1: click dock THEMES -> opens 3-category hub
        self._click(gui, layout.dock_btns["themes"].center)
        self.assertEqual(gui._theme_menu_page, "hub")
        gui.draw()

        hub_rects = gui._theme_dialog_rects()
        self.assertEqual(
            set(hub_rects.category_rects.keys()),
            {"tables", "backs", "faces"},
        )

        # Step 2a: open 3D Tables gallery (2 pages x 8 = 16), flip to page 2
        self._click(gui, hub_rects.category_rects["tables"].center)
        self.assertEqual(gui._theme_menu_page, "tables")
        t_rects = gui._theme_dialog_rects()
        self.assertEqual(t_rects.page_count, 2)
        self.assertEqual(len(t_rects.option_rects), 8)
        assert t_rects.next_btn is not None
        self._click(gui, t_rects.next_btn.center)
        gui.draw()
        t_p2 = gui._theme_dialog_rects()
        self.assertEqual(t_p2.subpage, 1)
        self._click(gui, t_p2.option_rects[3].center)
        assert gui.theme.background_path is not None
        self.assertEqual(
            gui.theme.background_path.stem, "12_bronze_clockwork"
        )
        assert t_p2.back_btn is not None
        self._click(gui, t_p2.back_btn.center)
        self.assertEqual(gui._theme_menu_page, "hub")

        # Step 2b: open Card Backs gallery (2 pages x 8 = 16), flip to page 2
        hub_rects = gui._theme_dialog_rects()
        self._click(gui, hub_rects.category_rects["backs"].center)
        self.assertEqual(gui._theme_menu_page, "backs")
        b_rects = gui._theme_dialog_rects()
        self.assertEqual(b_rects.page_count, 2)
        assert b_rects.next_btn is not None
        self._click(gui, b_rects.next_btn.center)
        gui.draw()
        b_p2 = gui._theme_dialog_rects()
        self._click(gui, b_p2.option_rects[0].center)
        assert gui.theme.card_back_path is not None
        self.assertEqual(gui.theme.card_back_path.stem, "09_clockwork_chronos")
        assert b_p2.back_btn is not None
        self._click(gui, b_p2.back_btn.center)

        # Step 2c: open Card Faces gallery (2 pages x 6 = 12), flip to page 2
        hub_rects = gui._theme_dialog_rects()
        self._click(gui, hub_rects.category_rects["faces"].center)
        self.assertEqual(gui._theme_menu_page, "faces")
        f_rects = gui._theme_dialog_rects()
        self.assertEqual(f_rects.page_count, 2)
        assert f_rects.next_btn is not None
        self._click(gui, f_rects.next_btn.center)
        gui.draw()
        f_p2 = gui._theme_dialog_rects()
        self._click(gui, f_p2.option_rects[4].center)
        self.assertEqual(gui.theme.palette.name, "Four-Color Pro")
        self._click(gui, f_p2.close_btn.center)
        self.assertIsNone(gui._theme_menu_page)

        # Verify strict separation: even with a 15-card stack at 1000x540,
        # cards never spill off felt_rect or overlap the bottom dock HUD.
        gui.win_width, gui.win_height = 1000, 540
        gui.screen = pygame.display.set_mode((1000, 540))
        gui.board.tableau[6] = [
            Card(Suit.SPADES, Rank.KING, face_up=(i >= 6)) for i in range(15)
        ]
        min_lay = gui._layout()
        bottom_card_y = gui.tableau_positions(6)[-1][1] + gui.card_h
        self.assertLessEqual(bottom_card_y, min_lay.felt_rect.bottom)
        self.assertLess(bottom_card_y, min_lay.dock_box.top)

        # Verify Hint arc and Rules modal from compact dock
        self._click(gui, min_lay.dock_btns["hint"].center)
        self.assertIsNotNone(gui._hint_rects)
        self.assertGreater(gui._hint_timer, 0.0)
        gui.draw()
        gui.update(3.0)
        self.assertIsNone(gui._hint_rects)

        gui.timer.start()
        gui.update(10.0)
        self.assertAlmostEqual(gui.timer.elapsed, 10.0)
        self._click(gui, min_lay.dock_btns["rules"].center)
        self.assertTrue(gui._show_rules_modal)
        gui.draw()
        gui.update(25.0)
        self.assertAlmostEqual(gui.timer.elapsed, 10.0)
        _, rules_close = gui._rules_dialog_rects()
        self._click(gui, rules_close.center)
        self.assertFalse(gui._show_rules_modal)

    def test_hint_finds_buried_foundation_expose_and_stops_dead_stock(
        self,
    ) -> None:
        """Hint highlights foundation-unblocking stack and ends dead stock."""
        sm = {
            "S": Suit.SPADES,
            "H": Suit.HEARTS,
            "D": Suit.DIAMONDS,
            "C": Suit.CLUBS,
        }
        rm = {
            "A": 1,
            "2": 2,
            "3": 3,
            "4": 4,
            "5": 5,
            "6": 6,
            "7": 7,
            "8": 8,
            "9": 9,
            "10": 10,
            "J": 11,
            "Q": 12,
            "K": 13,
        }

        def mk(spec: str) -> list[Card]:
            return [
                Card(Suit.CLUBS, Rank.ACE, False)
                if tok == "##"
                else Card(sm[tok[-1]], Rank(rm[tok[:-1]]), True)
                for tok in spec.split()
            ]

        board = Board(draw_count=1)
        c_5c = Card(Suit.CLUBS, Rank.FIVE, False)
        c_8d = Card(Suit.DIAMONDS, Rank.EIGHT, True)
        board.stock = [c_5c]
        board.waste = [c_8d]
        board.foundations[Suit.HEARTS] = mk("AH 2H")
        board.foundations[Suit.SPADES] = mk("AS 2S 3S")
        board.tableau[0] = mk("KD QC JD 10S 9H 8C 7D 6C 5H 4S 3D 2C")
        board.tableau[1] = mk("KC QD JS 10H 9S 8H")
        board.tableau[2] = mk("## ## 6D 5S 4H 3C")
        board.tableau[3] = mk("KS QH JC 10D")
        board.tableau[4] = mk("KH QS JH 10C 9D 8S 7H")
        board.tableau[5] = mk("## ## 5D 4C")
        board.tableau[6] = mk("## ## ## ## 4D")

        gui = SolitaireGUI(board=board)
        # Simulate player having already seen both stock/waste cards earlier
        sx, sy = gui.stock_pos
        self._click(gui, (sx + 20, sy + 20))
        gui.animations.update(1.0)

        # Hint must point to [3D, 2C] (Col 0) -> 4C (Col 5), NOT stock refresh!
        self.assertTrue(gui.trigger_hint())
        assert gui._hint_rects is not None
        src_r, dst_r = gui._hint_rects
        self.assertEqual(src_r.x, gui.col_x(0))
        self.assertEqual(dst_r.x, gui.col_x(5))

        # Execute [3D, 2C] -> Col 5, then click exposed 4S -> Foundation S
        p_3d = gui.tableau_positions(0)[10]
        self._click(gui, (p_3d[0] + 15, p_3d[1] + 5))
        gui.animations.update(1.0)
        self.assertIsNone(gui.game_result)

        p_4s = gui.tableau_positions(0)[-1]
        self._click(gui, (p_4s[0] + 15, p_4s[1] + 15))
        gui.animations.update(1.0)

        # Since all stock cards were already seen and no moves remain, game
        # stops immediately with 'loss' instead of endless stock refreshing!
        self.assertTrue(gui.board.is_lost())
        self.assertEqual(gui.game_result, "loss")


class TestPhase6SettingsPersistenceAndPolish(unittest.TestCase):
    """Verify deck orders, settings, JSON persistence, and visual polish."""

    @classmethod
    def setUpClass(cls) -> None:
        """Configure headless SDL video driver for Phase 6 GUI tests."""
        cls._prev_driver = os.environ.get("SDL_VIDEODRIVER")
        os.environ["SDL_VIDEODRIVER"] = "dummy"

    @classmethod
    def tearDownClass(cls) -> None:
        """Shut down Pygame and restore previous SDL video driver."""
        pygame.quit()
        if cls._prev_driver is None:
            os.environ.pop("SDL_VIDEODRIVER", None)
        else:
            os.environ["SDL_VIDEODRIVER"] = cls._prev_driver

    @staticmethod
    def _click(gui: SolitaireGUI, pos: tuple[int, int]) -> None:
        """Simulate a full left-mouse button press and release at pos."""
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": pos}
            )
        )
        gui.handle_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONUP, {"button": 1, "pos": pos}
            )
        )

    def test_deck_order_modes_winnable_and_ordered_restart(self) -> None:
        """Ordered and Winnable deck orders deal deterministically."""
        with self.assertRaises(ValueError):
            Board().set_deck_order("invalid")  # type: ignore[arg-type]

        b_ord_1 = Board(deck_order=DeckOrder.ORDERED)
        b_ord_2 = Board(deck_order=DeckOrder.ORDERED)
        self.assertIsNone(b_ord_1.deal_new_game(seed=123))
        self.assertIsNone(b_ord_2.deal_new_game(seed=999))
        self.assertEqual(b_ord_1.render_text(), b_ord_2.render_text())

        b_win = Board(draw_count=3, deck_order=DeckOrder.WINNABLE)
        resolved = b_win.deal_new_game(seed=5)
        self.assertIn(resolved, WINNABLE_SEEDS)

        # Ordered deals also replay identically via GUI Restart
        gui = SolitaireGUI()
        gui.board.set_deck_order(DeckOrder.ORDERED)
        gui.start_new_deal()
        gui.animations.update(2.0)
        ordered_layout = gui.board.render_text()
        sx, sy = gui.stock_pos
        self._click(gui, (sx + 20, sy + 20))
        gui.animations.update(1.0)
        self.assertNotEqual(gui.board.render_text(), ordered_layout)
        self.assertTrue(gui.restart_current_deal())
        gui.animations.update(2.0)
        self.assertEqual(gui.board.render_text(), ordered_layout)

    def test_settings_sanitization_and_corrupt_save_recovery(self) -> None:
        """Invalid settings sanitize safely and corrupt JSON returns None."""
        cfg = GameSettings.from_dict(
            {
                "draw_count": 99,
                "deck_order": "chaos",
                "animation_speed": "warp",
                "auto_complete_prompt": "yes",
                "palette_index": -4,
            }
        )
        self.assertEqual(cfg.draw_count, 1)
        self.assertEqual(cfg.deck_order, DeckOrder.RANDOM.value)
        self.assertEqual(cfg.animation_speed, "normal")
        self.assertTrue(cfg.auto_complete_prompt)
        self.assertEqual(cfg.palette_index, 0)

        scores: list[HighScoreEntry] = []
        scores, top_1 = update_high_scores(
            scores, 850, 140.0, 62, 1, "2026-12-19"
        )
        self.assertTrue(top_1)
        scores, top_2 = update_high_scores(
            scores, 1200, 95.0, 54, 3, "2026-12-19"
        )
        self.assertTrue(top_2)
        scores, top_3 = update_high_scores(
            scores, 900, 110.0, 60, 2, "2026-12-19"
        )
        self.assertFalse(top_3)
        self.assertEqual([s.score for s in scores], [1200, 900, 850])

        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "broken.json"
            bad_path.write_text("{not valid json", encoding="utf-8")
            mgr = PersistenceManager(bad_path)
            self.assertIsNone(mgr.load())

    def test_full_session_and_active_board_save_load_round_trip(self) -> None:
        """Saved mid-game session, undo history, and themes reload cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            save_file = Path(tmp) / "solitaire_save.json"

            gui1 = SolitaireGUI(save_path=save_file)
            gui1.board.set_draw_count(2)
            gui1.board.set_deck_order(DeckOrder.WINNABLE)
            gui1.theme.select_palette_index(3)
            gui1.settings.animation_speed = "fast"
            gui1.animations.speed_scale = gui1.settings.speed_scale
            gui1.start_new_deal(seed=WINNABLE_SEEDS[0])
            gui1.animations.update(2.0)

            # Draw from stock and tick timer so round is active on disk
            sx, sy = gui1.stock_pos
            self._click(gui1, (sx + 20, sy + 20))
            gui1.update(42.5)
            saved_board_txt = gui1.board.render_text()
            saved_moves = gui1.scorer.moves
            self.assertTrue(gui1.save_state())
            self.assertTrue(save_file.is_file())

            # Launch fresh GUI pointing at save_file -> restores everything
            gui2 = SolitaireGUI(save_path=save_file)
            self.assertTrue(gui2._restored_active_game)
            self.assertEqual(gui2.board.draw_count, 2)
            self.assertEqual(gui2.board.deck_order, DeckOrder.WINNABLE)
            self.assertEqual(gui2.theme.palette_index, 3)
            self.assertEqual(gui2.settings.animation_speed, "fast")
            self.assertEqual(gui2.board.render_text(), saved_board_txt)
            self.assertEqual(gui2.scorer.moves, saved_moves)
            self.assertAlmostEqual(gui2.timer.elapsed, 42.5, places=1)
            self.assertEqual(gui2.session.rounds_played, 1)

            # Undo on the reloaded board works and keeps object IDs synced
            self.assertTrue(gui2.undo_move())
            gui2.animations.update(1.0)
            self.assertEqual(len(gui2.board.waste), 0)

    def test_win_persists_high_score_and_survives_session_reset(self) -> None:
        """Winning records persistent high score and spawns confetti."""
        with tempfile.TemporaryDirectory() as tmp:
            save_file = Path(tmp) / "scores.json"
            gui = SolitaireGUI(save_path=save_file)
            for suit in Suit:
                limit = 12 if suit == Suit.SPADES else 13
                gui.board.foundations[suit] = [
                    Card(suit, Rank(r), face_up=True)
                    for r in range(1, limit + 1)
                ]
            gui.board.stock.clear()
            gui.board.waste.clear()
            for col in gui.board.tableau:
                col.clear()
            gui.board.tableau[0] = [
                Card(Suit.SPADES, Rank.KING, face_up=True)
            ]
            gui.scorer.base_score = 150
            gui.timer.start()
            gui.timer.elapsed = 60.0

            c0_x, c0_y = gui.tableau_positions(0)[0]
            self._click(gui, (c0_x + 15, c0_y + 15))
            gui.update(1.0)
            self.assertEqual(gui.game_result, "win")
            self.assertEqual(len(gui.high_scores), 1)
            self.assertEqual(gui.high_scores[0].score, 1600)
            self.assertGreater(len(gui.animations.particles), 0)
            gui.draw()

            # Resetting session clears session rounds but keeps high scores
            gui.session.reset_session()
            gui.save_state()
            reloaded = SolitaireGUI(save_path=save_file)
            self.assertEqual(reloaded.session.rounds_played, 0)
            self.assertEqual(len(reloaded.high_scores), 1)
            self.assertEqual(reloaded.high_scores[0].score, 1600)

    def test_settings_modal_visual_feedback_flips_popups_and_targets(
        self,
    ) -> None:
        """Settings modal, 3D flips, score popups, and drop targets render."""
        with tempfile.TemporaryDirectory() as tmp:
            save_file = Path(tmp) / "ui_cfg.json"
            gui = SolitaireGUI(save_path=save_file)
            gui.start_new_deal(seed=42)
            gui.animations.update(2.0)

            # Open Settings modal from dock button
            btns = gui._bottom_bar_rects()
            self._click(gui, btns["settings"].center)
            self.assertTrue(gui._show_settings_modal)
            gui.draw()

            _, options, save_btn, load_btn, close_btn = (
                gui._settings_dialog_rects()
            )
            self._click(gui, options["animation_speed"]["fast"].center)
            self.assertEqual(gui.settings.animation_speed, "fast")
            self.assertAlmostEqual(gui.animations.speed_scale, 0.48)

            self._click(gui, options["deck_order"]["winnable"].center)
            self.assertEqual(gui.board.deck_order, DeckOrder.WINNABLE)

            self._click(gui, save_btn.center)
            self.assertIsNotNone(gui._status_toast)
            gui.draw()

            self._click(gui, close_btn.center)
            self.assertFalse(gui._show_settings_modal)

            # Drag C1 [9♥] toward C5 [10♣] -> draws valid drop target glow,
            # then dropping flips hidden card in C1 (3D flip) & spawns +5 popup
            c1_x, c1_y = gui.tableau_positions(1)[-1]
            c5_x, c5_y = gui.tableau_positions(5)[-1]
            gui.handle_event(
                pygame.event.Event(
                    pygame.MOUSEBUTTONDOWN,
                    {"button": 1, "pos": (c1_x + 20, c1_y + 20)},
                )
            )
            gui.handle_event(
                pygame.event.Event(
                    pygame.MOUSEMOTION, {"pos": (c5_x + 20, c5_y + 20)}
                )
            )
            self.assertTrue(gui.dragging)
            gui.draw()
            gui.handle_event(
                pygame.event.Event(
                    pygame.MOUSEBUTTONUP,
                    {"button": 1, "pos": (c5_x + 20, c5_y + 20)},
                )
            )
            self.assertEqual(len(gui.animations.flips), 1)
            self.assertEqual(len(gui.animations.popups), 1)
            self.assertEqual(gui.animations.popups[0].text, "+5")
            gui.update(0.05)
            gui.draw()
            gui.update(1.0)
            self.assertEqual(len(gui.animations.flips), 0)
            self.assertEqual(len(gui.animations.popups), 0)

            # New Deal modal also allows picking DeckOrder directly
            gui.open_new_deal_dialog()
            nd_box, opt_rects, deal_btn, _ = gui._new_deal_dialog_rects()
            order_rects = gui._new_deal_deck_order_rects(nd_box)
            self._click(gui, opt_rects[3].center)
            self._click(gui, order_rects[DeckOrder.ORDERED].center)
            gui.draw()
            self._click(gui, deal_btn.center)
            self.assertEqual(gui.board.draw_count, 3)
            self.assertEqual(gui.board.deck_order, DeckOrder.ORDERED)

    def test_multi_session_manager_save_load_update_and_delete(self) -> None:
        """Users can save multiple named sessions, load any, and delete."""
        with tempfile.TemporaryDirectory() as tmp:
            save_file = Path(tmp) / "multi_sessions.json"
            gui = SolitaireGUI(save_path=save_file)

            # Session A: Draw 1, seed 42, draw once from stock
            gui.board.set_draw_count(1)
            gui.start_new_deal(seed=42)
            gui.animations.update(2.0)
            sx, sy = gui.stock_pos
            self._click(gui, (sx + 20, sy + 20))
            gui.update(18.0)
            board_a_text = gui.board.render_text()

            # Open Saved Sessions Manager via [L], type custom name, Save New
            gui.handle_event(
                pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_l})
            )
            self.assertTrue(gui._show_saves_modal)
            rects = gui._saves_dialog_rects()
            self._click(gui, rects.name_input.center)
            gui.handle_event(
                pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_DELETE})
            )
            for ch in "Draw1 Run":
                gui.handle_event(
                    pygame.event.Event(
                        pygame.KEYDOWN,
                        {"key": pygame.K_a, "unicode": ch},
                    )
                )
            self._click(gui, rects.create_btn.center)
            self.assertEqual(len(gui.saved_sessions), 1)
            self.assertEqual(gui.saved_sessions[0].name, "Draw1 Run")
            slot_a_id = gui.saved_sessions[0].slot_id
            self._click(gui, rects.close_btn.center)
            self.assertFalse(gui._show_saves_modal)

            # Session B: switch to Draw 3, seed 99, draw 3 cards from stock
            gui.board.set_draw_count(3)
            gui.start_new_deal(seed=99)
            gui.animations.update(2.0)
            self._click(gui, (sx + 20, sy + 20))
            gui.update(35.0)
            board_b_text = gui.board.render_text()
            self.assertNotEqual(board_a_text, board_b_text)

            # Save Session B from Settings -> Save New, then open Sessions (2)
            gui.open_settings_modal()
            _, _, save_btn, load_btn, _ = gui._settings_dialog_rects()
            self._click(gui, save_btn.center)
            self.assertEqual(len(gui.saved_sessions), 2)
            slot_b_id = gui.saved_sessions[0].slot_id
            self._click(gui, load_btn.center)
            self.assertTrue(gui._show_saves_modal)
            gui.draw()

            # Load older Session A (row index 1) -> restores Draw 1 & board A!
            rects = gui._saves_dialog_rects()
            self._click(gui, rects.load_btns[1].center)
            self.assertFalse(gui._show_saves_modal)
            self.assertEqual(gui.board.draw_count, 1)
            self.assertEqual(gui.board.render_text(), board_a_text)
            self.assertEqual(gui.active_slot_id, slot_a_id)

            # Draw one more card on Session A and Update Session A in-place
            self._click(gui, (sx + 20, sy + 20))
            gui.animations.update(1.0)
            updated_a_text = gui.board.render_text()
            gui.open_saves_modal()
            rects = gui._saves_dialog_rects()
            a_row = next(
                i
                for i, idx in enumerate(rects.slot_indices)
                if gui.saved_sessions[idx].slot_id == slot_a_id
            )
            self._click(gui, rects.update_btns[a_row].center)
            self.assertEqual(gui.saved_sessions[0].slot_id, slot_a_id)

            # Add 4 extra slots to exercise pagination (6 total -> 2 pages),
            # then delete Session B from page 1 and verify disk persistence
            for extra in range(4):
                gui.create_saved_session(f"Extra {extra}")
            rects = gui._saves_dialog_rects()
            self.assertEqual(rects.page_count, 2)
            assert rects.next_btn is not None
            self._click(gui, rects.next_btn.center)
            gui.draw()
            p2 = gui._saves_dialog_rects()
            self.assertEqual(p2.page, 1)
            b_row = next(
                i
                for i, idx in enumerate(p2.slot_indices)
                if gui.saved_sessions[idx].slot_id == slot_b_id
            )
            self._click(gui, p2.delete_btns[b_row].center)
            self.assertNotIn(
                slot_b_id, [s.slot_id for s in gui.saved_sessions]
            )

            # Fresh GUI instance loads all remaining 5 slots from disk
            reloaded = SolitaireGUI(save_path=save_file)
            self.assertEqual(len(reloaded.saved_sessions), 5)
            self.assertTrue(reloaded.load_session_slot(slot_a_id))
            self.assertEqual(reloaded.board.render_text(), updated_a_text)


if __name__ == "__main__":
    demo_board = Board()
    demo_board.deal_new_game(seed=42)
    print("=== Sample Solitaire Deal (seed=42) ===")
    print(demo_board.render_text())
    print("\n=== Running Unit Tests ===", flush=True)
    unittest.main(verbosity=2)
