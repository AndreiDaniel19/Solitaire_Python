"""Interactive Pygame board view with click auto-move and drag-and-drop."""

from dataclasses import dataclass
import math

import pygame

from animation import AnimationManager
from board import (
    TABLEAU_COLUMNS,
    VALID_DRAW_COUNTS,
    Board,
    MoveKind,
    MoveRecord,
)
from card import Card, Suit
from card_renderer import CardRenderer
from rules import is_valid_tableau_sequence
from scoring import GameSession, GameTimer, ScoreTracker
from theme import (
    CARD_HEIGHT,
    CARD_RADIUS,
    CARD_WIDTH,
    FACE_DOWN_OFFSET,
    FACE_UP_OFFSET,
    FPS,
    MAX_COL_GAP,
    MIN_COL_GAP,
    MIN_FACE_DOWN_OFFSET,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    ThemeManager,
)

DRAG_THRESHOLD = 6
AUTO_COMPLETE_INTERVAL = 0.065
AUTO_COMPLETE_FLIGHT = 0.30
AUTO_COMPLETE_ARC = 28.0
FOUNDATION_PULSE_TIME = 0.22
TOP_BAR_HEIGHT = 42
BOTTOM_BAR_HEIGHT = 48
UNDO_REDO_DURATION = 0.16
WASTE_FAN_OFFSET = 36
STOCK_DRAW_STAGGER = 0.035


@dataclass(frozen=True)
class _UiState:
    """Snapshot of GUI-level cycle and dialog flags before a move."""

    unseen_stock_cards: int
    stock_exhausted: bool
    auto_complete_dismissed: bool


@dataclass
class Selection:
    """Represents a hovered, clicked, or dragged card/stack on the board."""

    zone: str
    cards: list[Card]
    rect: pygame.Rect
    origin_positions: list[tuple[int, int]]
    col_index: int = -1
    card_index: int = -1
    suit: Suit | None = None


