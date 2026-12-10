"""Interactive Pygame board view with click auto-move and drag-and-drop."""

from dataclasses import dataclass
import math

import pygame

from animation import AnimationManager
from board import TABLEAU_COLUMNS, Board
from card import Card, Suit
from card_renderer import CardRenderer
from rules import is_valid_tableau_sequence
from theme import (
    CARD_HEIGHT,
    CARD_RADIUS,
    CARD_WIDTH,
    COL_GAP,
    FACE_DOWN_OFFSET,
    FACE_UP_OFFSET,
    FPS,
    GRID_WIDTH,
    MIN_FACE_DOWN_OFFSET,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    TABLEAU_TOP,
    TOP_MARGIN,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    ThemeManager,
)

DRAG_THRESHOLD = 6
AUTO_COMPLETE_INTERVAL = 0.065
AUTO_COMPLETE_FLIGHT = 0.30
AUTO_COMPLETE_ARC = 28.0
FOUNDATION_PULSE_TIME = 0.22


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
        self._reset_stock_cycle()
        self._refresh_game_result()

    def col_x(self, col_index: int) -> int:
        """Return the screen x-coordinate for grid column col_index (0..6)."""
        left_margin = max(24, (self.win_width - GRID_WIDTH) // 2)
        return left_margin + col_index * (CARD_WIDTH + COL_GAP)

    @property
    def stock_pos(self) -> tuple[int, int]:
        """Return the top-left screen position of the stock pile."""
        return (self.col_x(0), TOP_MARGIN)

    @property
    def waste_pos(self) -> tuple[int, int]:
        """Return the top-left screen position of the waste pile."""
        return (self.col_x(1), TOP_MARGIN)

    def foundation_pos(self, suit: Suit) -> tuple[int, int]:
        """Return the top-left screen position for suit's foundation slot."""
        suit_index = list(Suit).index(suit)
        return (self.col_x(3 + suit_index), TOP_MARGIN)

    def tableau_positions(self, col_index: int) -> list[tuple[int, int]]:
        """Compute vertical card positions for tableau column col_index."""
        column = self.board.tableau[col_index]
        if not column:
            return []

        x = self.col_x(col_index)
        upper = column[:-1]
        down_count = sum(1 for card in upper if not card.face_up)
        up_count = len(upper) - down_count

        max_span = max(80, self.win_height - TABLEAU_TOP - CARD_HEIGHT - 48)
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

        positions: list[tuple[int, int]] = [(x, TABLEAU_TOP)]
        current_y = float(TABLEAU_TOP)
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
        for suit in Suit:
            self._foundation_pulses[suit] = 0.0
        self.board.deal_new_game(seed=seed)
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

    def _reset_stock_cycle(self) -> None:
        """Reset unseen stock/waste count after a productive board move."""
        self._unseen_stock_cards = len(self.board.stock) + max(
            0, len(self.board.waste) - 1
        )
        self._stock_exhausted = False

    def _refresh_game_result(self) -> None:
        """Update win/loss status after board state changes."""
        if self.board.is_won():
            self.game_result = "win"
            self.show_auto_complete_prompt = False
        elif self.board.is_lost() and (
            not self.board.can_draw_stock() or self._stock_exhausted
        ):
            self.game_result = "loss"
            self.show_auto_complete_prompt = False
        else:
            self.game_result = None
            self._sync_auto_complete_prompt()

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
        self._step_auto_complete()
        return True

    def _step_auto_complete(self) -> None:
        """Launch the next lowest-rank card toward its foundation pile."""
        source = self.board.next_auto_complete_source()
        if source is not None:
            zone, col_idx = source
            if zone == "waste":
                card = self.board.waste[-1]
                start_pos = self.waste_pos
                moved = self.board.move_waste_to_foundation()
            else:
                card = self.board.tableau[col_idx][-1]
                start_pos = self.tableau_positions(col_idx)[-1]
                moved = self.board.move_tableau_to_foundation(col_idx)
        else:
            stock_ids = {id(c) for c in self.board.stock}
            max_steps = len(self.board.stock) + len(self.board.waste) + 2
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
                self.stock_pos if id(card) in stock_ids else self.waste_pos
            )
            moved = self.board.move_waste_to_foundation()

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
        """Advance card animations, foundation glows, and auto-complete."""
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

    def hit_test(self, pos: tuple[int, int]) -> Selection | None:
        """Identify the topmost selectable card, stack, or stock at pos."""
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

        wx, wy = self.waste_pos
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
                return False
            if event.key == pygame.K_n:
                self.start_new_deal()
            elif event.key == pygame.K_a:
                if self.game_result is None and not self.auto_completing:
                    self.start_auto_complete()
            elif (
                event.key
                in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
                and self.show_auto_complete_prompt
            ):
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

        if self.game_result is not None or self.auto_completing:
            self.hovered = None
            return True

        if self.show_auto_complete_prompt:
            if event.type == pygame.MOUSEMOTION:
                self.mouse_pos = event.pos
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.mouse_pos = event.pos
                self._pointer_down = True
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.mouse_pos = event.pos
                if self._pointer_down:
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

        elif (
            event.type == pygame.MOUSEBUTTONDOWN
            and event.button == 1
            and not self.animations.is_animating
        ):
            self.mouse_pos = event.pos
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

    def _handle_click_selection(self, sel: Selection) -> None:
        """Execute click action: stock draw/recycle or card auto-move."""
        if sel.zone == "stock":
            if self.board.stock:
                start = self.stock_pos
                drawn = self.board.draw_from_stock()
                self._unseen_stock_cards = max(
                    0, self._unseen_stock_cards - len(drawn)
                )
                for card in drawn:
                    self.animations.schedule(
                        card, start, self.waste_pos, duration=0.18
                    )
            elif self._unseen_stock_cards == 0 and self.board.is_lost():
                self._stock_exhausted = True
            else:
                start = self.waste_pos
                self.board.draw_from_stock()
                if self.board.stock:
                    self.animations.schedule(
                        self.board.stock[-1],
                        start,
                        self.stock_pos,
                        duration=0.18,
                    )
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

        for col in range(TABLEAU_COLUMNS):
            positions = self.tableau_positions(col)
            cx = self.col_x(col)
            bottom_y = (
                positions[-1][1] + CARD_HEIGHT + 36
                if positions
                else TABLEAU_TOP + CARD_HEIGHT + 36
            )
            col_rect = pygame.Rect(
                cx, TABLEAU_TOP, CARD_WIDTH, bottom_y - TABLEAU_TOP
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
        if self.show_auto_complete_prompt and not self.animations.is_animating:
            self._draw_auto_complete_popup()
        if self.game_result is not None and not self.animations.is_animating:
            self._draw_end_overlay()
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
        visible_waste = [
            c for c in self.board.waste if id(c) not in hidden_ids
        ]
        if visible_waste:
            self.renderer.draw_card(self.screen, visible_waste[-1], (wx, wy))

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
        for col_idx in range(TABLEAU_COLUMNS):
            x = self.col_x(col_idx)
            self.renderer.draw_empty_slot(self.screen, (x, TABLEAU_TOP))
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

    def _draw_end_overlay(self) -> None:
        """Draw a centered victory or no-more-moves modal banner."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 140))
        self.screen.blit(veil, (0, 0))

        is_win = self.game_result == "win"
        accent = (245, 200, 75) if is_win else (228, 96, 96)
        title_txt = "VICTORY!" if is_win else "NO MORE VALID MOVES"
        sub_txt = (
            "All four foundations are complete!"
            if is_win
            else "No productive moves remain on the table."
        )

        box = pygame.Rect(0, 0, 460, 154)
        box.center = (self.win_width // 2, self.win_height // 2)
        pygame.draw.rect(
            self.screen, (22, 25, 32), box, border_radius=CARD_RADIUS + 4
        )
        pygame.draw.rect(
            self.screen,
            accent,
            box,
            width=2,
            border_radius=CARD_RADIUS + 4,
        )

        if self._banner_title_font and self._banner_sub_font:
            title = self._banner_title_font.render(title_txt, True, accent)
            sub = self._banner_sub_font.render(sub_txt, True, (228, 232, 238))
            hint = self._banner_sub_font.render(
                "Press [N] to Deal a New Game", True, (170, 178, 190)
            )
            self.screen.blit(
                title, (box.centerx - title.get_width() // 2, box.top + 24)
            )
            self.screen.blit(
                sub, (box.centerx - sub.get_width() // 2, box.top + 74)
            )
            self.screen.blit(
                hint, (box.centerx - hint.get_width() // 2, box.top + 108)
            )

    def _draw_hud(self) -> None:
        """Draw a subtle translucent status/shortcut bar along the bottom."""
        bar_h = 28
        bar = pygame.Surface((self.win_width, bar_h), pygame.SRCALPHA)
        bar.fill((0, 0, 0, 125))
        self.screen.blit(bar, (0, self.win_height - bar_h))

        auto_hint = (
            "[A] Auto-Complete    "
            if (
                self.board.can_auto_complete()
                and not self.auto_completing
                and self.game_result is None
            )
            else ""
        )
        info = (
            f"{auto_hint}"
            f"[N] New Deal    "
            f"[F] Face: {self.theme.palette.name}    "
            f"[B] Back: {self.theme.card_back_label}    "
            f"[G] Table: {self.theme.background_label}"
        )
        if self._hud_font is not None:
            label = self._hud_font.render(info, True, (230, 232, 236))
            lx = (self.win_width - label.get_width()) // 2
            ly = self.win_height - bar_h + (bar_h - label.get_height()) // 2
            self.screen.blit(label, (lx, ly))

    def run(self, seed: int | None = None) -> None:
        """Start the main 60 FPS game loop."""
        self.start_new_deal(seed=seed)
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
