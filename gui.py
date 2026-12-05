"""Interactive Pygame board view for rendering, highlights, and drag."""

from dataclasses import dataclass

import pygame

from animation import AnimationManager
from board import TABLEAU_COLUMNS, Board
from card import Card, Suit
from card_renderer import CardRenderer
from rules import is_valid_tableau_sequence
from theme import (
    CARD_HEIGHT,
    CARD_WIDTH,
    COL_GAP,
    FACE_DOWN_OFFSET,
    FACE_UP_OFFSET,
    FPS,
    LEFT_MARGIN,
    TABLEAU_TOP,
    TOP_MARGIN,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    ThemeManager,
)


@dataclass
class Selection:
    """Represents a hovered, selected, or dragged card/stack on the board."""

    zone: str
    cards: list[Card]
    rect: pygame.Rect
    origin_positions: list[tuple[int, int]]
    col_index: int = -1
    card_index: int = -1
    suit: Suit | None = None


class SolitaireGUI:
    """Main Pygame window rendering piles, highlights, and card animations."""

    def __init__(self, board: Board | None = None) -> None:
        pygame.init()
        pygame.display.set_caption("Solitaire")
        self.screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
        self.clock = pygame.time.Clock()

        self.board = board if board is not None else Board()
        self.theme = ThemeManager()
        self.renderer = CardRenderer(self.theme)
        self.animations = AnimationManager()
        self._hud_font = pygame.font.SysFont("segoeui", 14)

        self.hovered: Selection | None = None
        self.selected: Selection | None = None
        self.dragging: bool = False
        self.drag_offset: tuple[int, int] = (0, 0)
        self.mouse_pos: tuple[int, int] = (0, 0)

    @staticmethod
    def col_x(col_index: int) -> int:
        """Return the screen x-coordinate for grid column col_index (0..6)."""
        return LEFT_MARGIN + col_index * (CARD_WIDTH + COL_GAP)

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
        raw_offsets = [
            FACE_UP_OFFSET if card.face_up else FACE_DOWN_OFFSET
            for card in column[:-1]
        ]
        total_span = sum(raw_offsets)
        max_span = WINDOW_HEIGHT - TABLEAU_TOP - CARD_HEIGHT - 38
        scale = min(1.0, max_span / total_span) if total_span > 0 else 1.0

        positions: list[tuple[int, int]] = [(x, TABLEAU_TOP)]
        current_y = float(TABLEAU_TOP)
        for step in raw_offsets:
            current_y += step * scale
            positions.append((x, int(round(current_y))))
        return positions

    def start_new_deal(self, seed: int | None = None) -> None:
        """Deal a fresh game and animate cards flying from stock to tableau."""
        self.animations.clear()
        self.selected = None
        self.hovered = None
        self.dragging = False
        self.board.deal_new_game(seed=seed)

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

    def hit_test(self, pos: tuple[int, int]) -> Selection | None:
        """Identify the topmost selectable card or sub-stack at pos."""
        # 1. Check tableau columns from topmost card down to base
        for col_idx in range(TABLEAU_COLUMNS):
            column = self.board.tableau[col_idx]
            positions = self.tableau_positions(col_idx)
            for card_idx in range(len(column) - 1, -1, -1):
                cx, cy = positions[card_idx]
                is_last = card_idx == len(column) - 1
                if is_last:
                    hit_h = CARD_HEIGHT
                else:
                    hit_h = positions[card_idx + 1][1] - cy
                card_rect = pygame.Rect(cx, cy, CARD_WIDTH, hit_h)
                if card_rect.collidepoint(pos):
                    sub_stack = column[card_idx:]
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

        # 2. Check waste top card
        wx, wy = self.waste_pos
        waste_rect = pygame.Rect(wx, wy, CARD_WIDTH, CARD_HEIGHT)
        if self.board.waste and waste_rect.collidepoint(pos):
            return Selection(
                zone="waste",
                cards=[self.board.waste[-1]],
                rect=waste_rect,
                origin_positions=[(wx, wy)],
            )

        # 3. Check foundations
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

        # 4. Check stock pile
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

    def get_legal_target_rects(self, sel: Selection) -> list[pygame.Rect]:
        """Return screen rectangles for all legal destinations of sel."""
        targets: list[pygame.Rect] = []
        if sel.zone == "stock":
            return targets

        if sel.zone == "waste":
            for suit in Suit:
                if self.board.can_move_waste_to_foundation(suit):
                    fx, fy = self.foundation_pos(suit)
                    targets.append(
                        pygame.Rect(fx, fy, CARD_WIDTH, CARD_HEIGHT)
                    )
            for col in range(TABLEAU_COLUMNS):
                if self.board.can_move_waste_to_tableau(col):
                    targets.append(self._tableau_target_rect(col))

        elif sel.zone == "tableau":
            col_len = len(self.board.tableau[sel.col_index])
            if sel.card_index == col_len - 1:
                for suit in Suit:
                    if self.board.can_move_tableau_to_foundation(
                        sel.col_index, suit
                    ):
                        fx, fy = self.foundation_pos(suit)
                        targets.append(
                            pygame.Rect(fx, fy, CARD_WIDTH, CARD_HEIGHT)
                        )
            for col in range(TABLEAU_COLUMNS):
                if self.board.can_move_tableau_to_tableau(
                    sel.col_index, sel.card_index, col
                ):
                    targets.append(self._tableau_target_rect(col))

        elif sel.zone == "foundation" and sel.suit is not None:
            for col in range(TABLEAU_COLUMNS):
                if self.board.can_move_foundation_to_tableau(sel.suit, col):
                    targets.append(self._tableau_target_rect(col))

        return targets

    def _tableau_target_rect(self, col_index: int) -> pygame.Rect:
        """Return highlight rectangle for the drop spot on col_index."""
        positions = self.tableau_positions(col_index)
        if not positions:
            return pygame.Rect(
                self.col_x(col_index), TABLEAU_TOP, CARD_WIDTH, CARD_HEIGHT
            )
        tx, ty = positions[-1]
        return pygame.Rect(tx, ty, CARD_WIDTH, CARD_HEIGHT)

    def handle_event(self, event: pygame.event.Event) -> bool:
        """Process a Pygame event. Return False if window should quit."""
        if event.type == pygame.QUIT:
            return False

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                return False
            if event.key == pygame.K_n:
                self.start_new_deal()
            elif event.key == pygame.K_f:
                self.theme.next_palette()
                self.renderer.invalidate_faces()
            elif event.key == pygame.K_b:
                self.theme.next_card_back()
                self.renderer.invalidate_back()
            elif event.key == pygame.K_g:
                self.theme.next_background()
                self.renderer.invalidate_background()

        elif event.type == pygame.MOUSEMOTION:
            self.mouse_pos = event.pos
            if not self.dragging and not self.animations.is_animating:
                self.hovered = self.hit_test(event.pos)

        elif (
            event.type == pygame.MOUSEBUTTONDOWN
            and event.button == 1
            and not self.animations.is_animating
        ):
            self.mouse_pos = event.pos
            hit = self.hit_test(event.pos)
            self.selected = hit
            if hit is not None and hit.cards:
                self.dragging = True
                ox, oy = hit.origin_positions[0]
                self.drag_offset = (event.pos[0] - ox, event.pos[1] - oy)

        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.dragging and self.selected is not None:
                self._animate_snap_back(self.selected)
            self.dragging = False

        return True

    def _animate_snap_back(self, sel: Selection) -> None:
        """Glide dragged cards smoothly back to their pile positions."""
        base_x = self.mouse_pos[0] - self.drag_offset[0]
        base_y = self.mouse_pos[1] - self.drag_offset[1]
        first_ox, first_oy = sel.origin_positions[0]

        for card, (ox, oy) in zip(sel.cards, sel.origin_positions):
            cur_x = base_x + (ox - first_ox)
            cur_y = base_y + (oy - first_oy)
            if (cur_x, cur_y) != (ox, oy):
                self.animations.schedule(
                    card=card,
                    start_pos=(cur_x, cur_y),
                    end_pos=(ox, oy),
                    duration=0.18,
                )

    def draw(self) -> None:
        """Render the complete board frame, highlights, and animations."""
        self.renderer.draw_background(self.screen)
        hidden_ids = self.animations.in_flight_card_ids()
        if self.dragging and self.selected is not None:
            hidden_ids.update(id(c) for c in self.selected.cards)

        self._draw_top_piles(hidden_ids)
        self._draw_tableau(hidden_ids)
        self._draw_highlights()
        self._draw_dragged_cards()
        self.animations.draw(self.renderer, self.screen)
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
        """Render hover, selection, and legal destination highlights."""
        if self.animations.is_animating:
            return

        active = self.selected if self.selected is not None else self.hovered
        if active is None:
            return

        targets = self.get_legal_target_rects(active)
        for target_rect in targets:
            self.renderer.draw_highlight(self.screen, target_rect, "target")

        if not self.dragging:
            if self.selected is not None:
                style = "selected"
            elif targets:
                style = "movable"
            else:
                style = "hover"
            self.renderer.draw_highlight(self.screen, active.rect, style)

    def _draw_dragged_cards(self) -> None:
        """Render cards currently being dragged under the mouse cursor."""
        if not self.dragging or self.selected is None:
            return

        base_x = self.mouse_pos[0] - self.drag_offset[0]
        base_y = self.mouse_pos[1] - self.drag_offset[1]
        first_ox, first_oy = self.selected.origin_positions[0]

        for card, (ox, oy) in zip(
            self.selected.cards, self.selected.origin_positions
        ):
            pos = (base_x + (ox - first_ox), base_y + (oy - first_oy))
            self.renderer.draw_card(self.screen, card, pos, elevated=True)

        last_ox, last_oy = self.selected.origin_positions[-1]
        drag_rect = pygame.Rect(
            base_x,
            base_y,
            CARD_WIDTH,
            (last_oy - first_oy) + CARD_HEIGHT,
        )
        self.renderer.draw_highlight(self.screen, drag_rect, "selected")

    def _draw_hud(self) -> None:
        """Draw a subtle translucent status/shortcut bar along the bottom."""
        bar_h = 28
        bar = pygame.Surface((WINDOW_WIDTH, bar_h), pygame.SRCALPHA)
        bar.fill((0, 0, 0, 125))
        self.screen.blit(bar, (0, WINDOW_HEIGHT - bar_h))

        info = (
            f"[N] New Deal    "
            f"[F] Face: {self.theme.palette.name}    "
            f"[B] Back: {self.theme.card_back_label}    "
            f"[G] Table: {self.theme.background_label}"
        )
        if self._hud_font is not None:
            label = self._hud_font.render(info, True, (230, 232, 236))
            self.screen.blit(
                label,
                (
                    (WINDOW_WIDTH - label.get_width()) // 2,
                    WINDOW_HEIGHT - bar_h + (bar_h - label.get_height()) // 2,
                ),
            )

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
            self.animations.update(dt)
            self.draw()
            pygame.display.flip()
        pygame.quit()