class SolitaireGUI:
    """Main Pygame window handling rendering, moves, and end-of-game UI."""

    def __init__(self, board: Board | None = None) -> None:
        pygame.init()
        pygame.display.set_caption("Solitaire")
        self.win_width: int = WINDOW_WIDTH
        self.win_height: int = WINDOW_HEIGHT
        self.screen = pygame.display.set_mode(
            (self.win_width, self.win_height),
            pygame.RESIZABLE,
        )
        self.clock = pygame.time.Clock()

        self.board = board if board is not None else Board()
        self.theme = ThemeManager()
        self.renderer = CardRenderer(self.theme)
        self.animations = AnimationManager()

        self._hud_font = pygame.font.SysFont("segoeui", 14)
        self._hud_label_font = pygame.font.SysFont("segoeui", 11, bold=True)
        self._hud_value_font = pygame.font.SysFont("segoeui", 16, bold=True)
        self._banner_title_font = pygame.font.SysFont("georgia", 30, bold=True)
        self._banner_sub_font = pygame.font.SysFont("segoeui", 16)
        self._popup_title_font = pygame.font.SysFont("georgia", 25, bold=True)
        self._button_font = pygame.font.SysFont("segoeui", 15, bold=True)

        self.hovered: Selection | None = None
        self.selected: Selection | None = None
        self._pointer_down: bool = False
        self.dragging: bool = False
        self.mouse_down_pos: tuple[int, int] = (0, 0)
        self.drag_offset: tuple[int, int] = (0, 0)
        self.mouse_pos: tuple[int, int] = (0, 0)
        self.game_result: str | None = None
        self.show_auto_complete_prompt: bool = False
        self.auto_complete_dismissed: bool = False
        self.auto_completing: bool = False
        self._auto_complete_timer: float = 0.0
        self._foundation_pulses: dict[Suit, float] = {
            suit: 0.0 for suit in Suit
        }
        self._unseen_stock_cards: int = 0
        self._stock_exhausted: bool = False
        self._ui_undo_stack: list[_UiState] = []
        self._ui_redo_stack: list[_UiState] = []
        self._loss_suppressed: bool = False
        self._pressed_ui_btn: str | None = None
        self._pending_draw_count: int | None = None
        self._show_session_modal: bool = False
        self.timer = GameTimer()
        self.scorer = ScoreTracker()
        self.session = GameSession(self.timer, self.scorer)
        self.session.current_draw_count = self.board.draw_count
        self._initial_board_snapshot: Board | None = (
            self.board._clone() if self._has_dealt_cards() else None
        )
        self._reset_stock_cycle()
        self._refresh_game_result()

    def _grid_metrics(self) -> tuple[int, float]:
        """Return (left_margin, col_gap) safely inside all table frames."""
        side_pad = max(76, int(round(self.win_width * 0.105)))
        usable_w = max(
            7 * CARD_WIDTH + 6 * MIN_COL_GAP,
            self.win_width - 2 * side_pad,
        )
        raw_gap = (usable_w - 7 * CARD_WIDTH) / 6.0
        col_gap = min(max(raw_gap, float(MIN_COL_GAP)), float(MAX_COL_GAP))
        total_w = int(round(7 * CARD_WIDTH + 6 * col_gap))
        left_margin = max(24, (self.win_width - total_w) // 2)
        return (left_margin, col_gap)

    def col_x(self, col_index: int) -> int:
        """Return the screen x-coordinate for grid column col_index (0..6)."""
        left_margin, col_gap = self._grid_metrics()
        return int(round(left_margin + col_index * (CARD_WIDTH + col_gap)))

    @property
    def top_margin(self) -> int:
        """Return vertical top margin clear of wood rails and gold trims."""
        return max(74, int(round(self.win_height * 0.122)))

    @property
    def tableau_top(self) -> int:
        """Return vertical y-coordinate where the seven tableau piles start."""
        row_gap = max(26, int(round(self.win_height * 0.042)))
        return self.top_margin + CARD_HEIGHT + row_gap

    @property
    def stock_pos(self) -> tuple[int, int]:
        """Return the top-left screen position of the stock pile."""
        return (self.col_x(0), self.top_margin)

    @property
    def waste_pos(self) -> tuple[int, int]:
        """Return the base top-left screen position of the waste slot."""
        return (self.col_x(1), self.top_margin)

    def waste_fan_positions(self) -> list[tuple[int, int]]:
        """Return screen positions for visible fanned waste cards."""
        if not self.board.waste:
            return []
        wx, wy = self.waste_pos
        fan_count = min(len(self.board.waste), self.board.draw_count)
        return [
            (wx + idx * WASTE_FAN_OFFSET, wy) for idx in range(fan_count)
        ]

    @property
    def waste_top_pos(self) -> tuple[int, int]:
        """Return screen position of the playable topmost waste card."""
        positions = self.waste_fan_positions()
        return positions[-1] if positions else self.waste_pos

    def foundation_pos(self, suit: Suit) -> tuple[int, int]:
        """Return the top-left screen position for suit's foundation slot."""
        suit_index = list(Suit).index(suit)
        return (self.col_x(3 + suit_index), self.top_margin)

    def tableau_positions(self, col_index: int) -> list[tuple[int, int]]:
        """Compute vertical card positions for tableau column col_index."""
        column = self.board.tableau[col_index]
        if not column:
            return []

        x = self.col_x(col_index)
        tab_top = self.tableau_top
        upper = column[:-1]
        down_count = sum(1 for card in upper if not card.face_up)
        up_count = len(upper) - down_count

        bottom_reserve = max(
            BOTTOM_BAR_HEIGHT + 18,
            int(round(self.win_height * 0.095)),
        )
        max_span = max(
            80,
            self.win_height - tab_top - CARD_HEIGHT - bottom_reserve,
        )
        down_step = float(FACE_DOWN_OFFSET)
        up_step = float(FACE_UP_OFFSET)

        needed = down_count * down_step + up_count * up_step
        if needed > max_span and down_count > 0:
            target_down = (max_span - up_count * up_step) / down_count
            down_step = max(float(MIN_FACE_DOWN_OFFSET), target_down)
            needed = down_count * down_step + up_count * up_step

        if needed > max_span and needed > 0:
            scale = max_span / needed
            down_step *= scale
            up_step *= scale

        positions: list[tuple[int, int]] = [(x, tab_top)]
        current_y = float(tab_top)
        for card in upper:
            current_y += up_step if card.face_up else down_step
            positions.append((x, int(round(current_y))))
        return positions

    def start_new_deal(self, seed: int | None = None) -> None:
        """Deal a fresh game and animate cards flying from stock to tableau."""
        self.animations.clear()
        self.selected = None
        self.hovered = None
        self._pointer_down = False
        self.dragging = False
        self.game_result = None
        self.show_auto_complete_prompt = False
        self.auto_complete_dismissed = False
        self.auto_completing = False
        self._auto_complete_timer = 0.0
        self._ui_undo_stack.clear()
        self._ui_redo_stack.clear()
        self._loss_suppressed = False
        self._pressed_ui_btn = None
        self._pending_draw_count = None
        self._show_session_modal = False
        self._initial_board_snapshot = None
        resolved_seed = self.session.begin_round(
            seed=seed,
            draw_count=self.board.draw_count,
        )
        for suit in Suit:
            self._foundation_pulses[suit] = 0.0
        self.board.deal_new_game(seed=resolved_seed)
        self._reset_stock_cycle()
        self._refresh_game_result()

        origin = self.stock_pos
        order = 0
        for row in range(TABLEAU_COLUMNS):
            for col in range(row, TABLEAU_COLUMNS):
                positions = self.tableau_positions(col)
                card = self.board.tableau[col][row]
                self.animations.schedule(
                    card=card,
                    start_pos=origin,
                    end_pos=positions[row],
                    duration=0.22,
                    delay=order * 0.016,
                )
                order += 1

    def restart_current_deal(self) -> bool:
        """Replay the exact same card layout from scratch in this session."""
        if self.auto_completing or not self._has_dealt_cards():
            return False
        if self.session.current_seed is not None:
            self.start_new_deal(seed=self.session.current_seed)
            return True
        if self._initial_board_snapshot is not None:
            self.animations.clear()
            self.selected = None
            self.hovered = None
            self._pointer_down = False
            self.dragging = False
            self.game_result = None
            self.show_auto_complete_prompt = False
            self.auto_complete_dismissed = False
            self._ui_undo_stack.clear()
            self._ui_redo_stack.clear()
            self._loss_suppressed = False
            self._pressed_ui_btn = None
            self._pending_draw_count = None
            self._show_session_modal = False
            self.session.begin_round(draw_count=self.board.draw_count)
            self.session.current_seed = None
            restored = self._initial_board_snapshot._clone()
            self.board.reset()
            self.board.stock = restored.stock
            self.board.waste = restored.waste
            self.board.foundations = restored.foundations
            self.board.tableau = restored.tableau
            self._reset_stock_cycle()
            self._refresh_game_result()
            return True
        return False

    def _reset_stock_cycle(self) -> None:
        """Reset unseen stock/waste budget after a productive board move."""
        stock_len = len(self.board.stock)
        waste_len = len(self.board.waste)
        draw_n = self.board.draw_count
        if waste_len == 0:
            self._unseen_stock_cards = stock_len
        elif waste_len % draw_n != 0:
            self._unseen_stock_cards = 2 * stock_len + waste_len
        else:
            self._unseen_stock_cards = stock_len + max(0, waste_len - draw_n)
        self._stock_exhausted = False

    def _refresh_game_result(self) -> None:
        """Update win/loss status after board state changes."""
        if self.board.is_won():
            self.game_result = "win"
            self.show_auto_complete_prompt = False
            self.timer.stop()
            self.session.record_win()
        elif (
            not self._loss_suppressed
            and self.board.is_lost()
            and (not self.board.can_draw_stock() or self._stock_exhausted)
        ):
            self.game_result = "loss"
            self.show_auto_complete_prompt = False
            self.timer.stop()
        else:
            self.game_result = None
            if not self.auto_completing and self.timer.finished:
                self.timer.reopen()
            self._sync_auto_complete_prompt()

    @property
    def can_undo_ui(self) -> bool:
        """Return True when the Undo button is currently actionable."""
        return (
            not self.auto_completing
            and self.game_result != "win"
            and self.board.can_undo()
        )

    @property
    def can_redo_ui(self) -> bool:
        """Return True when the Redo button is currently actionable."""
        return (
            not self.auto_completing
            and self.game_result is None
            and not self.show_auto_complete_prompt
            and self._pending_draw_count is None
            and not self._show_session_modal
            and self.board.can_redo()
        )

    def _has_dealt_cards(self) -> bool:
        """Return True if any pile on the board currently holds cards."""
        return bool(
            self.board.stock
            or self.board.waste
            or any(self.board.tableau)
            or any(self.board.foundations.values())
        )

    def open_new_deal_dialog(self) -> None:
        """Open the New Deal modal allowing draw-count selection (1, 2, 3)."""
        if self.auto_completing:
            return
        self._pointer_down = False
        self.dragging = False
        self.selected = None
        self.hovered = None
        self._pressed_ui_btn = None
        self._show_session_modal = False
        self._pending_draw_count = self.board.draw_count

    def confirm_new_deal_dialog(self) -> None:
        """Apply chosen draw count from New Deal modal and deal cards."""
        if self._pending_draw_count is None:
            return
        chosen = self._pending_draw_count
        self._pending_draw_count = None
        self.board.set_draw_count(chosen)
        self.start_new_deal()

    def _capture_ui_state(self) -> _UiState:
        """Capture current GUI cycle and prompt flags before a move."""
        return _UiState(
            unseen_stock_cards=self._unseen_stock_cards,
            stock_exhausted=self._stock_exhausted,
            auto_complete_dismissed=self.auto_complete_dismissed,
        )

    def _apply_ui_state(self, state: _UiState) -> None:
        """Restore GUI cycle and prompt flags from a saved snapshot."""
        self._unseen_stock_cards = state.unseen_stock_cards
        self._stock_exhausted = state.stock_exhausted
        self.auto_complete_dismissed = state.auto_complete_dismissed

    def _record_target_positions(
        self,
        record: MoveRecord,
    ) -> list[tuple[int, int]]:
        """Return screen positions of record's cards while applied."""
        kind = record.kind
        if kind == MoveKind.STOCK_DRAW:
            count = len(record.cards)
            fan = self.waste_fan_positions()
            return (
                fan[-count:]
                if len(fan) >= count
                else [self.waste_pos for _ in record.cards]
            )
        if kind == MoveKind.STOCK_RECYCLE:
            return [self.stock_pos]
        if (
            kind in (
                MoveKind.WASTE_TO_FOUNDATION,
                MoveKind.TABLEAU_TO_FOUNDATION,
            )
            and record.target_suit is not None
        ):
            return [self.foundation_pos(record.target_suit)]
        if kind in (
            MoveKind.WASTE_TO_TABLEAU,
            MoveKind.FOUNDATION_TO_TABLEAU,
        ):
            return [self.tableau_positions(record.target_col)[-1]]
        if kind == MoveKind.TABLEAU_TO_TABLEAU:
            count = len(record.cards)
            return self.tableau_positions(record.target_col)[-count:]
        return []

    def _record_source_positions(
        self,
        record: MoveRecord,
    ) -> list[tuple[int, int]]:
        """Return screen positions of record's cards while unapplied."""
        kind = record.kind
        if kind == MoveKind.STOCK_DRAW:
            return [self.stock_pos for _ in record.cards]
        if kind in (
            MoveKind.STOCK_RECYCLE,
            MoveKind.WASTE_TO_FOUNDATION,
            MoveKind.WASTE_TO_TABLEAU,
        ):
            return [self.waste_top_pos]
        if kind == MoveKind.TABLEAU_TO_FOUNDATION:
            return [self.tableau_positions(record.source_col)[-1]]
        if kind == MoveKind.TABLEAU_TO_TABLEAU:
            count = len(record.cards)
            return self.tableau_positions(record.source_col)[-count:]
        if (
            kind == MoveKind.FOUNDATION_TO_TABLEAU
            and record.source_suit is not None
        ):
            return [self.foundation_pos(record.source_suit)]
        return []

    def undo_move(self) -> bool:
        """Revert the last move with reverse card flight animation."""
        if not self.can_undo_ui:
            return False

        was_loss = self.game_result == "loss"
        self.animations.clear()
        self._pointer_down = False
        self.dragging = False
        self.selected = None
        self.hovered = None
        self.show_auto_complete_prompt = False
        self._pending_draw_count = None

        record = self.board.undo_stack[-1]
        starts = self._record_target_positions(record)

        self._stock_exhausted = False
        redo_ui = self._capture_ui_state()
        undone = self.board.undo()
        if undone is not None:
            self.scorer.record_undo(undone)

        if self._ui_undo_stack:
            prev_ui = self._ui_undo_stack.pop()
            self._ui_redo_stack.append(redo_ui)
            self._apply_ui_state(prev_ui)
        else:
            self._reset_stock_cycle()

        if was_loss or self._loss_suppressed:
            self._loss_suppressed = True

        ends = self._record_source_positions(record)
        if record.kind == MoveKind.STOCK_RECYCLE:
            if self.board.waste and starts and ends:
                self.animations.schedule(
                    self.board.waste[-1],
                    starts[0],
                    ends[0],
                    duration=UNDO_REDO_DURATION,
                )
        elif record.kind == MoveKind.STOCK_DRAW:
            for card, start, end in zip(record.cards, starts, ends):
                self.animations.schedule(
                    card, start, end, duration=UNDO_REDO_DURATION
                )
        else:
            for card, start, end in zip(record.cards, starts, ends):
                self.animations.schedule(
                    card, start, end, duration=UNDO_REDO_DURATION
                )

        self._refresh_game_result()
        return True

    def redo_move(self) -> bool:
        """Reapply the most recently undone move with forward animation."""
        if not self.can_redo_ui:
            return False

        self.animations.clear()
        self._pointer_down = False
        self.dragging = False
        self.selected = None
        self.hovered = None
        self._loss_suppressed = False

        record = self.board.redo_stack[-1]
        starts = self._record_source_positions(record)

        undo_ui = self._capture_ui_state()
        redone = self.board.redo()
        if redone is not None:
            self.scorer.record_redo(redone, self.board.draw_count)
            self.session.mark_move_made()
            self.timer.start()

        if self._ui_redo_stack:
            next_ui = self._ui_redo_stack.pop()
            self._ui_undo_stack.append(undo_ui)
            self._apply_ui_state(next_ui)
        else:
            self._reset_stock_cycle()

        ends = self._record_target_positions(record)
        if record.kind == MoveKind.STOCK_RECYCLE:
            if self.board.stock and starts and ends:
                self.animations.schedule(
                    self.board.stock[-1],
                    starts[0],
                    ends[0],
                    duration=UNDO_REDO_DURATION,
                )
        elif record.kind == MoveKind.STOCK_DRAW:
            for idx, (card, start, end) in enumerate(
                zip(record.cards, starts, ends)
            ):
                self.animations.schedule(
                    card,
                    start,
                    end,
                    duration=UNDO_REDO_DURATION,
                    delay=idx * STOCK_DRAW_STAGGER,
                )
        else:
            for card, start, end in zip(record.cards, starts, ends):
                self.animations.schedule(
                    card, start, end, duration=UNDO_REDO_DURATION
                )

        self._refresh_game_result()
        return True

    def _bottom_bar_rects(self) -> dict[str, pygame.Rect]:
        """Return screen rectangles for the bottom bar mouse buttons."""
        btn_h = 32
        btn_y = (
            self.win_height
            - BOTTOM_BAR_HEIGHT
            + (BOTTOM_BAR_HEIGHT - btn_h) // 2
        )
        start_x = self.col_x(0)
        undo_rect = pygame.Rect(start_x, btn_y, 98, btn_h)
        redo_rect = pygame.Rect(undo_rect.right + 10, btn_y, 98, btn_h)
        restart_rect = pygame.Rect(redo_rect.right + 12, btn_y, 102, btn_h)
        deal_rect = pygame.Rect(restart_rect.right + 10, btn_y, 110, btn_h)
        return {
            "undo": undo_rect,
            "redo": redo_rect,
            "restart": restart_rect,
            "new_deal": deal_rect,
        }

    def _top_bar_pill_rects(self) -> list[pygame.Rect]:
        """Return the 5 centered top status bar pill rectangles."""
        pill_w = 162
        pill_h = 30
        gap = 14
        count = 5
        total_w = count * pill_w + (count - 1) * gap
        start_x = (self.win_width - total_w) // 2
        pill_y = (TOP_BAR_HEIGHT - pill_h) // 2
        return [
            pygame.Rect(start_x + idx * (pill_w + gap), pill_y, pill_w, pill_h)
            for idx in range(count)
        ]

    def _session_pill_rect(self) -> pygame.Rect:
        """Return the clickable SESSION capsule rectangle in the top bar."""
        return self._top_bar_pill_rects()[-1]

    def _session_dialog_rects(
        self,
    ) -> tuple[pygame.Rect, pygame.Rect, pygame.Rect]:
        """Return (dialog_box, reset_btn, close_btn) for Session modal."""
        box = pygame.Rect(0, 0, 492, 296)
        box.center = (self.win_width // 2, self.win_height // 2)
        reset_btn = pygame.Rect(0, 0, 168, 40)
        close_btn = pygame.Rect(0, 0, 152, 40)
        gap = 18
        total_w = reset_btn.width + gap + close_btn.width
        start_x = box.centerx - total_w // 2
        btn_y = box.bottom - 56
        reset_btn.topleft = (start_x, btn_y)
        close_btn.topleft = (reset_btn.right + gap, btn_y)
        return (box, reset_btn, close_btn)

    def _new_deal_dialog_rects(
        self,
    ) -> tuple[
        pygame.Rect,
        dict[int, pygame.Rect],
        pygame.Rect,
        pygame.Rect | None,
    ]:
        """Return (box, draw_option_rects, deal_btn, cancel_btn) rects."""
        box = pygame.Rect(0, 0, 488, 224)
        box.center = (self.win_width // 2, self.win_height // 2)

        opt_w = 108
        opt_h = 34
        opt_gap = 14
        total_opt_w = len(VALID_DRAW_COUNTS) * opt_w + (
            len(VALID_DRAW_COUNTS) - 1
        ) * opt_gap
        opt_start_x = box.centerx - total_opt_w // 2
        opt_y = box.top + 104
        option_rects: dict[int, pygame.Rect] = {}
        for idx, count in enumerate(VALID_DRAW_COUNTS):
            option_rects[count] = pygame.Rect(
                opt_start_x + idx * (opt_w + opt_gap),
                opt_y,
                opt_w,
                opt_h,
            )

        btn_y = box.bottom - 58
        if not self._has_dealt_cards():
            deal_btn = pygame.Rect(0, 0, 196, 40)
            deal_btn.topleft = (box.centerx - deal_btn.width // 2, btn_y)
            return (box, option_rects, deal_btn, None)

        deal_btn = pygame.Rect(0, 0, 176, 40)
        cancel_btn = pygame.Rect(0, 0, 152, 40)
        gap = 18
        total_btn_w = deal_btn.width + gap + cancel_btn.width
        btn_x = box.centerx - total_btn_w // 2
        deal_btn.topleft = (btn_x, btn_y)
        cancel_btn.topleft = (deal_btn.right + gap, btn_y)
        return (box, option_rects, deal_btn, cancel_btn)

    def _end_dialog_rects(
        self,
    ) -> tuple[pygame.Rect, pygame.Rect | None, pygame.Rect]:
        """Return (dialog_box, undo_button_or_none, new_deal_button) rects."""
        is_win = self.game_result == "win"
        box = pygame.Rect(0, 0, 496 if is_win else 520, 268 if is_win else 234)
        box.center = (self.win_width // 2, self.win_height // 2)
        btn_y = box.bottom - 58
        if is_win:
            restart_w = 164
            deal_w = 176
            gap = 16
            start_x = box.centerx - (restart_w + gap + deal_w) // 2
            deal_btn = pygame.Rect(
                start_x + restart_w + gap, btn_y, deal_w, 42
            )
            return (box, None, deal_btn)

        btn_w = 144
        gap = 14
        total_w = 3 * btn_w + 2 * gap
        start_x = box.centerx - total_w // 2
        undo_btn = pygame.Rect(start_x, btn_y, btn_w, 42)
        deal_btn = pygame.Rect(start_x + 2 * (btn_w + gap), btn_y, btn_w, 42)
        return (box, undo_btn, deal_btn)

    def _end_dialog_restart_rect(self) -> pygame.Rect:
        """Return the Restart Deal button rectangle on the end-game modal."""
        box, undo_btn, deal_btn = self._end_dialog_rects()
        btn_y = box.bottom - 58
        if undo_btn is None:
            return pygame.Rect(deal_btn.left - 16 - 164, btn_y, 164, 42)
        return pygame.Rect(undo_btn.right + 14, btn_y, 144, 42)

    def _sync_auto_complete_prompt(self) -> None:
        """Open auto-complete dialog once animations settle if eligible."""
        if (
            self.game_result is None
            and not self.auto_completing
            and not self.auto_complete_dismissed
            and not self.animations.is_animating
            and self.board.can_auto_complete()
        ):
            if not self.show_auto_complete_prompt:
                self.show_auto_complete_prompt = True
                self.hovered = None

    def _auto_complete_dialog_rects(
        self,
    ) -> tuple[pygame.Rect, pygame.Rect, pygame.Rect]:
        """Return (dialog_box, confirm_button, manual_button) screen rects."""
        box = pygame.Rect(0, 0, 476, 188)
        box.center = (self.win_width // 2, self.win_height // 2)
        confirm_btn = pygame.Rect(0, 0, 208, 42)
        manual_btn = pygame.Rect(0, 0, 172, 42)
        gap = 18
        total_w = confirm_btn.width + gap + manual_btn.width
        start_x = box.centerx - total_w // 2
        btn_y = box.bottom - 62
        confirm_btn.topleft = (start_x, btn_y)
        manual_btn.topleft = (confirm_btn.right + gap, btn_y)
        return (box, confirm_btn, manual_btn)

    def _pulse_foundation(self, suit: Suit) -> None:
        """Trigger a brief golden glow on suit's foundation pile."""
        self._foundation_pulses[suit] = FOUNDATION_PULSE_TIME

    def start_auto_complete(self) -> bool:
        """Begin cascading all remaining revealed cards to foundations."""
        if not self.board.can_auto_complete() or self.auto_completing:
            return False
        self.show_auto_complete_prompt = False
        self.hovered = None
        self.selected = None
        self._pointer_down = False
        self.dragging = False
        self.auto_completing = True
        self._auto_complete_timer = 0.0
        self.timer.stop()
        self._step_auto_complete()
        return True

    def _step_auto_complete(self) -> None:
        """Launch the next lowest-rank card toward its foundation pile."""
        prev_depth = len(self.board.undo_stack)
        source = self.board.next_auto_complete_source()
        if source is not None:
            zone, col_idx = source
            if zone == "waste":
                card = self.board.waste[-1]
                start_pos = self.waste_top_pos
                moved = self.board.move_waste_to_foundation()
            else:
                card = self.board.tableau[col_idx][-1]
                start_pos = self.tableau_positions(col_idx)[-1]
                moved = self.board.move_tableau_to_foundation(col_idx)
        else:
            stock_ids = {id(c) for c in self.board.stock}
            max_steps = 2 * (len(self.board.stock) + len(self.board.waste)) + 4
            steps = 0
            while (
                not self.board.can_move_waste_to_foundation()
                and self.board.can_draw_stock()
                and steps < max_steps
            ):
                self.board.draw_from_stock()
                steps += 1

            if not self.board.can_move_waste_to_foundation():
                self.auto_completing = False
                self._refresh_game_result()
                return

            card = self.board.waste[-1]
            start_pos = (
                self.stock_pos
                if id(card) in stock_ids
                else self.waste_top_pos
            )
            moved = self.board.move_waste_to_foundation()

        new_records = self.board.undo_stack[prev_depth:]
        if new_records:
            self.session.mark_move_made()
        for rec in new_records:
            self.scorer.record_move(rec, self.board.draw_count)

        if not moved:
            self.auto_completing = False
            self._refresh_game_result()
            return

        suit = card.suit
        end_pos = self.foundation_pos(suit)
        self.animations.schedule(
            card=card,
            start_pos=start_pos,
            end_pos=end_pos,
            duration=AUTO_COMPLETE_FLIGHT,
            arc_height=AUTO_COMPLETE_ARC,
            on_complete=lambda s=suit: self._pulse_foundation(s),
        )

        if self.board.is_won():
            self.auto_completing = False
            self._refresh_game_result()
        else:
            self._auto_complete_timer += AUTO_COMPLETE_INTERVAL

    def update(self, dt: float) -> None:
        """Advance card animations, timer, glows, and auto-complete."""
        self.animations.update(dt)
        for suit in Suit:
            if self._foundation_pulses[suit] > 0.0:
                self._foundation_pulses[suit] = max(
                    0.0, self._foundation_pulses[suit] - dt
                )

        if self.auto_completing:
            self._auto_complete_timer -= dt
            while self.auto_completing and self._auto_complete_timer <= 0.0:
                self._step_auto_complete()

        self._sync_auto_complete_prompt()
        modal_paused = (
            self._pending_draw_count is not None
            or self._show_session_modal
            or self.show_auto_complete_prompt
            or self.auto_completing
            or self.game_result is not None
        )
        if modal_paused:
            self.timer.pause()
        else:
            self.timer.resume()
        self.timer.tick(dt)

    def hit_test(self, pos: tuple[int, int]) -> Selection | None:
        """Identify the topmost selectable card, stack, or stock at pos."""
        if (
            pos[1] < TOP_BAR_HEIGHT
            or pos[1] >= self.win_height - BOTTOM_BAR_HEIGHT
        ):
            return None

        for col_idx in range(TABLEAU_COLUMNS):
            column = self.board.tableau[col_idx]
            positions = self.tableau_positions(col_idx)
            for card_idx in range(len(column) - 1, -1, -1):
                cx, cy = positions[card_idx]
                if card_idx == len(column) - 1:
                    hit_h = CARD_HEIGHT
                else:
                    hit_h = positions[card_idx + 1][1] - cy
                card_rect = pygame.Rect(cx, cy, CARD_WIDTH, hit_h)
                if card_rect.collidepoint(pos):
                    sub_stack = list(column[card_idx:])
                    if not is_valid_tableau_sequence(sub_stack):
                        return None
                    last_y = positions[-1][1]
                    stack_rect = pygame.Rect(
                        cx, cy, CARD_WIDTH, (last_y - cy) + CARD_HEIGHT
                    )
                    return Selection(
                        zone="tableau",
                        cards=sub_stack,
                        rect=stack_rect,
                        origin_positions=positions[card_idx:],
                        col_index=col_idx,
                        card_index=card_idx,
                    )

        wx, wy = self.waste_top_pos
        waste_rect = pygame.Rect(wx, wy, CARD_WIDTH, CARD_HEIGHT)
        if self.board.waste and waste_rect.collidepoint(pos):
            return Selection(
                zone="waste",
                cards=[self.board.waste[-1]],
                rect=waste_rect,
                origin_positions=[(wx, wy)],
            )

        for suit in Suit:
            fx, fy = self.foundation_pos(suit)
            f_rect = pygame.Rect(fx, fy, CARD_WIDTH, CARD_HEIGHT)
            pile = self.board.foundations[suit]
            if pile and f_rect.collidepoint(pos):
                return Selection(
                    zone="foundation",
                    cards=[pile[-1]],
                    rect=f_rect,
                    origin_positions=[(fx, fy)],
                    suit=suit,
                )

        sx, sy = self.stock_pos
        stock_rect = pygame.Rect(sx, sy, CARD_WIDTH, CARD_HEIGHT)
        if self.board.can_draw_stock() and stock_rect.collidepoint(pos):
            return Selection(
                zone="stock",
                cards=[],
                rect=stock_rect,
                origin_positions=[(sx, sy)],
            )

        return None

    def handle_event(self, event: pygame.event.Event) -> bool:
        """Process a Pygame event. Return False if window should quit."""
        if event.type == pygame.QUIT:
            return False

        if event.type == pygame.VIDEORESIZE:
            self.win_width = max(MIN_WINDOW_WIDTH, event.w)
            self.win_height = max(MIN_WINDOW_HEIGHT, event.h)
            self.screen = pygame.display.set_mode(
                (self.win_width, self.win_height),
                pygame.RESIZABLE,
            )
            self.renderer.invalidate_background()
            return True

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self._show_session_modal:
                    self._show_session_modal = False
                    return True
                return False
            if event.key == pygame.K_n:
                if not self.auto_completing:
                    self.open_new_deal_dialog()
            elif event.key == pygame.K_r:
                if (
                    not self.auto_completing
                    and self._pending_draw_count is None
                    and not self._show_session_modal
                ):
                    self.restart_current_deal()
            elif event.key == pygame.K_s:
                if (
                    not self.auto_completing
                    and self._pending_draw_count is None
                ):
                    self._show_session_modal = not self._show_session_modal
                    self._pressed_ui_btn = None
            elif event.key == pygame.K_a:
                if (
                    self.game_result is None
                    and not self.auto_completing
                    and self._pending_draw_count is None
                    and not self._show_session_modal
                ):
                    self.start_auto_complete()
            elif event.key in (
                pygame.K_RETURN,
                pygame.K_KP_ENTER,
                pygame.K_SPACE,
            ):
                if self._pending_draw_count is not None:
                    self.confirm_new_deal_dialog()
                elif self._show_session_modal:
                    self._show_session_modal = False
                elif self.show_auto_complete_prompt:
                    self.start_auto_complete()
            elif event.key == pygame.K_f:
                self.theme.next_palette()
                self.renderer.invalidate_faces()
            elif event.key == pygame.K_b:
                self.theme.next_card_back()
                self.renderer.invalidate_back()
            elif event.key == pygame.K_g:
                self.theme.next_background()
                self.renderer.invalidate_background()
            return True

        if self.auto_completing:
            self.hovered = None
            return True

        if self._show_session_modal:
            self.hovered = None
            if event.type == pygame.MOUSEMOTION:
                self.mouse_pos = event.pos
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.mouse_pos = event.pos
                _, reset_btn, close_btn = self._session_dialog_rects()
                if reset_btn.collidepoint(event.pos):
                    self._pressed_ui_btn = "modal_session_reset"
                elif close_btn.collidepoint(event.pos):
                    self._pressed_ui_btn = "modal_session_close"
                elif self._session_pill_rect().collidepoint(event.pos):
                    self._pressed_ui_btn = "top_session"
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.mouse_pos = event.pos
                _, reset_btn, close_btn = self._session_dialog_rects()
                pressed = self._pressed_ui_btn
                self._pressed_ui_btn = None
                if (
                    pressed == "modal_session_reset"
                    and reset_btn.collidepoint(event.pos)
                ):
                    self.session.reset_session()
                elif (
                    pressed == "modal_session_close"
                    and close_btn.collidepoint(event.pos)
                ):
                    self._show_session_modal = False
                elif (
                    pressed == "top_session"
                    and self._session_pill_rect().collidepoint(event.pos)
                ):
                    self._show_session_modal = False
            return True

        if self._pending_draw_count is not None:
            self.hovered = None
            if event.type == pygame.MOUSEMOTION:
                self.mouse_pos = event.pos
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.mouse_pos = event.pos
                _, opt_rects, confirm_btn, cancel_btn = (
                    self._new_deal_dialog_rects()
                )
                for count, rect in opt_rects.items():
                    if rect.collidepoint(event.pos):
                        self._pressed_ui_btn = f"opt_draw_{count}"
                        return True
                if confirm_btn.collidepoint(event.pos):
                    self._pressed_ui_btn = "modal_draw_confirm"
                elif cancel_btn is not None and cancel_btn.collidepoint(
                    event.pos
                ):
                    self._pressed_ui_btn = "modal_draw_cancel"
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.mouse_pos = event.pos
                _, opt_rects, confirm_btn, cancel_btn = (
                    self._new_deal_dialog_rects()
                )
                pressed = self._pressed_ui_btn
                self._pressed_ui_btn = None
                for count, rect in opt_rects.items():
                    if pressed == f"opt_draw_{count}" and rect.collidepoint(
                        event.pos
                    ):
                        self._pending_draw_count = count
                        return True
                if (
                    pressed == "modal_draw_confirm"
                    and confirm_btn.collidepoint(event.pos)
                ):
                    self.confirm_new_deal_dialog()
                elif (
                    pressed == "modal_draw_cancel"
                    and cancel_btn is not None
                    and cancel_btn.collidepoint(event.pos)
                ):
                    self._pending_draw_count = None
            return True

        if self.game_result is not None:
            self.hovered = None
            if event.type == pygame.MOUSEMOTION:
                self.mouse_pos = event.pos
            elif (
                event.type == pygame.MOUSEBUTTONDOWN
                and event.button == 1
                and not self.animations.is_animating
            ):
                self.mouse_pos = event.pos
                _, modal_undo, modal_deal = self._end_dialog_rects()
                modal_restart = self._end_dialog_restart_rect()
                bar_btns = self._bottom_bar_rects()
                if self._session_pill_rect().collidepoint(event.pos):
                    self._pressed_ui_btn = "top_session"
                elif (
                    modal_undo is not None
                    and modal_undo.collidepoint(event.pos)
                    and self.can_undo_ui
                ):
                    self._pressed_ui_btn = "modal_undo"
                elif modal_restart.collidepoint(event.pos):
                    self._pressed_ui_btn = "modal_restart"
                elif modal_deal.collidepoint(event.pos):
                    self._pressed_ui_btn = "modal_deal"
                elif (
                    bar_btns["undo"].collidepoint(event.pos)
                    and self.can_undo_ui
                ):
                    self._pressed_ui_btn = "bar_undo"
                elif bar_btns["restart"].collidepoint(event.pos):
                    self._pressed_ui_btn = "bar_restart"
                elif bar_btns["new_deal"].collidepoint(event.pos):
                    self._pressed_ui_btn = "bar_deal"
            elif (
                event.type == pygame.MOUSEBUTTONUP
                and event.button == 1
                and not self.animations.is_animating
            ):
                self.mouse_pos = event.pos
                _, modal_undo, modal_deal = self._end_dialog_rects()
                modal_restart = self._end_dialog_restart_rect()
                bar_btns = self._bottom_bar_rects()
                pressed = self._pressed_ui_btn
                self._pressed_ui_btn = None
                if (
                    pressed == "top_session"
                    and self._session_pill_rect().collidepoint(event.pos)
                ):
                    self._show_session_modal = True
                elif (
                    pressed == "modal_undo"
                    and modal_undo is not None
                    and modal_undo.collidepoint(event.pos)
                ):
                    self.undo_move()
                elif (
                    pressed == "modal_restart"
                    and modal_restart.collidepoint(event.pos)
                ):
                    self.restart_current_deal()
                elif pressed == "modal_deal" and modal_deal.collidepoint(
                    event.pos
                ):
                    self.open_new_deal_dialog()
                elif pressed == "bar_undo" and bar_btns["undo"].collidepoint(
                    event.pos
                ):
                    self.undo_move()
                elif pressed == "bar_restart" and bar_btns[
                    "restart"
                ].collidepoint(event.pos):
                    self.restart_current_deal()
                elif pressed == "bar_deal" and bar_btns[
                    "new_deal"
                ].collidepoint(event.pos):
                    self.open_new_deal_dialog()
            return True

        if self.show_auto_complete_prompt:
            if event.type == pygame.MOUSEMOTION:
                self.mouse_pos = event.pos
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.mouse_pos = event.pos
                bar_btns = self._bottom_bar_rects()
                if self._session_pill_rect().collidepoint(event.pos):
                    self._pressed_ui_btn = "top_session"
                elif bar_btns["undo"].collidepoint(event.pos):
                    self._pressed_ui_btn = (
                        "bar_undo" if self.can_undo_ui else "bar_noop"
                    )
                elif bar_btns["restart"].collidepoint(event.pos):
                    self._pressed_ui_btn = "bar_restart"
                elif bar_btns["new_deal"].collidepoint(event.pos):
                    self._pressed_ui_btn = "bar_deal"
                else:
                    self._pointer_down = True
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.mouse_pos = event.pos
                if self._pressed_ui_btn is not None:
                    bar_btns = self._bottom_bar_rects()
                    pressed = self._pressed_ui_btn
                    self._pressed_ui_btn = None
                    if (
                        pressed == "top_session"
                        and self._session_pill_rect().collidepoint(event.pos)
                    ):
                        self._show_session_modal = True
                    elif pressed == "bar_undo" and bar_btns[
                        "undo"
                    ].collidepoint(event.pos):
                        self.undo_move()
                    elif pressed == "bar_restart" and bar_btns[
                        "restart"
                    ].collidepoint(event.pos):
                        self.restart_current_deal()
                    elif pressed == "bar_deal" and bar_btns[
                        "new_deal"
                    ].collidepoint(event.pos):
                        self.open_new_deal_dialog()
                elif self._pointer_down:
                    _, confirm_btn, manual_btn = (
                        self._auto_complete_dialog_rects()
                    )
                    if confirm_btn.collidepoint(event.pos):
                        self.start_auto_complete()
                    elif manual_btn.collidepoint(event.pos):
                        self.show_auto_complete_prompt = False
                        self.auto_complete_dismissed = True
                        self.hovered = self.hit_test(event.pos)
                self._pointer_down = False
            return True

        if event.type == pygame.MOUSEMOTION:
            self.mouse_pos = event.pos
            if (
                self._pointer_down
                and self.selected is not None
                and self.selected.cards
            ):
                dx = event.pos[0] - self.mouse_down_pos[0]
                dy = event.pos[1] - self.mouse_down_pos[1]
                if math.hypot(dx, dy) > DRAG_THRESHOLD:
                    self.dragging = True
            elif not self.animations.is_animating:
                self.hovered = self.hit_test(event.pos)

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.mouse_pos = event.pos
            if self._session_pill_rect().collidepoint(event.pos):
                self._pressed_ui_btn = "top_session"
                return True
            bar_btns = self._bottom_bar_rects()
            if bar_btns["undo"].collidepoint(event.pos):
                self._pressed_ui_btn = (
                    "bar_undo" if self.can_undo_ui else "bar_noop"
                )
                return True
            if bar_btns["redo"].collidepoint(event.pos):
                self._pressed_ui_btn = (
                    "bar_redo" if self.can_redo_ui else "bar_noop"
                )
                return True
            if bar_btns["restart"].collidepoint(event.pos):
                self._pressed_ui_btn = (
                    "bar_restart" if self._has_dealt_cards() else "bar_noop"
                )
                return True
            if bar_btns["new_deal"].collidepoint(event.pos):
                self._pressed_ui_btn = "bar_deal"
                return True

            if not self.animations.is_animating:
                self.mouse_down_pos = event.pos
                self._pointer_down = True
                self.dragging = False
                hit = self.hit_test(event.pos)
                self.selected = hit
                if hit is not None and hit.cards:
                    ox, oy = hit.origin_positions[0]
                    self.drag_offset = (event.pos[0] - ox, event.pos[1] - oy)

        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.mouse_pos = event.pos
            if self._pressed_ui_btn is not None:
                bar_btns = self._bottom_bar_rects()
                pressed = self._pressed_ui_btn
                self._pressed_ui_btn = None
                if (
                    pressed == "top_session"
                    and self._session_pill_rect().collidepoint(event.pos)
                ):
                    self._show_session_modal = True
                elif pressed == "bar_undo" and bar_btns["undo"].collidepoint(
                    event.pos
                ):
                    self.undo_move()
                elif pressed == "bar_redo" and bar_btns["redo"].collidepoint(
                    event.pos
                ):
                    self.redo_move()
                elif pressed == "bar_restart" and bar_btns[
                    "restart"
                ].collidepoint(event.pos):
                    self.restart_current_deal()
                elif pressed == "bar_deal" and bar_btns[
                    "new_deal"
                ].collidepoint(event.pos):
                    self.open_new_deal_dialog()
                if (
                    self.game_result is None
                    and not self.animations.is_animating
                ):
                    self.hovered = self.hit_test(event.pos)
                else:
                    self.hovered = None
                return True

            if self._pointer_down and self.selected is not None:
                if self.dragging:
                    if not self._try_drop_selection(self.selected):
                        self._animate_snap_back(self.selected)
                else:
                    self._handle_click_selection(self.selected)

            self._pointer_down = False
            self.dragging = False
            self.selected = None
            self._refresh_game_result()
            if self.game_result is None:
                self.hovered = self.hit_test(event.pos)
            else:
                self.hovered = None

        return True

    def _record_ui_move_if_changed(
        self,
        pre_state: _UiState,
        prev_undo_depth: int,
    ) -> None:
        """Sync UI state stack and score when an action commits a move."""
        if len(self.board.undo_stack) > prev_undo_depth:
            self.session.mark_move_made()
            for rec in self.board.undo_stack[prev_undo_depth:]:
                self.scorer.record_move(rec, self.board.draw_count)
            self.timer.start()
            self._ui_undo_stack.append(pre_state)
            self._ui_redo_stack.clear()
            self._loss_suppressed = False

    def _handle_click_selection(self, sel: Selection) -> None:
        """Execute click action: stock draw/recycle or card auto-move."""
        pre_state = self._capture_ui_state()
        prev_depth = len(self.board.undo_stack)

        if sel.zone == "stock":
            if self.board.stock:
                start = self.stock_pos
                drawn = self.board.draw_from_stock()
                self._unseen_stock_cards = max(
                    0, self._unseen_stock_cards - len(drawn)
                )
                targets = self.waste_fan_positions()[-len(drawn):]
                for idx, (card, end_pos) in enumerate(zip(drawn, targets)):
                    self.animations.schedule(
                        card,
                        start,
                        end_pos,
                        duration=0.18,
                        delay=idx * STOCK_DRAW_STAGGER,
                    )
            elif self._unseen_stock_cards == 0 and self.board.is_lost():
                self._loss_suppressed = False
                self._stock_exhausted = True
            else:
                start = self.waste_top_pos
                self.board.draw_from_stock()
                if self.board.stock:
                    self.animations.schedule(
                        self.board.stock[-1],
                        start,
                        self.stock_pos,
                        duration=0.18,
                    )
            self._record_ui_move_if_changed(pre_state, prev_depth)
            return

        if sel.zone == "waste":
            target = self.board.find_auto_move_for_waste()
            if target is None:
                return
            kind, dest = target
            card = sel.cards[0]
            start = sel.origin_positions[0]
            if kind == "foundation" and isinstance(dest, Suit):
                if self.board.move_waste_to_foundation(dest):
                    self._reset_stock_cycle()
                    end = self.foundation_pos(dest)
                    self.animations.schedule(card, start, end, duration=0.20)
            elif kind == "tableau" and isinstance(dest, int):
                if self.board.move_waste_to_tableau(dest):
                    self._reset_stock_cycle()
                    end = self.tableau_positions(dest)[-1]
                    self.animations.schedule(card, start, end, duration=0.20)

        elif sel.zone == "tableau":
            target = self.board.find_auto_move_for_tableau(
                sel.col_index, sel.card_index
            )
            if target is None:
                return
            kind, dest = target
            if kind == "foundation" and isinstance(dest, Suit):
                if self.board.move_tableau_to_foundation(sel.col_index, dest):
                    self._reset_stock_cycle()
                    end = self.foundation_pos(dest)
                    self.animations.schedule(
                        sel.cards[0],
                        sel.origin_positions[0],
                        end,
                        duration=0.20,
                    )
            elif kind == "tableau" and isinstance(dest, int):
                count = len(sel.cards)
                reveals_or_frees = self._tableau_move_is_productive(
                    sel.col_index, sel.card_index, dest
                )
                if self.board.move_tableau_to_tableau(
                    sel.col_index, sel.card_index, dest
                ):
                    if reveals_or_frees:
                        self._reset_stock_cycle()
                    ends = self.tableau_positions(dest)[-count:]
                    for card, start, end in zip(
                        sel.cards, sel.origin_positions, ends
                    ):
                        self.animations.schedule(
                            card, start, end, duration=0.20
                        )

        elif sel.zone == "foundation" and sel.suit is not None:
            target = self.board.find_auto_move_for_foundation(sel.suit)
            if target is None:
                return
            _, dst_col = target
            if self.board.move_foundation_to_tableau(sel.suit, dst_col):
                if not self.board.is_lost():
                    self._reset_stock_cycle()
                end = self.tableau_positions(dst_col)[-1]
                self.animations.schedule(
                    sel.cards[0], sel.origin_positions[0], end, duration=0.20
                )

        self._record_ui_move_if_changed(pre_state, prev_depth)

    def _current_drag_positions(self, sel: Selection) -> list[tuple[int, int]]:
        """Return current screen (x, y) positions for all dragged cards."""
        base_x = self.mouse_pos[0] - self.drag_offset[0]
        base_y = self.mouse_pos[1] - self.drag_offset[1]
        first_ox, first_oy = sel.origin_positions[0]
        return [
            (base_x + (ox - first_ox), base_y + (oy - first_oy))
            for ox, oy in sel.origin_positions
        ]

    def _try_drop_selection(self, sel: Selection) -> bool:
        """Attempt to place a dragged selection onto an overlapping pile."""
        drag_positions = self._current_drag_positions(sel)
        bx, by = drag_positions[0]
        drop_rect = pygame.Rect(bx, by, CARD_WIDTH, CARD_HEIGHT)

        candidates: list[tuple[int, str, Suit | int]] = []

        if len(sel.cards) == 1:
            for suit in Suit:
                fx, fy = self.foundation_pos(suit)
                f_rect = pygame.Rect(fx, fy, CARD_WIDTH, CARD_HEIGHT)
                clipped = drop_rect.clip(f_rect)
                area = clipped.width * clipped.height
                if area > 0:
                    candidates.append((area, "foundation", suit))

        tab_top = self.tableau_top
        for col in range(TABLEAU_COLUMNS):
            positions = self.tableau_positions(col)
            cx = self.col_x(col)
            bottom_y = (
                positions[-1][1] + CARD_HEIGHT + 36
                if positions
                else tab_top + CARD_HEIGHT + 36
            )
            col_rect = pygame.Rect(
                cx, tab_top, CARD_WIDTH, bottom_y - tab_top
            )
            clipped = drop_rect.clip(col_rect)
            area = clipped.width * clipped.height
            if area > 0:
                candidates.append((area, "tableau", col))

        candidates.sort(key=lambda item: item[0], reverse=True)

        for _, kind, dest in candidates:
            if self._execute_drop(sel, drag_positions, kind, dest):
                return True
        return False

    def _tableau_move_is_productive(
        self,
        src_col: int,
        card_idx: int,
        dst_col: int,
    ) -> bool:
        """Check if a tableau move will reveal a card or free a column."""
        src_column = self.board.tableau[src_col]
        if card_idx > 0:
            return not src_column[card_idx - 1].face_up
        return bool(self.board.tableau[dst_col])

    def _execute_drop(
        self,
        sel: Selection,
        starts: list[tuple[int, int]],
        kind: str,
        dest: Suit | int,
    ) -> bool:
        """Validate, apply, and animate a drop onto (kind, dest)."""
        pre_state = self._capture_ui_state()
        prev_depth = len(self.board.undo_stack)

        if kind == "foundation" and isinstance(dest, Suit):
            moved = False
            if sel.zone == "waste":
                moved = self.board.move_waste_to_foundation(dest)
            elif sel.zone == "tableau":
                col_len = len(self.board.tableau[sel.col_index])
                if sel.card_index == col_len - 1:
                    moved = self.board.move_tableau_to_foundation(
                        sel.col_index, dest
                    )
            if moved:
                self._reset_stock_cycle()
                self._record_ui_move_if_changed(pre_state, prev_depth)
                end = self.foundation_pos(dest)
                self.animations.schedule(
                    sel.cards[0], starts[0], end, duration=0.12
                )
                return True
            return False

        if kind == "tableau" and isinstance(dest, int):
            count = len(sel.cards)
            moved = False
            should_reset_cycle = False
            if sel.zone == "waste":
                moved = self.board.move_waste_to_tableau(dest)
                should_reset_cycle = moved
            elif sel.zone == "tableau":
                productive = self._tableau_move_is_productive(
                    sel.col_index, sel.card_index, dest
                )
                moved = self.board.move_tableau_to_tableau(
                    sel.col_index, sel.card_index, dest
                )
                should_reset_cycle = moved and productive
            elif sel.zone == "foundation" and sel.suit is not None:
                moved = self.board.move_foundation_to_tableau(sel.suit, dest)
                should_reset_cycle = moved and not self.board.is_lost()

            if moved:
                if should_reset_cycle:
                    self._reset_stock_cycle()
                self._record_ui_move_if_changed(pre_state, prev_depth)
                ends = self.tableau_positions(dest)[-count:]
                for card, start, end in zip(sel.cards, starts, ends):
                    self.animations.schedule(card, start, end, duration=0.12)
                return True
        return False

    def _animate_snap_back(self, sel: Selection) -> None:
        """Glide dragged cards smoothly back to their pile positions."""
        for card, start, end in zip(
            sel.cards,
            self._current_drag_positions(sel),
            sel.origin_positions,
        ):
            if start != end:
                self.animations.schedule(
                    card=card,
                    start_pos=start,
                    end_pos=end,
                    duration=0.16,
                )

    def draw(self) -> None:
        """Render the complete board frame, dragged cards, and overlays."""
        self.renderer.draw_background(self.screen)
        hidden_ids = self.animations.in_flight_card_ids()
        if self.dragging and self.selected is not None:
            hidden_ids.update(id(c) for c in self.selected.cards)

        self._draw_top_piles(hidden_ids)
        self._draw_tableau(hidden_ids)
        self._draw_highlights()
        self._draw_dragged_cards()
        self.animations.draw(self.renderer, self.screen)
        if self._pending_draw_count is not None:
            self._draw_new_deal_popup()
        elif self._show_session_modal:
            self._draw_session_popup()
        elif (
            self.show_auto_complete_prompt
            and not self.animations.is_animating
        ):
            self._draw_auto_complete_popup()
        elif self.game_result is not None and not self.animations.is_animating:
            self._draw_end_overlay()
        self._draw_top_bar()
        self._draw_hud()

    def _draw_top_piles(self, hidden_ids: set[int]) -> None:
        """Render stock, waste, and the four foundation piles."""
        sx, sy = self.stock_pos
        self.renderer.draw_empty_slot(self.screen, (sx, sy), is_stock=True)
        visible_stock = [
            c for c in self.board.stock if id(c) not in hidden_ids
        ]
        if visible_stock:
            layers = min((len(visible_stock) - 1) // 8 + 1, 3)
            for layer in range(layers):
                offset = (layers - 1 - layer) * 2
                self.renderer.draw_card(
                    self.screen, visible_stock[-1], (sx - offset, sy - offset)
                )

        wx, wy = self.waste_pos
        self.renderer.draw_empty_slot(self.screen, (wx, wy))
        if self.board.waste:
            fan_limit = self.board.draw_count
            fan_cards = self.board.waste[-fan_limit:]
            if all(id(c) in hidden_ids for c in fan_cards):
                older = self.board.waste[: -len(fan_cards)]
                prev_fan = older[-fan_limit:]
                for idx, card in enumerate(prev_fan):
                    if id(card) not in hidden_ids:
                        self.renderer.draw_card(
                            self.screen,
                            card,
                            (wx + idx * WASTE_FAN_OFFSET, wy),
                        )
            for idx, card in enumerate(fan_cards):
                if id(card) not in hidden_ids:
                    self.renderer.draw_card(
                        self.screen,
                        card,
                        (wx + idx * WASTE_FAN_OFFSET, wy),
                    )

        for suit in Suit:
            fx, fy = self.foundation_pos(suit)
            self.renderer.draw_empty_slot(self.screen, (fx, fy), suit=suit)
            pile = [
                c
                for c in self.board.foundations[suit]
                if id(c) not in hidden_ids
            ]
            if pile:
                self.renderer.draw_card(self.screen, pile[-1], (fx, fy))
            if self._foundation_pulses[suit] > 0.0:
                f_rect = pygame.Rect(fx, fy, CARD_WIDTH, CARD_HEIGHT)
                self.renderer.draw_highlight(self.screen, f_rect, "selected")

    def _draw_tableau(self, hidden_ids: set[int]) -> None:
        """Render all seven tableau columns."""
        tab_top = self.tableau_top
        for col_idx in range(TABLEAU_COLUMNS):
            x = self.col_x(col_idx)
            self.renderer.draw_empty_slot(self.screen, (x, tab_top))
            column = self.board.tableau[col_idx]
            positions = self.tableau_positions(col_idx)
            for card, pos in zip(column, positions):
                if id(card) not in hidden_ids:
                    self.renderer.draw_card(self.screen, card, pos)

    def _draw_highlights(self) -> None:
        """Render a subtle non-spoiler outline only on the hovered pile."""
        if (
            self.animations.is_animating
            or self.dragging
            or self.hovered is None
            or self.game_result is not None
            or self.show_auto_complete_prompt
            or self._pending_draw_count is not None
            or self.auto_completing
        ):
            return
        self.renderer.draw_highlight(self.screen, self.hovered.rect, "hover")

    def _draw_dragged_cards(self) -> None:
        """Render cards currently being dragged under the mouse cursor."""
        if not self.dragging or self.selected is None:
            return

        positions = self._current_drag_positions(self.selected)
        for card, pos in zip(self.selected.cards, positions):
            self.renderer.draw_card(self.screen, card, pos, elevated=True)

        first_x, first_y = positions[0]
        last_y = positions[-1][1]
        drag_rect = pygame.Rect(
            first_x,
            first_y,
            CARD_WIDTH,
            (last_y - first_y) + CARD_HEIGHT,
        )
        self.renderer.draw_highlight(self.screen, drag_rect, "selected")

    def _draw_auto_complete_popup(self) -> None:
        """Render the interactive golden Auto-Complete confirmation pop-up."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 88))
        self.screen.blit(veil, (0, 0))

        box, confirm_btn, manual_btn = self._auto_complete_dialog_rects()
        gold = (245, 200, 75)

        shadow = pygame.Surface(
            (box.width + 16, box.height + 16), pygame.SRCALPHA
        )
        pygame.draw.rect(
            shadow,
            (0, 0, 0, 145),
            shadow.get_rect(),
            border_radius=CARD_RADIUS + 8,
        )
        self.screen.blit(shadow, (box.x - 8, box.y + 4))

        pygame.draw.rect(
            self.screen, (22, 26, 34), box, border_radius=CARD_RADIUS + 4
        )
        pygame.draw.rect(
            self.screen, gold, box, width=2, border_radius=CARD_RADIUS + 4
        )
        pygame.draw.rect(
            self.screen,
            (136, 114, 68),
            box.inflate(-12, -12),
            width=1,
            border_radius=CARD_RADIUS,
        )

        if self._popup_title_font and self._banner_sub_font:
            title = self._popup_title_font.render(
                "AUTO-COMPLETE READY", True, gold
            )
            sub = self._banner_sub_font.render(
                "All tableau cards revealed! Finish automatically?",
                True,
                (226, 230, 238),
            )
            self.screen.blit(
                title, (box.centerx - title.get_width() // 2, box.top + 24)
            )
            self.screen.blit(
                sub, (box.centerx - sub.get_width() // 2, box.top + 70)
            )

        hover_confirm = confirm_btn.collidepoint(self.mouse_pos)
        confirm_bg = (252, 212, 92) if hover_confirm else (235, 188, 62)
        pygame.draw.rect(
            self.screen, confirm_bg, confirm_btn, border_radius=8
        )
        pygame.draw.rect(
            self.screen, (255, 234, 155), confirm_btn, width=1, border_radius=8
        )

        hover_manual = manual_btn.collidepoint(self.mouse_pos)
        manual_bg = (56, 64, 80) if hover_manual else (38, 44, 56)
        pygame.draw.rect(self.screen, manual_bg, manual_btn, border_radius=8)
        pygame.draw.rect(
            self.screen, (112, 120, 136), manual_btn, width=1, border_radius=8
        )

        if self._button_font is not None:
            c_txt = self._button_font.render(
                "Auto-Complete  [A]", True, (20, 22, 28)
            )
            m_txt = self._button_font.render(
                "Play Manually", True, (224, 228, 236)
            )
            self.screen.blit(
                c_txt,
                (
                    confirm_btn.centerx - c_txt.get_width() // 2,
                    confirm_btn.centery - c_txt.get_height() // 2,
                ),
            )
            self.screen.blit(
                m_txt,
                (
                    manual_btn.centerx - m_txt.get_width() // 2,
                    manual_btn.centery - m_txt.get_height() // 2,
                ),
            )

    def _draw_turn_arrow(
        self,
        center: tuple[int, int],
        direction: int,
        color: tuple[int, int, int],
    ) -> None:
        """Draw a crisp vector U-turn arrow (-1 for Undo, +1 for Redo)."""
        ix, iy = center
        cx = ix - direction * 2
        cy = iy + 1
        radius = 4.0

        curve_pts: list[tuple[int, int]] = [(ix + direction * 2, iy + 5)]
        steps = 8
        for step in range(steps + 1):
            angle = math.pi * step / steps
            px = cx - direction * radius * math.sin(angle)
            py = cy + radius * math.cos(angle)
            curve_pts.append((int(round(px)), int(round(py))))
        curve_pts.append((ix + direction * 2, iy - 3))

        pygame.draw.lines(self.screen, color, False, curve_pts, 2)
        head = [
            (ix + direction * 6, iy - 3),
            (ix + direction * 2, iy - 6),
            (ix + direction * 2, iy),
        ]
        pygame.draw.polygon(self.screen, color, head)

    def _draw_action_button(
        self,
        rect: pygame.Rect,
        label: str,
        *,
        enabled: bool = True,
        hovered: bool = False,
        pressed: bool = False,
        primary: bool = False,
        icon: str | None = None,
    ) -> None:
        """Render a styled casino pill button with optional vector icon."""
        active_press = enabled and hovered and pressed
        draw_rect = rect.move(0, 1) if active_press else rect

        if not enabled:
            disabled_surf = pygame.Surface(draw_rect.size, pygame.SRCALPHA)
            pygame.draw.rect(
                disabled_surf,
                (24, 28, 36, 130),
                disabled_surf.get_rect(),
                border_radius=8,
            )
            pygame.draw.rect(
                disabled_surf,
                (86, 92, 106, 110),
                disabled_surf.get_rect(),
                width=1,
                border_radius=8,
            )
            self.screen.blit(disabled_surf, draw_rect.topleft)
            fg_color = (108, 115, 128)
        else:
            if not active_press:
                shadow = pygame.Surface(draw_rect.size, pygame.SRCALPHA)
                pygame.draw.rect(
                    shadow,
                    (0, 0, 0, 105),
                    shadow.get_rect(),
                    border_radius=8,
                )
                self.screen.blit(shadow, (draw_rect.x, draw_rect.y + 2))

            if primary:
                if active_press:
                    bg = (218, 172, 50)
                elif hovered:
                    bg = (252, 212, 92)
                else:
                    bg = (235, 188, 62)
                border = (255, 236, 165)
                fg_color = (20, 22, 28)
            else:
                if active_press:
                    bg = (26, 31, 40)
                elif hovered:
                    bg = (50, 58, 74)
                else:
                    bg = (34, 40, 52)
                border = (242, 200, 94) if hovered else (146, 126, 82)
                fg_color = (248, 244, 232) if hovered else (226, 230, 238)

            pygame.draw.rect(self.screen, bg, draw_rect, border_radius=8)
            pygame.draw.rect(
                self.screen, border, draw_rect, width=1, border_radius=8
            )

        if self._button_font is None:
            return

        txt = self._button_font.render(label, True, fg_color)
        if icon in ("undo", "redo"):
            icon_w = 14
            gap = 8
            total_w = icon_w + gap + txt.get_width()
            start_x = draw_rect.centerx - total_w // 2
            direction = -1 if icon == "undo" else 1
            self._draw_turn_arrow(
                (start_x + icon_w // 2, draw_rect.centery),
                direction,
                fg_color,
            )
            self.screen.blit(
                txt,
                (
                    start_x + icon_w + gap,
                    draw_rect.centery - txt.get_height() // 2,
                ),
            )
        else:
            self.screen.blit(
                txt,
                (
                    draw_rect.centerx - txt.get_width() // 2,
                    draw_rect.centery - txt.get_height() // 2,
                ),
            )

    def _draw_end_overlay(self) -> None:
        """Draw a centered victory or no-more-moves interactive dialog."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 140))
        self.screen.blit(veil, (0, 0))

        is_win = self.game_result == "win"
        accent = (245, 200, 75) if is_win else (228, 96, 96)
        title_txt = "VICTORY!" if is_win else "NO MORE VALID MOVES"
        if is_win:
            sub_txt = "All four foundations are complete!"
        elif self.can_undo_ui:
            sub_txt = "Undo recent moves to try another path, or deal again."
        else:
            sub_txt = "No productive moves remain on the table."

        box, undo_btn, deal_btn = self._end_dialog_rects()

        shadow = pygame.Surface(
            (box.width + 16, box.height + 16), pygame.SRCALPHA
        )
        pygame.draw.rect(
            shadow,
            (0, 0, 0, 145),
            shadow.get_rect(),
            border_radius=CARD_RADIUS + 8,
        )
        self.screen.blit(shadow, (box.x - 8, box.y + 4))

        pygame.draw.rect(
            self.screen, (22, 26, 34), box, border_radius=CARD_RADIUS + 4
        )
        pygame.draw.rect(
            self.screen, accent, box, width=2, border_radius=CARD_RADIUS + 4
        )
        inner_tint = (136, 114, 68) if is_win else (126, 68, 72)
        pygame.draw.rect(
            self.screen,
            inner_tint,
            box.inflate(-12, -12),
            width=1,
            border_radius=CARD_RADIUS,
        )

        if self._banner_title_font and self._banner_sub_font:
            title = self._banner_title_font.render(title_txt, True, accent)
            sub = self._banner_sub_font.render(sub_txt, True, (228, 232, 238))
            self.screen.blit(
                title, (box.centerx - title.get_width() // 2, box.top + 22)
            )
            self.screen.blit(
                sub, (box.centerx - sub.get_width() // 2, box.top + 66)
            )
            if is_win:
                mult = (
                    self.scorer.won_multiplier
                    if self.scorer.won_multiplier is not None
                    else self.timer.multiplier
                )
                final_pts = self.scorer.display_score
                base_pts = self.scorer.base_score
                score_font = self._hud_value_font or self._banner_sub_font
                score_line = score_font.render(
                    f"Final Score: {final_pts:,}   "
                    f"(Base {base_pts:,} × x{mult:.2f})",
                    True,
                    (245, 200, 75),
                )
                meta_line = self._banner_sub_font.render(
                    f"Time: {self.timer.formatted}   •   "
                    f"Moves: {self.scorer.moves}",
                    True,
                    (198, 204, 214),
                )
                sess_txt = (
                    "★ NEW SESSION BEST!   •   "
                    f"Wins: {self.session.rounds_won}/"
                    f"{self.session.rounds_played}"
                    if self.session.is_new_best
                    else f"Session Wins: {self.session.rounds_won}/"
                    f"{self.session.rounds_played}   •   "
                    f"Best: {self.session.best_score:,}"
                )
                sess_color = (
                    (255, 218, 104)
                    if self.session.is_new_best
                    else (174, 182, 196)
                )
                sess_line = self._banner_sub_font.render(
                    sess_txt, True, sess_color
                )
                self.screen.blit(
                    score_line,
                    (
                        box.centerx - score_line.get_width() // 2,
                        box.top + 98,
                    ),
                )
                self.screen.blit(
                    meta_line,
                    (
                        box.centerx - meta_line.get_width() // 2,
                        box.top + 126,
                    ),
                )
                self.screen.blit(
                    sess_line,
                    (
                        box.centerx - sess_line.get_width() // 2,
                        box.top + 154,
                    ),
                )
            else:
                meta_line = self._banner_sub_font.render(
                    f"Score: {self.scorer.base_score:,}   •   "
                    f"Time: {self.timer.formatted}   •   "
                    f"Moves: {self.scorer.moves}",
                    True,
                    (206, 212, 222),
                )
                self.screen.blit(
                    meta_line,
                    (
                        box.centerx - meta_line.get_width() // 2,
                        box.top + 110,
                    ),
                )

        if undo_btn is not None:
            can_undo = self.can_undo_ui
            self._draw_action_button(
                undo_btn,
                "Undo",
                enabled=can_undo,
                hovered=can_undo and undo_btn.collidepoint(self.mouse_pos),
                pressed=self._pressed_ui_btn == "modal_undo",
                primary=can_undo,
                icon="undo",
            )

        restart_btn = self._end_dialog_restart_rect()
        self._draw_action_button(
            restart_btn,
            "Restart",
            enabled=True,
            hovered=restart_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "modal_restart",
        )

        self._draw_action_button(
            deal_btn,
            "New Deal",
            enabled=True,
            hovered=deal_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "modal_deal",
            primary=is_win,
        )

    def _draw_session_popup(self) -> None:
        """Render the Session Summary modal with multi-round statistics."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 136))
        self.screen.blit(veil, (0, 0))

        box, reset_btn, close_btn = self._session_dialog_rects()
        gold = (245, 200, 75)

        shadow = pygame.Surface(
            (box.width + 16, box.height + 16), pygame.SRCALPHA
        )
        pygame.draw.rect(
            shadow,
            (0, 0, 0, 145),
            shadow.get_rect(),
            border_radius=CARD_RADIUS + 8,
        )
        self.screen.blit(shadow, (box.x - 8, box.y + 4))

        pygame.draw.rect(
            self.screen, (22, 26, 34), box, border_radius=CARD_RADIUS + 4
        )
        pygame.draw.rect(
            self.screen, gold, box, width=2, border_radius=CARD_RADIUS + 4
        )
        pygame.draw.rect(
            self.screen,
            (136, 114, 68),
            box.inflate(-12, -12),
            width=1,
            border_radius=CARD_RADIUS,
        )

        if self._popup_title_font and self._banner_sub_font:
            title = self._popup_title_font.render(
                "SESSION SUMMARY", True, gold
            )
            self.screen.blit(
                title, (box.centerx - title.get_width() // 2, box.top + 20)
            )
            lines = [
                (
                    f"Rounds Played: {self.session.rounds_played}   •   "
                    f"Wins: {self.session.rounds_won} "
                    f"({self.session.win_rate:.0f}%)",
                    (230, 234, 242),
                ),
                (
                    f"Best Score: {self.session.best_score:,}   •   "
                    f"Best Time: {self.session.formatted_best_time}",
                    gold,
                ),
                (
                    f"Total Session Score: {self.session.total_score:,}",
                    (198, 204, 214),
                ),
            ]
            for idx, (text, color) in enumerate(lines):
                surf = self._banner_sub_font.render(text, True, color)
                self.screen.blit(
                    surf,
                    (
                        box.centerx - surf.get_width() // 2,
                        box.top + 66 + idx * 28,
                    ),
                )

            recent = self.session.history[-3:]
            rec_font = self._hud_font or self._banner_sub_font
            if recent:
                for idx, item in enumerate(reversed(recent)):
                    tag = "WIN" if item.won else "END"
                    mins, secs = divmod(max(0, int(item.elapsed)), 60)
                    row_txt = (
                        f"Round #{item.round_number}  [{tag}]   "
                        f"{item.final_score:,} pts   •   "
                        f"{mins:02d}:{secs:02d}   •   "
                        f"Draw {item.draw_count}"
                    )
                    row_col = (
                        (182, 228, 194) if item.won else (164, 170, 184)
                    )
                    r_surf = rec_font.render(row_txt, True, row_col)
                    self.screen.blit(
                        r_surf,
                        (
                            box.centerx - r_surf.get_width() // 2,
                            box.top + 158 + idx * 22,
                        ),
                    )
            else:
                empty = rec_font.render(
                    "Finish or restart a round to build session history.",
                    True,
                    (148, 156, 170),
                )
                self.screen.blit(
                    empty,
                    (box.centerx - empty.get_width() // 2, box.top + 176),
                )

        has_stats = (
            self.session.rounds_played > 0 or bool(self.session.history)
        )
        self._draw_action_button(
            reset_btn,
            "Reset Session",
            enabled=has_stats,
            hovered=has_stats and reset_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "modal_session_reset",
        )
        self._draw_action_button(
            close_btn,
            "Close",
            enabled=True,
            hovered=close_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "modal_session_close",
            primary=True,
        )

    def _draw_new_deal_popup(self) -> None:
        """Render the New Deal modal with Draw 1 / Draw 2 / Draw 3 selector."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 130))
        self.screen.blit(veil, (0, 0))

        box, opt_rects, deal_btn, cancel_btn = self._new_deal_dialog_rects()
        gold = (245, 200, 75)

        shadow = pygame.Surface(
            (box.width + 16, box.height + 16), pygame.SRCALPHA
        )
        pygame.draw.rect(
            shadow,
            (0, 0, 0, 145),
            shadow.get_rect(),
            border_radius=CARD_RADIUS + 8,
        )
        self.screen.blit(shadow, (box.x - 8, box.y + 4))

        pygame.draw.rect(
            self.screen, (22, 26, 34), box, border_radius=CARD_RADIUS + 4
        )
        pygame.draw.rect(
            self.screen, gold, box, width=2, border_radius=CARD_RADIUS + 4
        )
        pygame.draw.rect(
            self.screen,
            (136, 114, 68),
            box.inflate(-12, -12),
            width=1,
            border_radius=CARD_RADIUS,
        )

        if self._popup_title_font and self._banner_sub_font:
            title = self._popup_title_font.render("NEW DEAL", True, gold)
            sub = self._banner_sub_font.render(
                "Choose how many cards to draw from stock:",
                True,
                (226, 230, 238),
            )
            self.screen.blit(
                title, (box.centerx - title.get_width() // 2, box.top + 22)
            )
            self.screen.blit(
                sub, (box.centerx - sub.get_width() // 2, box.top + 64)
            )

        for count, rect in opt_rects.items():
            is_selected = count == self._pending_draw_count
            self._draw_action_button(
                rect,
                f"Draw {count}",
                enabled=True,
                hovered=rect.collidepoint(self.mouse_pos),
                pressed=self._pressed_ui_btn == f"opt_draw_{count}",
                primary=is_selected,
            )

        self._draw_action_button(
            deal_btn,
            "Deal Cards",
            enabled=True,
            hovered=deal_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "modal_draw_confirm",
            primary=True,
        )
        if cancel_btn is not None:
            self._draw_action_button(
                cancel_btn,
                "Cancel",
                enabled=True,
                hovered=cancel_btn.collidepoint(self.mouse_pos),
                pressed=self._pressed_ui_btn == "modal_draw_cancel",
            )

    def _draw_top_bar(self) -> None:
        """Render the top status bar with timer, score, and multiplier."""
        bar = pygame.Surface(
            (self.win_width, TOP_BAR_HEIGHT), pygame.SRCALPHA
        )
        bar.fill((10, 14, 20, 172))
        pygame.draw.line(
            bar,
            (212, 178, 102, 56),
            (0, TOP_BAR_HEIGHT - 1),
            (self.win_width, TOP_BAR_HEIGHT - 1),
            1,
        )
        self.screen.blit(bar, (0, 0))

        label_font = self._hud_label_font or self._hud_font
        value_font = self._hud_value_font or self._hud_font
        if label_font is None or value_font is None:
            return

        mult = (
            self.scorer.won_multiplier
            if self.scorer.won_multiplier is not None
            else self.timer.multiplier
        )
        mult_active = mult > 1.005
        gold = (245, 200, 75)
        silver = (232, 236, 244)

        sess_val = (
            f"{self.session.rounds_won}/{self.session.rounds_played}"
            f" • ★{self.session.best_score:,}"
        )
        stats: list[tuple[str, str, tuple[int, int, int], float | None]] = [
            ("TIME", self.timer.formatted, silver, None),
            ("SCORE", f"{self.scorer.display_score:,}", silver, None),
            (
                "MULTIPLIER",
                f"x{mult:.2f}",
                gold if mult_active else (188, 194, 206),
                max(0.0, min(1.0, (mult - 1.0) / 10.0)),
            ),
            ("MOVES", str(self.scorer.moves), silver, None),
            ("SESSION", sess_val, gold, None),
        ]

        pill_rects = self._top_bar_pill_rects()
        for idx, (caption, value, val_color, progress) in enumerate(stats):
            rect = pill_rects[idx]
            pill_w, pill_h = rect.size
            is_sess = caption == "SESSION"
            sess_hover = (
                is_sess
                and not self.auto_completing
                and self._pending_draw_count is None
                and rect.collidepoint(self.mouse_pos)
            )
            pill_surf = pygame.Surface(rect.size, pygame.SRCALPHA)
            bg_rgba = (
                (40, 48, 62, 210) if sess_hover else (26, 32, 42, 185)
            )
            pygame.draw.rect(
                pill_surf,
                bg_rgba,
                pill_surf.get_rect(),
                border_radius=7,
            )
            if sess_hover or (is_sess and self._show_session_modal):
                border_rgba = (245, 200, 75, 195)
            elif progress is not None and mult_active:
                border_rgba = (212, 178, 102, 120)
            else:
                border_rgba = (120, 130, 148, 80)
            pygame.draw.rect(
                pill_surf,
                border_rgba,
                pill_surf.get_rect(),
                width=1,
                border_radius=7,
            )
            if progress is not None and progress > 0.0:
                bar_max_w = pill_w - 16
                fill_w = max(2, int(round(bar_max_w * progress)))
                pygame.draw.rect(
                    pill_surf,
                    (64, 58, 42, 160),
                    pygame.Rect(8, pill_h - 4, bar_max_w, 2),
                    border_radius=1,
                )
                pygame.draw.rect(
                    pill_surf,
                    (245, 200, 75, 220),
                    pygame.Rect(8, pill_h - 4, fill_w, 2),
                    border_radius=1,
                )
            self.screen.blit(pill_surf, rect.topleft)

            lbl_surf = label_font.render(caption, True, (154, 162, 176))
            val_surf = value_font.render(value, True, val_color)
            self.screen.blit(
                lbl_surf,
                (rect.left + 12, rect.centery - lbl_surf.get_height() // 2),
            )
            self.screen.blit(
                val_surf,
                (
                    rect.right - 12 - val_surf.get_width(),
                    rect.centery - val_surf.get_height() // 2,
                ),
            )

    def _draw_hud(self) -> None:
        """Draw the bottom control bar with action buttons and theme HUD."""
        bar_y = self.win_height - BOTTOM_BAR_HEIGHT
        bar = pygame.Surface(
            (self.win_width, BOTTOM_BAR_HEIGHT), pygame.SRCALPHA
        )
        bar.fill((10, 14, 20, 172))
        pygame.draw.line(
            bar, (212, 178, 102, 56), (0, 0), (self.win_width, 0), 1
        )
        self.screen.blit(bar, (0, bar_y))

        btns = self._bottom_bar_rects()
        modal_open = (
            self._pending_draw_count is not None or self._show_session_modal
        )
        undo_ok = self.can_undo_ui and not modal_open
        redo_ok = self.can_redo_ui
        restart_ok = (
            self._has_dealt_cards()
            and not self.auto_completing
            and not modal_open
        )
        deal_ok = not self.auto_completing and not modal_open

        self._draw_action_button(
            btns["undo"],
            "Undo",
            enabled=undo_ok,
            hovered=undo_ok and btns["undo"].collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "bar_undo",
            icon="undo",
        )
        self._draw_action_button(
            btns["redo"],
            "Redo",
            enabled=redo_ok,
            hovered=redo_ok and btns["redo"].collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "bar_redo",
            icon="redo",
        )
        self._draw_action_button(
            btns["restart"],
            "Restart",
            enabled=restart_ok,
            hovered=(
                restart_ok and btns["restart"].collidepoint(self.mouse_pos)
            ),
            pressed=self._pressed_ui_btn == "bar_restart",
        )
        self._draw_action_button(
            btns["new_deal"],
            "New Deal",
            enabled=deal_ok,
            hovered=deal_ok and btns["new_deal"].collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "bar_deal",
        )

        auto_hint = (
            "[A] Auto-Complete   •   "
            if (
                self.board.can_auto_complete()
                and not self.auto_completing
                and self.game_result is None
                and not modal_open
            )
            else ""
        )
        info = (
            f"{auto_hint}"
            f"Draw {self.board.draw_count}   •   "
            f"[F] {self.theme.palette.name}   •   "
            f"[B] {self.theme.card_back_label}   •   "
            f"[G] {self.theme.background_label}"
        )
        if self._hud_font is not None:
            label = self._hud_font.render(info, True, (198, 204, 214))
            right_edge = self.col_x(TABLEAU_COLUMNS - 1) + CARD_WIDTH
            lx = max(
                btns["new_deal"].right + 16,
                right_edge - label.get_width(),
            )
            ly = bar_y + (BOTTOM_BAR_HEIGHT - label.get_height()) // 2
            self.screen.blit(label, (lx, ly))

    def run(self, seed: int | None = None) -> None:
        """Start the main 60 FPS game loop."""
        if seed is not None:
            self.start_new_deal(seed=seed)
        else:
            self.open_new_deal_dialog()
        running = True
        while running:
            dt = self.clock.tick(FPS) / 1000.0
            for event in pygame.event.get():
                if not self.handle_event(event):
                    running = False
                    break
            self.update(dt)
            self.draw()
            pygame.display.flip()
        pygame.quit()
