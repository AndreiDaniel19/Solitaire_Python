"""Interactive Pygame board view with click auto-move and drag-and-drop."""

import ctypes
from dataclasses import dataclass
import math
import os
from pathlib import Path

import pygame

from animation import AnimationManager
from board import (
    TABLEAU_COLUMNS,
    VALID_DRAW_COUNTS,
    Board,
    MoveKind,
    MoveRecord,
)
from bomba_ui import (
    GOLD_LIGHT,
    GOLD_SPECULAR,
    TEXT_CREAM,
    TEXT_MIST,
    BombaLayout,
    BombaUI,
    ThemeMenuRects,
)
from card import Card, Suit
from card_renderer import CardRenderer
from deck import DeckOrder
from persistence import (
    VALID_ANIMATION_SPEEDS,
    GameSettings,
    HighScoreEntry,
    PersistenceManager,
    SavedSessionSlot,
    apply_session_data,
    build_session_slot,
    restore_active_game,
    update_high_scores,
)
from rules import is_valid_tableau_sequence
from scoring import GameSession, GameTimer, ScoreTracker
from theme import (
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
UNDO_REDO_DURATION = 0.16
STOCK_DRAW_STAGGER = 0.035
HINT_DISPLAY_DURATION = 2.4
SESSIONS_PER_PAGE = 4


@dataclass
class _SavesModalRects:
    """Layout rectangles for the multi-slot Saved Sessions Manager modal."""

    box: pygame.Rect
    name_input: pygame.Rect
    create_btn: pygame.Rect
    row_rects: list[pygame.Rect]
    load_btns: list[pygame.Rect]
    update_btns: list[pygame.Rect]
    delete_btns: list[pygame.Rect]
    slot_indices: list[int]
    back_btn: pygame.Rect
    close_btn: pygame.Rect
    prev_btn: pygame.Rect | None = None
    next_btn: pygame.Rect | None = None
    page: int = 0
    page_count: int = 1


def _get_work_area() -> tuple[int, int, int, int]:
    """Return Windows desktop work area (left, top, right, bottom)."""
    if os.name == "nt":
        try:
            work = (ctypes.c_long * 4)()
            if ctypes.windll.user32.SystemParametersInfoW(
                48, 0, ctypes.byref(work), 0
            ):
                return (work[0], work[1], work[2], work[3])
        except Exception:
            pass
    return (0, 0, WINDOW_WIDTH, WINDOW_HEIGHT + 48)


def _default_restored_size() -> tuple[int, int]:
    """Return a comfortable centered windowed size inside the work area."""
    wl, wt, wr, wb = _get_work_area()
    work_w = max(MIN_WINDOW_WIDTH, wr - wl)
    work_h = max(MIN_WINDOW_HEIGHT, wb - wt)
    max_w = max(MIN_WINDOW_WIDTH, work_w - 80)
    max_h = max(MIN_WINDOW_HEIGHT, work_h - 76)
    target_w = max(MIN_WINDOW_WIDTH, min(max_w, int(work_w * 0.82)))
    target_h = max(MIN_WINDOW_HEIGHT, min(max_h, int(work_h * 0.80)))
    return (target_w, target_h)


def _center_window_in_work_area() -> None:
    """Center the outer Win32 window frame strictly inside the work area."""
    if os.name != "nt" or os.environ.get("SDL_VIDEODRIVER") == "dummy":
        return
    try:
        u32 = ctypes.windll.user32
        hwnd = pygame.display.get_wm_info().get("window")
        if not hwnd:
            return
        wl, wt, wr, wb = _get_work_area()
        rect = (ctypes.c_long * 4)()
        if u32.GetWindowRect(hwnd, ctypes.byref(rect)):
            outer_w = rect[2] - rect[0]
            outer_h = rect[3] - rect[1]
            nx = wl + max(0, ((wr - wl) - outer_w) // 2)
            ny = wt + max(0, ((wb - wt) - outer_h) // 2)
            u32.SetWindowPos(hwnd, 0, nx, ny, 0, 0, 0x0005)
    except Exception:
        pass


def _is_window_maximized() -> bool:
    """Return True if the Win32 window currently has WS_MAXIMIZE state."""
    if os.name != "nt" or os.environ.get("SDL_VIDEODRIVER") == "dummy":
        return False
    try:
        hwnd = pygame.display.get_wm_info().get("window")
        if hwnd:
            return bool(ctypes.windll.user32.IsZoomed(hwnd))
    except Exception:
        pass
    return False


def _init_display_window() -> tuple[
    pygame.Surface, int, int, tuple[int, int]
]:
    """Create a centered resizable window, then maximize cleanly on launch."""
    headless = os.environ.get("SDL_VIDEODRIVER") == "dummy"
    if not headless and os.name == "nt":
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    pygame.init()
    pygame.display.set_caption(
        "Solitaire • Royal Archives — A 'Bomba' Production"
    )

    if headless:
        screen = pygame.display.set_mode(
            (WINDOW_WIDTH, WINDOW_HEIGHT),
            pygame.RESIZABLE,
        )
        return (
            screen,
            WINDOW_WIDTH,
            WINDOW_HEIGHT,
            (MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT),
        )

    restored_w, restored_h = _default_restored_size()
    screen = pygame.display.set_mode(
        (restored_w, restored_h), pygame.RESIZABLE
    )
    _center_window_in_work_area()

    win_w, win_h = restored_w, restored_h
    if os.name == "nt":
        try:
            hwnd = pygame.display.get_wm_info().get("window")
            if hwnd:
                ctypes.windll.user32.ShowWindow(hwnd, 3)
                pygame.event.pump()
                surf = pygame.display.get_surface()
                if surf is not None:
                    screen = surf
                aw, ah = screen.get_size()
                if aw >= MIN_WINDOW_WIDTH and ah >= MIN_WINDOW_HEIGHT:
                    win_w, win_h = aw, ah
        except Exception:
            pass
    return (screen, win_w, win_h, (restored_w, restored_h))


@dataclass(frozen=True)
class _UiState:
    """Snapshot of GUI-level cycle and dialog flags before a move."""

    unseen_stock_cards: int
    stock_exhausted: bool
    auto_complete_dismissed: bool
    seen_stock_ids: frozenset[int]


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

    def __init__(
        self,
        board: Board | None = None,
        *,
        save_path: Path | None = None,
    ) -> None:
        (
            self.screen,
            self.win_width,
            self.win_height,
            self._windowed_size,
        ) = _init_display_window()
        self._is_fullscreen: bool = False
        self.clock = pygame.time.Clock()

        self.board = board if board is not None else Board()
        self.theme = ThemeManager()
        self.renderer = CardRenderer(self.theme)
        self.chrome = BombaUI()
        self.animations = AnimationManager()
        self.persistence = PersistenceManager(save_path)
        self.settings = GameSettings(
            draw_count=self.board.draw_count,
            deck_order=self.board.deck_order.value,
        )
        self.high_scores: list[HighScoreEntry] = []
        self.saved_sessions: list[SavedSessionSlot] = []
        self.active_slot_id: str | None = None

        self._hud_font = pygame.font.SysFont("segoeui", 14)
        self._hud_label_font = pygame.font.SysFont("segoeui", 11, bold=True)
        self._hud_value_font = pygame.font.SysFont("segoeui", 16, bold=True)
        self._popup_score_font = pygame.font.SysFont("segoeui", 17, bold=True)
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
        self._seen_stock_ids: set[int] = {
            id(c) for c in self.board.waste
        }
        self._ui_undo_stack: list[_UiState] = []
        self._ui_redo_stack: list[_UiState] = []
        self._loss_suppressed: bool = False
        self._pressed_ui_btn: str | None = None
        self._pending_draw_count: int | None = None
        self._pending_deck_order: DeckOrder | None = None
        self._show_session_modal: bool = False
        self._show_rules_modal: bool = False
        self._show_settings_modal: bool = False
        self._show_saves_modal: bool = False
        self._saves_page: int = 0
        self._save_name_text: str = ""
        self._save_name_focused: bool = False
        self._theme_menu_page: str | None = None
        self._theme_subpage: int = 0
        self._hint_rects: tuple[pygame.Rect, pygame.Rect] | None = None
        self._hint_timer: float = 0.0
        self._status_toast: str | None = None
        self._status_toast_timer: float = 0.0
        self._restored_active_game: bool = False
        self.timer = GameTimer()
        self.scorer = ScoreTracker()
        self.session = GameSession(self.timer, self.scorer)
        self.session.current_draw_count = self.board.draw_count
        self._initial_board_snapshot: Board | None = (
            self.board._clone() if self._has_dealt_cards() else None
        )
        if self.persistence.enabled and board is None:
            self._load_persisted_state(restore_board=True)
        self._reset_stock_cycle()
        self._refresh_game_result()

    def _show_toast(self, message: str, duration: float = 2.0) -> None:
        """Display a brief non-blocking confirmation message on screen."""
        self._status_toast = message
        self._status_toast_timer = duration

    def _sync_settings_from_runtime(self) -> None:
        """Mirror current draw count, deck order, and theme into settings."""
        self.settings.draw_count = self.board.draw_count
        self.settings.deck_order = self.board.deck_order.value
        self.settings.palette_index = self.theme.palette_index
        self.settings.background_index = self.theme.background_index
        self.settings.back_index = self.theme.back_index

    def apply_settings(
        self,
        settings: GameSettings,
        *,
        sync_board_rules: bool = True,
    ) -> None:
        """Apply GameSettings to animations, theme selection, and board."""
        self.settings = settings
        self.animations.speed_scale = settings.speed_scale
        if self.theme.select_palette_index(settings.palette_index):
            self.renderer.invalidate_faces()
        if self.theme.select_background_index(settings.background_index):
            self.renderer.invalidate_background()
        if self.theme.select_card_back_index(settings.back_index):
            self.renderer.invalidate_back()
        if sync_board_rules:
            self.board.set_deck_order(settings.deck_order_enum)
            if not self._has_dealt_cards():
                self.board.set_draw_count(settings.draw_count)
                self.session.current_draw_count = settings.draw_count
        if not settings.auto_complete_prompt:
            self.show_auto_complete_prompt = False

    def save_state(self) -> bool:
        """Persist settings, high scores, session slots, and active board."""
        if not self.persistence.enabled:
            return False
        self._sync_settings_from_runtime()
        return self.persistence.save(
            settings=self.settings,
            high_scores=self.high_scores,
            session=self.session,
            board=self.board,
            seen_stock_ids=self._seen_stock_ids,
            saved_sessions=self.saved_sessions,
            active_slot_id=self.active_slot_id,
            auto_complete_dismissed=self.auto_complete_dismissed,
            initial_snapshot=self._initial_board_snapshot,
        )

    def _load_persisted_state(self, *, restore_board: bool = True) -> bool:
        """Load saved settings, high scores, slots, session, and board."""
        loaded = self.persistence.load()
        if loaded is None:
            return False
        self.high_scores = list(loaded.high_scores)
        self.saved_sessions = list(loaded.saved_sessions)
        self.active_slot_id = loaded.active_slot_id
        self.apply_settings(loaded.settings, sync_board_rules=True)
        apply_session_data(self.session, loaded.session_data)

        self._restored_active_game = False
        if restore_board and loaded.active_game_data is not None:
            restored = restore_active_game(
                loaded.active_game_data, self.board, self.session
            )
            if restored is not None:
                seen_ids, dismissed, snap = restored
                self._seen_stock_ids = seen_ids
                self.auto_complete_dismissed = dismissed
                self._initial_board_snapshot = snap
                self._ui_undo_stack.clear()
                self._ui_redo_stack.clear()
                self._loss_suppressed = False
                self._restored_active_game = True
                self._reset_stock_cycle()
                self._refresh_game_result()
        return True

    def _next_default_session_name(self) -> str:
        """Generate the next unused 'Session N' label for quick saving."""
        existing = {slot.name.lower() for slot in self.saved_sessions}
        index = 1
        while f"session {index}" in existing:
            index += 1
        return f"Session {index}"

    def open_saves_modal(self) -> None:
        """Open the interactive multi-session Save / Load / Delete manager."""
        if self.auto_completing:
            return
        self._pointer_down = False
        self.dragging = False
        self.selected = None
        self.hovered = None
        self._pressed_ui_btn = None
        self._show_session_modal = False
        self._show_rules_modal = False
        self._show_settings_modal = False
        self._theme_menu_page = None
        self._clear_hint()
        self._saves_page = 0
        self._save_name_text = self._next_default_session_name()
        self._save_name_focused = False
        self._show_saves_modal = True

    def create_saved_session(
        self,
        name: str | None = None,
    ) -> SavedSessionSlot | None:
        """Snapshot current session and board into a new named save slot."""
        if not self.persistence.enabled:
            return None
        chosen = (
            name.strip()
            if isinstance(name, str) and name.strip()
            else self._next_default_session_name()
        )
        slot = build_session_slot(
            name=chosen,
            board=self.board,
            session=self.session,
            seen_stock_ids=self._seen_stock_ids,
            auto_complete_dismissed=self.auto_complete_dismissed,
            initial_snapshot=self._initial_board_snapshot,
        )
        self.saved_sessions.insert(0, slot)
        self.active_slot_id = slot.slot_id
        self._saves_page = 0
        self._save_name_text = self._next_default_session_name()
        self._save_name_focused = False
        self.save_state()
        self._show_toast(f"Saved '{slot.name}'!")
        return slot

    def overwrite_saved_session(self, slot_id: str) -> bool:
        """Update an existing saved session slot with current game state."""
        if not self.persistence.enabled:
            return False
        target_idx = next(
            (
                i
                for i, s in enumerate(self.saved_sessions)
                if s.slot_id == slot_id
            ),
            -1,
        )
        if target_idx < 0:
            return False
        existing = self.saved_sessions.pop(target_idx)
        updated = build_session_slot(
            name=existing.name,
            board=self.board,
            session=self.session,
            seen_stock_ids=self._seen_stock_ids,
            slot_id=existing.slot_id,
            auto_complete_dismissed=self.auto_complete_dismissed,
            initial_snapshot=self._initial_board_snapshot,
        )
        self.saved_sessions.insert(0, updated)
        self.active_slot_id = updated.slot_id
        self._saves_page = 0
        self.save_state()
        self._show_toast(f"Updated '{updated.name}'!")
        return True

    def load_session_slot(self, slot_id: str) -> bool:
        """Load a specific saved session slot's stats and board state."""
        slot = next(
            (s for s in self.saved_sessions if s.slot_id == slot_id),
            None,
        )
        if slot is None:
            self._show_toast("Saved session not found.")
            return False

        self.animations.clear()
        self.selected = None
        self.hovered = None
        self._pointer_down = False
        self.dragging = False
        self.show_auto_complete_prompt = False
        self._pending_draw_count = None
        self._pending_deck_order = None
        self._clear_hint()

        apply_session_data(self.session, slot.session_data)
        restored_ok = False
        if slot.active_game_data is not None:
            restored = restore_active_game(
                slot.active_game_data, self.board, self.session
            )
            if restored is not None:
                seen_ids, dismissed, snap = restored
                self._seen_stock_ids = seen_ids
                self.auto_complete_dismissed = dismissed
                self._initial_board_snapshot = snap
                restored_ok = True

        if not restored_ok:
            self.board.reset()
            self.board.set_draw_count(slot.draw_count)
            try:
                self.board.set_deck_order(DeckOrder(slot.deck_order))
            except ValueError:
                self.board.set_deck_order(DeckOrder.RANDOM)
            self.timer.reset()
            self.scorer.reset()
            self._seen_stock_ids = set()
            self.auto_complete_dismissed = False
            self._initial_board_snapshot = None

        self._ui_undo_stack.clear()
        self._ui_redo_stack.clear()
        self._loss_suppressed = False
        self.active_slot_id = slot.slot_id
        self._show_saves_modal = False
        self._show_settings_modal = False
        self._show_session_modal = False
        self._reset_stock_cycle()
        self._refresh_game_result()
        self.save_state()
        self._show_toast(f"Loaded '{slot.name}'!")
        return True

    def delete_session_slot(self, slot_id: str) -> bool:
        """Remove a saved session slot from the list and persist changes."""
        target_idx = next(
            (
                i
                for i, s in enumerate(self.saved_sessions)
                if s.slot_id == slot_id
            ),
            -1,
        )
        if target_idx < 0:
            return False
        removed = self.saved_sessions.pop(target_idx)
        if self.active_slot_id == slot_id:
            self.active_slot_id = None
        max_page = max(
            0, math.ceil(len(self.saved_sessions) / SESSIONS_PER_PAGE) - 1
        )
        self._saves_page = min(self._saves_page, max_page)
        self._save_name_text = self._next_default_session_name()
        self.save_state()
        self._show_toast(f"Deleted '{removed.name}'.")
        return True

    def load_saved_game(self) -> bool:
        """Reload persisted session and active game state onto the table."""
        self.animations.clear()
        self.selected = None
        self.hovered = None
        self._pointer_down = False
        self.dragging = False
        self.show_auto_complete_prompt = False
        self._pending_draw_count = None
        self._pending_deck_order = None
        self._clear_hint()
        if not self._load_persisted_state(restore_board=True):
            self._show_toast("No saved session found on disk.")
            return False
        self._show_settings_modal = False
        self._reset_stock_cycle()
        self._refresh_game_result()
        self._show_toast("Saved session loaded!")
        return True

    def toggle_fullscreen(self) -> None:
        """Toggle fullscreen; exiting restores a centered resizable window."""
        if os.environ.get("SDL_VIDEODRIVER") == "dummy":
            return
        self._is_fullscreen = not self._is_fullscreen
        if self._is_fullscreen:
            if not _is_window_maximized():
                wl, wt, wr, wb = _get_work_area()
                max_w = max(MIN_WINDOW_WIDTH, (wr - wl) - 80)
                max_h = max(MIN_WINDOW_HEIGHT, (wb - wt) - 76)
                if self.win_width <= max_w and self.win_height <= max_h:
                    self._windowed_size = (self.win_width, self.win_height)
            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            wl, wt, wr, wb = _get_work_area()
            max_w = max(MIN_WINDOW_WIDTH, (wr - wl) - 80)
            max_h = max(MIN_WINDOW_HEIGHT, (wb - wt) - 76)
            rw = max(MIN_WINDOW_WIDTH, min(max_w, self._windowed_size[0]))
            rh = max(MIN_WINDOW_HEIGHT, min(max_h, self._windowed_size[1]))
            self._windowed_size = (rw, rh)
            self.screen = pygame.display.set_mode((rw, rh), pygame.RESIZABLE)
            _center_window_in_work_area()
        self.win_width, self.win_height = self.screen.get_size()
        self.hovered = None
        self.renderer.invalidate_background()

    def _layout(self) -> BombaLayout:
        """Compute current responsive 3D Bomba Royal Archives rectangles."""
        lay = self.chrome.compute_layout(self.win_width, self.win_height)
        self.renderer.set_card_size(lay.card_w, lay.card_h)
        return lay

    @property
    def card_w(self) -> int:
        """Return active dynamically scaled card width in pixels."""
        return self.renderer.card_w

    @property
    def card_h(self) -> int:
        """Return active dynamically scaled card height in pixels."""
        return self.renderer.card_h

    def _grid_metrics(self) -> tuple[int, float]:
        """Return (left_margin, col_gap) strictly inside the 3D velvet well."""
        layout = self._layout()
        cw = layout.card_w
        felt = layout.felt_rect
        felt_target = max(7 * cw + 6 * MIN_COL_GAP, int(felt.width * 0.90))
        usable_w = min(felt.width, felt_target)
        raw_gap = (usable_w - 7 * cw) / 6.0
        col_gap = min(max(raw_gap, float(MIN_COL_GAP)), float(MAX_COL_GAP))
        total_w = int(round(7 * cw + 6 * col_gap))
        left_margin = max(felt.left, felt.centerx - total_w // 2)
        return (left_margin, col_gap)

    def col_x(self, col_index: int) -> int:
        """Return the screen x-coordinate for grid column col_index (0..6)."""
        left_margin, col_gap = self._grid_metrics()
        cw = self.card_w
        return int(round(left_margin + col_index * (cw + col_gap)))

    @property
    def top_margin(self) -> int:
        """Return vertical top margin aligned to the sunken 3D velvet edge."""
        return self._layout().felt_rect.top

    @property
    def tableau_top(self) -> int:
        """Return vertical y-coordinate where the seven tableau piles start."""
        lay = self._layout()
        row_gap = max(10, int(round(lay.felt_rect.height * 0.036)))
        return lay.felt_rect.top + lay.card_h + row_gap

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
        step = max(14, int(round(self.card_w * 0.26)))
        fan_count = min(len(self.board.waste), self.board.draw_count)
        return [(wx + idx * step, wy) for idx in range(fan_count)]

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

        lay = self._layout()
        x = self.col_x(col_index)
        tab_top = self.tableau_top
        upper = column[:-1]
        down_count = sum(1 for card in upper if not card.face_up)
        up_count = len(upper) - down_count

        max_span = max(
            18,
            lay.felt_rect.bottom - tab_top - lay.card_h,
        )
        scale_r = lay.card_h / 110.0
        down_step = float(FACE_DOWN_OFFSET) * scale_r
        up_step = float(FACE_UP_OFFSET) * scale_r
        min_down = float(MIN_FACE_DOWN_OFFSET) * scale_r

        needed = down_count * down_step + up_count * up_step
        if needed > max_span and down_count > 0:
            target_down = (max_span - up_count * up_step) / down_count
            down_step = max(min_down, target_down)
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
        self._pending_deck_order = None
        self._show_session_modal = False
        self._show_rules_modal = False
        self._show_settings_modal = False
        self._show_saves_modal = False
        self._theme_menu_page = None
        self._clear_hint()
        self._initial_board_snapshot = None
        resolved_seed = self.session.begin_round(
            seed=seed,
            draw_count=self.board.draw_count,
        )
        for suit in Suit:
            self._foundation_pulses[suit] = 0.0
        actual_seed = self.board.deal_new_game(seed=resolved_seed)
        self.session.current_seed = actual_seed
        if actual_seed is None:
            self._initial_board_snapshot = self.board._clone()
        self._seen_stock_ids = {id(c) for c in self.board.waste}
        self._reset_stock_cycle()
        self._refresh_game_result()
        self.save_state()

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
            self._pending_deck_order = None
            self._show_session_modal = False
            self._show_rules_modal = False
            self._show_settings_modal = False
            self._clear_hint()
            self.session.begin_round(draw_count=self.board.draw_count)
            self.session.current_seed = None
            restored = self._initial_board_snapshot._clone()
            self.board.reset()
            self.board.stock = restored.stock
            self.board.waste = restored.waste
            self.board.foundations = restored.foundations
            self.board.tableau = restored.tableau
            self._seen_stock_ids = {id(c) for c in self.board.waste}
            self._reset_stock_cycle()
            self._refresh_game_result()
            self.save_state()
            return True
        return False

    def _has_unseen_stock(self) -> bool:
        """Return True if any card in stock has never been flipped face-up."""
        return any(
            id(c) not in self._seen_stock_ids for c in self.board.stock
        )

    def _reset_stock_cycle(self) -> None:
        """Refresh unseen stock count and end immediately if already seen."""
        self._seen_stock_ids.update(id(c) for c in self.board.waste)
        self._unseen_stock_cards = sum(
            1 for c in self.board.stock if id(c) not in self._seen_stock_ids
        )
        if (
            self._unseen_stock_cards == 0
            and bool(self._seen_stock_ids)
            and self.board.is_lost()
        ):
            self._stock_exhausted = True
        else:
            self._stock_exhausted = False

    def _refresh_game_result(self) -> None:
        """Update win/loss status after board state changes."""
        if self.board.is_won():
            was_won = (
                self.game_result == "win" or self.session._round_won_recorded
            )
            self.game_result = "win"
            self.show_auto_complete_prompt = False
            self.timer.stop()
            final_pts = self.session.record_win()
            if not was_won:
                self.high_scores, is_top = update_high_scores(
                    self.high_scores,
                    score=final_pts,
                    elapsed=self.timer.elapsed,
                    moves=self.scorer.moves,
                    draw_count=self.board.draw_count,
                )
                if is_top:
                    self.session.is_new_best = True
                self.animations.spawn_victory_burst(
                    self.win_width, self.win_height
                )
                self.save_state()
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
            and not self._show_rules_modal
            and not self._show_settings_modal
            and not self._show_saves_modal
            and self._theme_menu_page is None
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
        """Open New Deal modal allowing draw-count & deck-order selection."""
        if self.auto_completing:
            return
        self._pointer_down = False
        self.dragging = False
        self.selected = None
        self.hovered = None
        self._pressed_ui_btn = None
        self._show_session_modal = False
        self._show_rules_modal = False
        self._show_settings_modal = False
        self._show_saves_modal = False
        self._theme_menu_page = None
        self._clear_hint()
        self._pending_draw_count = self.board.draw_count
        self._pending_deck_order = self.board.deck_order

    def confirm_new_deal_dialog(self) -> None:
        """Apply chosen draw count and deck order from modal and deal cards."""
        if self._pending_draw_count is None:
            return
        chosen = self._pending_draw_count
        chosen_order = self._pending_deck_order or self.board.deck_order
        self._pending_draw_count = None
        self._pending_deck_order = None
        self.board.set_draw_count(chosen)
        self.board.set_deck_order(chosen_order)
        self.settings.draw_count = chosen
        self.settings.deck_order = chosen_order.value
        self.start_new_deal()

    def open_settings_modal(self) -> None:
        """Open the Game Settings & Persistence configuration modal."""
        if self.auto_completing:
            return
        self._pointer_down = False
        self.dragging = False
        self.selected = None
        self.hovered = None
        self._pressed_ui_btn = None
        self._show_session_modal = False
        self._show_rules_modal = False
        self._show_saves_modal = False
        self._theme_menu_page = None
        self._clear_hint()
        self._show_settings_modal = True

    def _capture_ui_state(self) -> _UiState:
        """Capture current GUI cycle and prompt flags before a move."""
        return _UiState(
            unseen_stock_cards=self._unseen_stock_cards,
            stock_exhausted=self._stock_exhausted,
            auto_complete_dismissed=self.auto_complete_dismissed,
            seen_stock_ids=frozenset(self._seen_stock_ids),
        )

    def _apply_ui_state(self, state: _UiState) -> None:
        """Restore GUI cycle and prompt flags from a saved snapshot."""
        self._unseen_stock_cards = state.unseen_stock_cards
        self._stock_exhausted = state.stock_exhausted
        self.auto_complete_dismissed = state.auto_complete_dismissed
        self._seen_stock_ids = set(state.seen_stock_ids)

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

    def _move_popup_anchor(self, record: MoveRecord) -> tuple[int, int]:
        """Return center (x, y) anchor for a floating score delta popup."""
        cw = self.card_w
        if (
            record.kind
            in (
                MoveKind.WASTE_TO_FOUNDATION,
                MoveKind.TABLEAU_TO_FOUNDATION,
            )
            and record.target_suit is not None
        ):
            fx, fy = self.foundation_pos(record.target_suit)
            return (fx + cw // 2, fy + 16)
        if record.kind in (
            MoveKind.WASTE_TO_TABLEAU,
            MoveKind.TABLEAU_TO_TABLEAU,
            MoveKind.FOUNDATION_TO_TABLEAU,
        ) and 0 <= record.target_col < TABLEAU_COLUMNS:
            positions = self.tableau_positions(record.target_col)
            tx, ty = (
                positions[-1]
                if positions
                else (self.col_x(record.target_col), self.tableau_top)
            )
            return (tx + cw // 2, ty + 16)
        sx, sy = self.stock_pos
        return (sx + cw // 2, sy + 16)

    def undo_move(self) -> bool:
        """Revert the last move with reverse card flight animation."""
        if not self.can_undo_ui:
            return False

        was_loss = self.game_result == "loss"
        self.animations.clear()
        self._clear_hint()
        self._pointer_down = False
        self.dragging = False
        self.selected = None
        self.hovered = None
        self.show_auto_complete_prompt = False
        self._pending_draw_count = None
        self._pending_deck_order = None

        record = self.board.undo_stack[-1]
        starts = self._record_target_positions(record)

        self._stock_exhausted = False
        redo_ui = self._capture_ui_state()
        undone = self.board.undo()
        if undone is not None:
            delta = self.scorer.record_undo(undone)
            if delta != 0:
                self.animations.spawn_score_popup(
                    delta, self._move_popup_anchor(undone)
                )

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
        self._clear_hint()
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
            delta = self.scorer.record_redo(redone, self.board.draw_count)
            self.session.mark_move_made()
            self.timer.start()
            if delta != 0:
                self.animations.spawn_score_popup(
                    delta, self._move_popup_anchor(redone)
                )
            if (
                redone.flipped_source_top
                and 0 <= redone.source_col < TABLEAU_COLUMNS
            ):
                col = self.board.tableau[redone.source_col]
                if col:
                    pos = self.tableau_positions(redone.source_col)[-1]
                    self.animations.schedule_flip(col[-1], pos)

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
        """Return screen rectangles for the bottom dock action buttons."""
        return dict(self._layout().dock_btns)

    def _session_pill_rect(self) -> pygame.Rect:
        """Return the clickable STATISTICS dock button rectangle."""
        return self._layout().dock_btns["statistics"]

    def _theme_dialog_rects(self) -> ThemeMenuRects:
        """Compute active 2-step Themes & Customization modal rectangles."""
        page = self._theme_menu_page or "hub"
        if page == "tables":
            cnt = len(self.theme.backgrounds)
        elif page == "backs":
            cnt = len(self.theme.card_backs)
        elif page == "faces":
            cnt = len(self.theme.palettes)
        else:
            cnt = 3
        rects = self.chrome.compute_theme_menu_rects(
            self.win_width,
            self.win_height,
            page,
            cnt,
            subpage=self._theme_subpage,
        )
        self._theme_subpage = rects.subpage
        return rects

    def open_themes_menu(self) -> None:
        """Open Step 1 (3 categories) of the Themes & Customization Menu."""
        if self.auto_completing:
            return
        self._pointer_down = False
        self.dragging = False
        self.selected = None
        self.hovered = None
        self._pressed_ui_btn = None
        self._show_session_modal = False
        self._show_rules_modal = False
        self._show_settings_modal = False
        self._show_saves_modal = False
        self._theme_menu_page = "hub"
        self._theme_subpage = 0

    def _saves_dialog_rects(self) -> _SavesModalRects:
        """Compute hit rectangles for the Saved Sessions Manager modal."""
        bw = min(616, self.win_width - 36)
        bh = min(464, self.win_height - 24)
        box = pygame.Rect(0, 0, bw, bh)
        box.center = (self.win_width // 2, self.win_height // 2)

        top_y = box.top + 58
        create_w = 142
        gap = 12
        inp_w = bw - 48 - create_w - gap
        name_inp = pygame.Rect(box.left + 24, top_y, inp_w, 34)
        create_btn = pygame.Rect(name_inp.right + gap, top_y, create_w, 34)

        total_slots = len(self.saved_sessions)
        page_count = max(1, math.ceil(total_slots / SESSIONS_PER_PAGE))
        cur_page = max(0, min(self._saves_page, page_count - 1))
        self._saves_page = cur_page
        start_i = cur_page * SESSIONS_PER_PAGE
        end_i = min(total_slots, start_i + SESSIONS_PER_PAGE)
        indices = list(range(start_i, end_i))

        list_top = box.top + 102
        list_bot = box.bottom - 58
        row_gap = 8
        row_h = max(
            54,
            (list_bot - list_top - (SESSIONS_PER_PAGE - 1) * row_gap)
            // SESSIONS_PER_PAGE,
        )
        row_w = bw - 48

        row_rects: list[pygame.Rect] = []
        load_btns: list[pygame.Rect] = []
        update_btns: list[pygame.Rect] = []
        delete_btns: list[pygame.Rect] = []
        for pos_i in range(len(indices)):
            ry = list_top + pos_i * (row_h + row_gap)
            rr = pygame.Rect(box.left + 24, ry, row_w, row_h)
            row_rects.append(rr)
            by = rr.centery - 15
            del_r = pygame.Rect(rr.right - 10 - 72, by, 72, 30)
            upd_r = pygame.Rect(del_r.left - 8 - 76, by, 76, 30)
            lod_r = pygame.Rect(upd_r.left - 8 - 72, by, 72, 30)
            load_btns.append(lod_r)
            update_btns.append(upd_r)
            delete_btns.append(del_r)

        nav_y = box.bottom - 46
        if page_count > 1:
            back_btn = pygame.Rect(box.left + 24, nav_y, 124, 34)
            prev_btn: pygame.Rect | None = pygame.Rect(
                box.centerx - 118, nav_y + 1, 74, 32
            )
            next_btn: pygame.Rect | None = pygame.Rect(
                box.centerx + 44, nav_y + 1, 74, 32
            )
            close_btn = pygame.Rect(box.right - 24 - 118, nav_y, 118, 34)
        else:
            prev_btn = None
            next_btn = None
            back_btn = pygame.Rect(0, 0, 146, 36)
            close_btn = pygame.Rect(0, 0, 140, 36)
            tot_w = back_btn.width + 16 + close_btn.width
            bx = box.centerx - tot_w // 2
            back_btn.topleft = (bx, nav_y)
            close_btn.topleft = (back_btn.right + 16, nav_y)

        return _SavesModalRects(
            box=box,
            name_input=name_inp,
            create_btn=create_btn,
            row_rects=row_rects,
            load_btns=load_btns,
            update_btns=update_btns,
            delete_btns=delete_btns,
            slot_indices=indices,
            back_btn=back_btn,
            close_btn=close_btn,
            prev_btn=prev_btn,
            next_btn=next_btn,
            page=cur_page,
            page_count=page_count,
        )

    def _settings_dialog_rects(
        self,
    ) -> tuple[
        pygame.Rect,
        dict[str, dict[str | int | bool, pygame.Rect]],
        pygame.Rect,
        pygame.Rect,
        pygame.Rect,
    ]:
        """Return (box, row_options, save_btn, load_btn, close_btn) rects."""
        bw = min(564, self.win_width - 36)
        bh = min(404, self.win_height - 28)
        box = pygame.Rect(0, 0, bw, bh)
        box.center = (self.win_width // 2, self.win_height // 2)

        row_specs: list[tuple[str, list[str | int | bool]]] = [
            ("draw_count", [1, 2, 3]),
            ("deck_order", [o.value for o in DeckOrder]),
            ("animation_speed", list(VALID_ANIMATION_SPEEDS)),
            ("auto_complete_prompt", [True, False]),
            ("drop_highlights", [True, False]),
        ]
        controls_left = box.left + 216
        controls_w = box.right - 26 - controls_left
        row_top = box.top + 68
        row_step = 50
        opt_h = 32
        opt_gap = 10

        options: dict[str, dict[str | int | bool, pygame.Rect]] = {}
        for row_idx, (key, values) in enumerate(row_specs):
            count = len(values)
            btn_w = (controls_w - (count - 1) * opt_gap) // count
            ry = row_top + row_idx * row_step
            row_map: dict[str | int | bool, pygame.Rect] = {}
            for col_idx, val in enumerate(values):
                row_map[val] = pygame.Rect(
                    controls_left + col_idx * (btn_w + opt_gap),
                    ry,
                    btn_w,
                    opt_h,
                )
            options[key] = row_map

        btn_y = box.bottom - 52
        save_btn = pygame.Rect(0, 0, 146, 38)
        load_btn = pygame.Rect(0, 0, 146, 38)
        close_btn = pygame.Rect(0, 0, 136, 38)
        gap = 14
        tot_w = save_btn.width + load_btn.width + close_btn.width + 2 * gap
        sx = box.centerx - tot_w // 2
        save_btn.topleft = (sx, btn_y)
        load_btn.topleft = (save_btn.right + gap, btn_y)
        close_btn.topleft = (load_btn.right + gap, btn_y)
        return (box, options, save_btn, load_btn, close_btn)

    def _rules_dialog_rects(self) -> tuple[pygame.Rect, pygame.Rect]:
        """Return (dialog_box, close_btn) for the Game Rules Quick View."""
        box = pygame.Rect(0, 0, 524, 344)
        box.center = (self.win_width // 2, self.win_height // 2)
        close_btn = pygame.Rect(0, 0, 168, 40)
        close_btn.topleft = (
            box.centerx - close_btn.width // 2,
            box.bottom - 56,
        )
        return (box, close_btn)

    def _session_saves_btn_rect(self, box: pygame.Rect) -> pygame.Rect:
        """Return the Manage Saves button rectangle on the Session modal."""
        return pygame.Rect(box.left + 28, box.bottom - 50, 152, 38)

    def _session_dialog_rects(
        self,
    ) -> tuple[pygame.Rect, pygame.Rect, pygame.Rect]:
        """Return (dialog_box, reset_btn, close_btn) for Session modal."""
        bh = min(444, self.win_height - 28)
        box = pygame.Rect(0, 0, min(560, self.win_width - 40), bh)
        box.center = (self.win_width // 2, self.win_height // 2)
        saves_btn = self._session_saves_btn_rect(box)
        reset_btn = pygame.Rect(0, 0, 156, 38)
        close_btn = pygame.Rect(0, 0, 136, 38)
        gap = 14
        btn_y = box.bottom - 50
        reset_btn.topleft = (saves_btn.right + gap, btn_y)
        close_btn.topleft = (reset_btn.right + gap, btn_y)
        return (box, reset_btn, close_btn)

    def _new_deal_deck_order_rects(
        self,
        box: pygame.Rect,
    ) -> dict[DeckOrder, pygame.Rect]:
        """Return DeckOrder selector button rectangles inside New Deal box."""
        orders = list(DeckOrder)
        opt_w = 108
        opt_h = 34
        opt_gap = 14
        total_w = len(orders) * opt_w + (len(orders) - 1) * opt_gap
        start_x = box.centerx - total_w // 2
        opt_y = box.top + 166
        return {
            order: pygame.Rect(
                start_x + idx * (opt_w + opt_gap), opt_y, opt_w, opt_h
            )
            for idx, order in enumerate(orders)
        }

    def _new_deal_dialog_rects(
        self,
    ) -> tuple[
        pygame.Rect,
        dict[int, pygame.Rect],
        pygame.Rect,
        pygame.Rect | None,
    ]:
        """Return (box, draw_option_rects, deal_btn, cancel_btn) rects."""
        box = pygame.Rect(0, 0, 488, 282)
        box.center = (self.win_width // 2, self.win_height // 2)

        opt_w = 108
        opt_h = 34
        opt_gap = 14
        total_opt_w = len(VALID_DRAW_COUNTS) * opt_w + (
            len(VALID_DRAW_COUNTS) - 1
        ) * opt_gap
        opt_start_x = box.centerx - total_opt_w // 2
        opt_y = box.top + 92
        option_rects: dict[int, pygame.Rect] = {}
        for idx, count in enumerate(VALID_DRAW_COUNTS):
            option_rects[count] = pygame.Rect(
                opt_start_x + idx * (opt_w + opt_gap),
                opt_y,
                opt_w,
                opt_h,
            )

        btn_y = box.bottom - 56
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
            self.settings.auto_complete_prompt
            and self.game_result is None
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

    def _clear_hint(self) -> None:
        """Clear any active golden move hint highlight and guide arc."""
        self._hint_rects = None
        self._hint_timer = 0.0

    def _has_direct_foundation_move(self) -> bool:
        """Return True if any exposed waste or tableau card fits foundation."""
        if self.board.can_move_waste_to_foundation():
            return True
        return any(
            self.board.can_move_tableau_to_foundation(col)
            for col in range(TABLEAU_COLUMNS)
        )

    def _compute_hint_rects(
        self,
        *,
        foundation_only: bool = False,
    ) -> tuple[pygame.Rect, pygame.Rect] | None:
        """Locate the highest-priority productive move (src_rect, dst_rect)."""
        if self.game_result is not None or self.auto_completing:
            return None
        cw, ch = self.card_w, self.card_h
        hint = self.board.find_productive_hint(
            foundation_only=foundation_only
        )

        if hint is None:
            if not foundation_only and self._has_unseen_stock():
                sx, sy = self.stock_pos
                wx, wy = self.waste_pos
                return (
                    pygame.Rect(sx, sy, cw, ch),
                    pygame.Rect(wx, wy, cw, ch),
                )
            return None

        if hint.kind == "tableau_to_foundation" and hint.suit is not None:
            sx, sy = self.tableau_positions(hint.src_col)[-1]
            fx, fy = self.foundation_pos(hint.suit)
            return (
                pygame.Rect(sx, sy, cw, ch),
                pygame.Rect(fx, fy, cw, ch),
            )

        if hint.kind == "waste_to_foundation" and hint.suit is not None:
            wx, wy = self.waste_top_pos
            fx, fy = self.foundation_pos(hint.suit)
            return (
                pygame.Rect(wx, wy, cw, ch),
                pygame.Rect(fx, fy, cw, ch),
            )

        if hint.kind == "tableau_to_tableau":
            positions = self.tableau_positions(hint.src_col)
            sx, sy = positions[hint.card_idx]
            sh = (positions[-1][1] - sy) + ch
            dst_pos = self.tableau_positions(hint.dst_col)
            dx, dy = (
                dst_pos[-1]
                if dst_pos
                else (self.col_x(hint.dst_col), self.tableau_top)
            )
            return (
                pygame.Rect(sx, sy, cw, sh),
                pygame.Rect(dx, dy, cw, ch),
            )

        if hint.kind == "waste_to_tableau":
            wx, wy = self.waste_top_pos
            dst_pos = self.tableau_positions(hint.dst_col)
            dx, dy = (
                dst_pos[-1]
                if dst_pos
                else (self.col_x(hint.dst_col), self.tableau_top)
            )
            return (
                pygame.Rect(wx, wy, cw, ch),
                pygame.Rect(dx, dy, cw, ch),
            )

        if hint.kind == "foundation_to_tableau" and hint.suit is not None:
            fx, fy = self.foundation_pos(hint.suit)
            dst_pos = self.tableau_positions(hint.dst_col)
            dx, dy = (
                dst_pos[-1]
                if dst_pos
                else (self.col_x(hint.dst_col), self.tableau_top)
            )
            return (
                pygame.Rect(fx, fy, cw, ch),
                pygame.Rect(dx, dy, cw, ch),
            )

        if hint.kind == "stock_draw":
            sx, sy = self.stock_pos
            wx, wy = self.waste_pos
            return (
                pygame.Rect(sx, sy, cw, ch),
                pygame.Rect(wx, wy, cw, ch),
            )
        return None

    def trigger_hint(self, *, foundation_only: bool = False) -> bool:
        """Activate a golden glow and curved guide arc for the best move."""
        found = self._compute_hint_rects(foundation_only=foundation_only)
        if found is None:
            if (
                not foundation_only
                and self.board.is_lost()
                and not self._has_unseen_stock()
            ):
                self._loss_suppressed = False
                self._stock_exhausted = True
                self._refresh_game_result()
            return False
        self._hint_rects = found
        self._hint_timer = HINT_DISPLAY_DURATION
        return True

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
        self.animations.update(dt, (self.win_width, self.win_height))
        for suit in Suit:
            if self._foundation_pulses[suit] > 0.0:
                self._foundation_pulses[suit] = max(
                    0.0, self._foundation_pulses[suit] - dt
                )
        if self._hint_timer > 0.0:
            self._hint_timer = max(0.0, self._hint_timer - dt)
            if self._hint_timer == 0.0:
                self._hint_rects = None
        if self._status_toast_timer > 0.0:
            self._status_toast_timer = max(0.0, self._status_toast_timer - dt)
            if self._status_toast_timer == 0.0:
                self._status_toast = None

        if self.auto_completing:
            self._auto_complete_timer -= dt
            while self.auto_completing and self._auto_complete_timer <= 0.0:
                self._step_auto_complete()

        self._sync_auto_complete_prompt()
        modal_paused = (
            self._pending_draw_count is not None
            or self._show_session_modal
            or self._show_rules_modal
            or self._show_settings_modal
            or self._show_saves_modal
            or self._theme_menu_page is not None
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
        layout = self._layout()
        felt = layout.felt_rect
        cw, ch = layout.card_w, layout.card_h
        if (
            pos[1] < felt.top - 6
            or pos[1] >= felt.bottom + 8
            or pos[0] < felt.left - 8
            or pos[0] > felt.right + 8
        ):
            return None

        for col_idx in range(TABLEAU_COLUMNS):
            column = self.board.tableau[col_idx]
            positions = self.tableau_positions(col_idx)
            for card_idx in range(len(column) - 1, -1, -1):
                cx, cy = positions[card_idx]
                if card_idx == len(column) - 1:
                    hit_h = ch
                else:
                    hit_h = positions[card_idx + 1][1] - cy
                card_rect = pygame.Rect(cx, cy, cw, hit_h)
                if card_rect.collidepoint(pos):
                    sub_stack = list(column[card_idx:])
                    if not is_valid_tableau_sequence(sub_stack):
                        return None
                    last_y = positions[-1][1]
                    stack_rect = pygame.Rect(
                        cx, cy, cw, (last_y - cy) + ch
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
        waste_rect = pygame.Rect(wx, wy, cw, ch)
        if self.board.waste and waste_rect.collidepoint(pos):
            return Selection(
                zone="waste",
                cards=[self.board.waste[-1]],
                rect=waste_rect,
                origin_positions=[(wx, wy)],
            )

        for suit in Suit:
            fx, fy = self.foundation_pos(suit)
            f_rect = pygame.Rect(fx, fy, cw, ch)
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
        stock_rect = pygame.Rect(sx, sy, cw, ch)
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
            if self._is_fullscreen:
                surf = pygame.display.get_surface()
                if surf is not None:
                    self.screen = surf
                    self.win_width, self.win_height = surf.get_size()
                self.renderer.invalidate_background()
                return True

            clamped_w = max(MIN_WINDOW_WIDTH, event.w)
            clamped_h = max(MIN_WINDOW_HEIGHT, event.h)
            self.win_width = clamped_w
            self.win_height = clamped_h
            surf = pygame.display.get_surface()
            if (
                clamped_w != event.w
                or clamped_h != event.h
                or surf is None
                or surf.get_size() != (clamped_w, clamped_h)
            ):
                self.screen = pygame.display.set_mode(
                    (clamped_w, clamped_h),
                    pygame.RESIZABLE,
                )
            else:
                self.screen = surf

            if not _is_window_maximized():
                wl, wt, wr, wb = _get_work_area()
                if (
                    clamped_w <= (wr - wl) - 60
                    and clamped_h <= (wb - wt) - 60
                ):
                    self._windowed_size = (clamped_w, clamped_h)
            self.hovered = None
            self.renderer.invalidate_background()
            return True

        if event.type == pygame.KEYDOWN:
            if self._show_saves_modal:
                self._handle_saves_modal_key(event)
                return True

            if event.key == pygame.K_ESCAPE:
                if self._theme_menu_page is not None:
                    if self._theme_menu_page != "hub":
                        self._theme_menu_page = "hub"
                    else:
                        self._theme_menu_page = None
                        self.save_state()
                    return True
                if self._show_settings_modal:
                    self._show_settings_modal = False
                    self.save_state()
                    return True
                if self._show_rules_modal:
                    self._show_rules_modal = False
                    return True
                if self._show_session_modal:
                    self._show_session_modal = False
                    return True
                if self._is_fullscreen:
                    self.toggle_fullscreen()
                    return True
                return False
            if event.key == pygame.K_n:
                if not self.auto_completing:
                    self.open_new_deal_dialog()
            elif event.key == pygame.K_l:
                if (
                    not self.auto_completing
                    and self._pending_draw_count is None
                ):
                    self.open_saves_modal()
            elif event.key == pygame.K_o:
                if (
                    not self.auto_completing
                    and self._pending_draw_count is None
                ):
                    if self._show_settings_modal:
                        self._show_settings_modal = False
                        self.save_state()
                    else:
                        self.open_settings_modal()
            elif event.key == pygame.K_t:
                if (
                    not self.auto_completing
                    and self._pending_draw_count is None
                ):
                    if self._theme_menu_page is None:
                        self.open_themes_menu()
                    else:
                        self._theme_menu_page = None
                        self.save_state()
            elif event.key == pygame.K_r:
                if (
                    not self.auto_completing
                    and self._pending_draw_count is None
                    and not self._show_session_modal
                    and not self._show_rules_modal
                    and not self._show_settings_modal
                    and self._theme_menu_page is None
                ):
                    self.restart_current_deal()
            elif event.key == pygame.K_h:
                if (
                    self.game_result is None
                    and not self.auto_completing
                    and self._pending_draw_count is None
                    and not self._show_session_modal
                    and not self._show_rules_modal
                    and not self._show_settings_modal
                    and self._theme_menu_page is None
                ):
                    self.trigger_hint()
            elif event.key == pygame.K_s:
                if (
                    not self.auto_completing
                    and self._pending_draw_count is None
                ):
                    self._show_rules_modal = False
                    self._show_settings_modal = False
                    self._show_saves_modal = False
                    self._theme_menu_page = None
                    self._show_session_modal = not self._show_session_modal
                    self._pressed_ui_btn = None
            elif event.key == pygame.K_a:
                if (
                    self.game_result is None
                    and not self.auto_completing
                    and self._pending_draw_count is None
                    and not self._show_session_modal
                    and not self._show_rules_modal
                    and not self._show_settings_modal
                    and self._theme_menu_page is None
                ):
                    self.start_auto_complete()
            elif event.key in (
                pygame.K_RETURN,
                pygame.K_KP_ENTER,
                pygame.K_SPACE,
            ):
                if self._pending_draw_count is not None:
                    self.confirm_new_deal_dialog()
                elif self._theme_menu_page is not None:
                    self._theme_menu_page = None
                    self.save_state()
                elif self._show_settings_modal:
                    self._show_settings_modal = False
                    self.save_state()
                elif self._show_rules_modal:
                    self._show_rules_modal = False
                elif self._show_session_modal:
                    self._show_session_modal = False
                elif self.show_auto_complete_prompt:
                    self.start_auto_complete()
            elif event.key == pygame.K_LEFT:
                if (
                    self._theme_menu_page is not None
                    and self._theme_menu_page != "hub"
                ):
                    self._theme_subpage = max(0, self._theme_subpage - 1)
            elif event.key == pygame.K_RIGHT:
                if (
                    self._theme_menu_page is not None
                    and self._theme_menu_page != "hub"
                ):
                    rects = self._theme_dialog_rects()
                    self._theme_subpage = min(
                        rects.page_count - 1, self._theme_subpage + 1
                    )
            elif event.key == pygame.K_F11:
                self.toggle_fullscreen()
            elif event.key == pygame.K_f:
                self.theme.next_palette()
                self.renderer.invalidate_faces()
                self.save_state()
            elif event.key == pygame.K_b:
                self.theme.next_card_back()
                self.renderer.invalidate_back()
                self.save_state()
            elif event.key == pygame.K_g:
                self.theme.next_background()
                self.hovered = None
                self.save_state()
            self.renderer.invalidate_background()
            return True

        if self.auto_completing:
            self.hovered = None
            return True

        if self._theme_menu_page is not None:
            self.hovered = None
            self._handle_theme_modal_event(event)
            return True

        if self._show_saves_modal:
            self.hovered = None
            self._handle_saves_modal_event(event)
            return True

        if self._show_settings_modal:
            self.hovered = None
            self._handle_settings_modal_event(event)
            return True

        if self._show_rules_modal:
            self.hovered = None
            if event.type == pygame.MOUSEMOTION:
                self.mouse_pos = event.pos
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.mouse_pos = event.pos
                _, close_btn = self._rules_dialog_rects()
                if close_btn.collidepoint(event.pos):
                    self._pressed_ui_btn = "modal_rules_close"
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.mouse_pos = event.pos
                _, close_btn = self._rules_dialog_rects()
                pressed = self._pressed_ui_btn
                self._pressed_ui_btn = None
                if (
                    pressed == "modal_rules_close"
                    and close_btn.collidepoint(event.pos)
                ):
                    self._show_rules_modal = False
            return True

        if self._show_session_modal:
            self.hovered = None
            if event.type == pygame.MOUSEMOTION:
                self.mouse_pos = event.pos
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.mouse_pos = event.pos
                s_box, reset_btn, close_btn = self._session_dialog_rects()
                saves_btn = self._session_saves_btn_rect(s_box)
                if saves_btn.collidepoint(event.pos):
                    self._pressed_ui_btn = "modal_session_saves"
                elif reset_btn.collidepoint(event.pos):
                    self._pressed_ui_btn = "modal_session_reset"
                elif close_btn.collidepoint(event.pos):
                    self._pressed_ui_btn = "modal_session_close"
                elif self._session_pill_rect().collidepoint(event.pos):
                    self._pressed_ui_btn = "top_session"
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.mouse_pos = event.pos
                s_box, reset_btn, close_btn = self._session_dialog_rects()
                saves_btn = self._session_saves_btn_rect(s_box)
                pressed = self._pressed_ui_btn
                self._pressed_ui_btn = None
                if (
                    pressed == "modal_session_saves"
                    and saves_btn.collidepoint(event.pos)
                ):
                    self.open_saves_modal()
                elif (
                    pressed == "modal_session_reset"
                    and reset_btn.collidepoint(event.pos)
                ):
                    self.session.reset_session()
                    self.save_state()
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
                nd_box, opt_rects, confirm_btn, cancel_btn = (
                    self._new_deal_dialog_rects()
                )
                order_rects = self._new_deal_deck_order_rects(nd_box)
                for count, rect in opt_rects.items():
                    if rect.collidepoint(event.pos):
                        self._pressed_ui_btn = f"opt_draw_{count}"
                        return True
                for order, rect in order_rects.items():
                    if rect.collidepoint(event.pos):
                        self._pressed_ui_btn = f"opt_order_{order.value}"
                        return True
                if confirm_btn.collidepoint(event.pos):
                    self._pressed_ui_btn = "modal_draw_confirm"
                elif cancel_btn is not None and cancel_btn.collidepoint(
                    event.pos
                ):
                    self._pressed_ui_btn = "modal_draw_cancel"
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.mouse_pos = event.pos
                nd_box, opt_rects, confirm_btn, cancel_btn = (
                    self._new_deal_dialog_rects()
                )
                order_rects = self._new_deal_deck_order_rects(nd_box)
                pressed = self._pressed_ui_btn
                self._pressed_ui_btn = None
                for count, rect in opt_rects.items():
                    if pressed == f"opt_draw_{count}" and rect.collidepoint(
                        event.pos
                    ):
                        self._pending_draw_count = count
                        return True
                for order, rect in order_rects.items():
                    if (
                        pressed == f"opt_order_{order.value}"
                        and rect.collidepoint(event.pos)
                    ):
                        self._pending_deck_order = order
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
                    self._pending_deck_order = None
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
            if self._handle_chrome_mouse_down(event.pos):
                return True

            if not self.animations.is_animating:
                self._clear_hint()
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
                self._handle_chrome_mouse_up(event.pos)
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

    def _handle_theme_modal_event(self, event: pygame.event.Event) -> None:
        """Process mouse interactions in the 2-step Customization Menu."""
        if event.type == pygame.MOUSEMOTION:
            self.mouse_pos = event.pos
            return

        rects = self._theme_dialog_rects()
        page = self._theme_menu_page or "hub"

        if event.type == pygame.MOUSEWHEEL and page != "hub":
            if event.y < 0 and rects.subpage + 1 < rects.page_count:
                self._theme_subpage = rects.subpage + 1
            elif event.y > 0 and rects.subpage > 0:
                self._theme_subpage = rects.subpage - 1
            return

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.mouse_pos = event.pos
            if rects.close_btn.collidepoint(event.pos):
                self._pressed_ui_btn = "theme_close"
                return
            if rects.back_btn is not None and rects.back_btn.collidepoint(
                event.pos
            ):
                self._pressed_ui_btn = "theme_back"
                return
            if (
                rects.prev_btn is not None
                and rects.subpage > 0
                and rects.prev_btn.collidepoint(event.pos)
            ):
                self._pressed_ui_btn = "theme_prev"
                return
            if (
                rects.next_btn is not None
                and rects.subpage + 1 < rects.page_count
                and rects.next_btn.collidepoint(event.pos)
            ):
                self._pressed_ui_btn = "theme_next"
                return
            if page == "hub":
                for cat_key, cr in rects.category_rects.items():
                    if cr.collidepoint(event.pos):
                        self._pressed_ui_btn = f"theme_cat_{cat_key}"
                        return
            else:
                for slot_i, tr in enumerate(rects.option_rects):
                    if tr.collidepoint(event.pos):
                        self._pressed_ui_btn = f"theme_slot_{slot_i}"
                        return
            return

        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.mouse_pos = event.pos
            pressed = self._pressed_ui_btn
            self._pressed_ui_btn = None
            if pressed is None:
                return
            if pressed == "theme_close" and rects.close_btn.collidepoint(
                event.pos
            ):
                self._theme_menu_page = None
                self.save_state()
            elif (
                pressed == "theme_back"
                and rects.back_btn is not None
                and rects.back_btn.collidepoint(event.pos)
            ):
                self._theme_menu_page = "hub"
                self._theme_subpage = 0
            elif (
                pressed == "theme_prev"
                and rects.prev_btn is not None
                and rects.prev_btn.collidepoint(event.pos)
            ):
                self._theme_subpage = max(0, rects.subpage - 1)
            elif (
                pressed == "theme_next"
                and rects.next_btn is not None
                and rects.next_btn.collidepoint(event.pos)
            ):
                self._theme_subpage = min(
                    rects.page_count - 1, rects.subpage + 1
                )
            elif pressed.startswith("theme_cat_") and page == "hub":
                cat = pressed.removeprefix("theme_cat_")
                if cat in rects.category_rects and rects.category_rects[
                    cat
                ].collidepoint(event.pos):
                    self._theme_menu_page = cat
                    if cat == "tables":
                        self._theme_subpage = self.theme.background_index // 8
                    elif cat == "backs":
                        self._theme_subpage = self.theme.back_index // 8
                    else:
                        self._theme_subpage = self.theme.palette_index // 6
            elif pressed.startswith("theme_slot_") and page != "hub":
                slot_i = int(pressed.rsplit("_", 1)[1])
                if 0 <= slot_i < len(
                    rects.option_rects
                ) and rects.option_rects[slot_i].collidepoint(event.pos):
                    idx = rects.option_indices[slot_i]
                    if page == "tables":
                        if self.theme.select_background_index(idx):
                            self.renderer.invalidate_background()
                            self.save_state()
                    elif page == "backs":
                        if self.theme.select_card_back_index(idx):
                            self.renderer.invalidate_back()
                            self.save_state()
                    elif page == "faces":
                        if self.theme.select_palette_index(idx):
                            self.renderer.invalidate_faces()
                            self.save_state()

    def _handle_settings_modal_event(self, event: pygame.event.Event) -> None:
        """Process mouse interactions in the Settings & Persistence modal."""
        if event.type == pygame.MOUSEMOTION:
            self.mouse_pos = event.pos
            return

        _, options, save_btn, load_btn, close_btn = (
            self._settings_dialog_rects()
        )
        can_save = self.persistence.enabled
        can_manage = self.persistence.enabled

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.mouse_pos = event.pos
            for key, row_map in options.items():
                for val, rect in row_map.items():
                    if rect.collidepoint(event.pos):
                        self._pressed_ui_btn = f"cfg_{key}_{val}"
                        return
            if can_save and save_btn.collidepoint(event.pos):
                self._pressed_ui_btn = "cfg_action_save"
            elif can_manage and load_btn.collidepoint(event.pos):
                self._pressed_ui_btn = "cfg_action_load"
            elif close_btn.collidepoint(event.pos):
                self._pressed_ui_btn = "cfg_action_close"
            return

        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.mouse_pos = event.pos
            pressed = self._pressed_ui_btn
            self._pressed_ui_btn = None
            if pressed is None:
                return

            for key, row_map in options.items():
                for val, rect in row_map.items():
                    if pressed == f"cfg_{key}_{val}" and rect.collidepoint(
                        event.pos
                    ):
                        self._apply_setting_choice(key, val)
                        return

            if (
                pressed == "cfg_action_save"
                and can_save
                and save_btn.collidepoint(event.pos)
            ):
                self.create_saved_session()
            elif (
                pressed == "cfg_action_load"
                and can_manage
                and load_btn.collidepoint(event.pos)
            ):
                self.open_saves_modal()
            elif pressed == "cfg_action_close" and close_btn.collidepoint(
                event.pos
            ):
                self._show_settings_modal = False
                self.save_state()

    def _handle_saves_modal_key(self, event: pygame.event.Event) -> None:
        """Process keyboard navigation and session-name typing in Saves UI."""
        if event.key == pygame.K_ESCAPE:
            self._show_saves_modal = False
            self._save_name_focused = False
            return
        if event.key == pygame.K_F11:
            self.toggle_fullscreen()
            return
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self._save_name_focused and self.persistence.enabled:
                self.create_saved_session(self._save_name_text)
            else:
                self._show_saves_modal = False
            return
        if event.key == pygame.K_BACKSPACE:
            self._save_name_focused = True
            self._save_name_text = self._save_name_text[:-1]
            return
        if event.key == pygame.K_DELETE:
            self._save_name_focused = True
            self._save_name_text = ""
            return
        if not self._save_name_focused and event.key == pygame.K_LEFT:
            self._saves_page = max(0, self._saves_page - 1)
            return
        if not self._save_name_focused and event.key == pygame.K_RIGHT:
            rects = self._saves_dialog_rects()
            self._saves_page = min(rects.page_count - 1, self._saves_page + 1)
            return

        ch = getattr(event, "unicode", "")
        if (
            isinstance(ch, str)
            and len(ch) == 1
            and ch.isprintable()
            and len(self._save_name_text) < 24
        ):
            if not self._save_name_focused:
                self._save_name_focused = True
                self._save_name_text = ch
            else:
                self._save_name_text += ch

    def _handle_saves_modal_event(self, event: pygame.event.Event) -> None:
        """Process mouse clicks and scrolling in Saved Sessions Manager."""
        if event.type == pygame.MOUSEMOTION:
            self.mouse_pos = event.pos
            return

        rects = self._saves_dialog_rects()
        can_persist = self.persistence.enabled

        if event.type == pygame.MOUSEWHEEL:
            if event.y < 0 and rects.page + 1 < rects.page_count:
                self._saves_page = rects.page + 1
            elif event.y > 0 and rects.page > 0:
                self._saves_page = rects.page - 1
            return

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.mouse_pos = event.pos
            if rects.name_input.collidepoint(event.pos):
                self._save_name_focused = True
                return
            self._save_name_focused = False

            if can_persist and rects.create_btn.collidepoint(event.pos):
                self._pressed_ui_btn = "saves_create"
                return
            for row_i, slot_idx in enumerate(rects.slot_indices):
                slot_id = self.saved_sessions[slot_idx].slot_id
                if rects.load_btns[row_i].collidepoint(event.pos):
                    self._pressed_ui_btn = f"saves_load_{slot_id}"
                    return
                if can_persist and rects.update_btns[row_i].collidepoint(
                    event.pos
                ):
                    self._pressed_ui_btn = f"saves_upd_{slot_id}"
                    return
                if rects.delete_btns[row_i].collidepoint(event.pos):
                    self._pressed_ui_btn = f"saves_del_{slot_id}"
                    return
            if rects.back_btn.collidepoint(event.pos):
                self._pressed_ui_btn = "saves_back"
            elif (
                rects.prev_btn is not None
                and rects.page > 0
                and rects.prev_btn.collidepoint(event.pos)
            ):
                self._pressed_ui_btn = "saves_prev"
            elif (
                rects.next_btn is not None
                and rects.page + 1 < rects.page_count
                and rects.next_btn.collidepoint(event.pos)
            ):
                self._pressed_ui_btn = "saves_next"
            elif rects.close_btn.collidepoint(event.pos):
                self._pressed_ui_btn = "saves_close"
            return

        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.mouse_pos = event.pos
            pressed = self._pressed_ui_btn
            self._pressed_ui_btn = None
            if pressed is None:
                return

            if (
                pressed == "saves_create"
                and can_persist
                and rects.create_btn.collidepoint(event.pos)
            ):
                self.create_saved_session(self._save_name_text)
                return

            for row_i, slot_idx in enumerate(rects.slot_indices):
                slot_id = self.saved_sessions[slot_idx].slot_id
                if pressed == f"saves_load_{slot_id}" and rects.load_btns[
                    row_i
                ].collidepoint(event.pos):
                    self.load_session_slot(slot_id)
                    return
                if (
                    pressed == f"saves_upd_{slot_id}"
                    and can_persist
                    and rects.update_btns[row_i].collidepoint(event.pos)
                ):
                    self.overwrite_saved_session(slot_id)
                    return
                if pressed == f"saves_del_{slot_id}" and rects.delete_btns[
                    row_i
                ].collidepoint(event.pos):
                    self.delete_session_slot(slot_id)
                    return

            if pressed == "saves_back" and rects.back_btn.collidepoint(
                event.pos
            ):
                self._show_saves_modal = False
                self._show_settings_modal = True
            elif (
                pressed == "saves_prev"
                and rects.prev_btn is not None
                and rects.prev_btn.collidepoint(event.pos)
            ):
                self._saves_page = max(0, rects.page - 1)
            elif (
                pressed == "saves_next"
                and rects.next_btn is not None
                and rects.next_btn.collidepoint(event.pos)
            ):
                self._saves_page = min(rects.page_count - 1, rects.page + 1)
            elif pressed == "saves_close" and rects.close_btn.collidepoint(
                event.pos
            ):
                self._show_saves_modal = False

    def _apply_setting_choice(
        self,
        key: str,
        value: str | int | bool,
    ) -> None:
        """Apply a single user choice inside the Settings modal."""
        if key == "draw_count" and isinstance(value, int):
            self.settings.draw_count = value
            self.board.set_draw_count(value)
            self.session.current_draw_count = value
            self._reset_stock_cycle()
        elif key == "deck_order" and isinstance(value, str):
            self.settings.deck_order = value
            self.board.set_deck_order(self.settings.deck_order_enum)
        elif key == "animation_speed" and isinstance(value, str):
            self.settings.animation_speed = value
            self.animations.speed_scale = self.settings.speed_scale
        elif key == "auto_complete_prompt" and isinstance(value, bool):
            self.settings.auto_complete_prompt = value
            if not value:
                self.show_auto_complete_prompt = False
            else:
                self._sync_auto_complete_prompt()
        elif key == "drop_highlights" and isinstance(value, bool):
            self.settings.drop_highlights = value
        self.save_state()

    def _handle_chrome_mouse_down(self, pos: tuple[int, int]) -> bool:
        """Check if pos presses any compact 3D Bomba dock or top button."""
        layout = self._layout()
        btns = layout.dock_btns
        if btns["undo"].collidepoint(pos):
            self._pressed_ui_btn = (
                "bar_undo" if self.can_undo_ui else "bar_noop"
            )
            return True
        if btns["redo"].collidepoint(pos):
            self._pressed_ui_btn = (
                "bar_redo" if self.can_redo_ui else "bar_noop"
            )
            return True
        if btns["hint"].collidepoint(pos):
            has_h = self._compute_hint_rects() is not None
            self._pressed_ui_btn = "bar_hint" if has_h else "bar_noop"
            return True
        if btns["restart"].collidepoint(pos):
            self._pressed_ui_btn = (
                "bar_restart" if self._has_dealt_cards() else "bar_noop"
            )
            return True
        if btns["themes"].collidepoint(pos):
            self._pressed_ui_btn = "bar_themes"
            return True
        if "settings" in btns and btns["settings"].collidepoint(pos):
            self._pressed_ui_btn = "bar_settings"
            return True
        if btns["new_deal"].collidepoint(pos):
            self._pressed_ui_btn = "bar_deal"
            return True
        if btns["statistics"].collidepoint(pos):
            self._pressed_ui_btn = "top_session"
            return True
        if btns["rules"].collidepoint(pos):
            self._pressed_ui_btn = "bar_rules"
            return True
        if layout.fullscreen_btn.collidepoint(pos):
            self._pressed_ui_btn = "tr_fullscreen"
            return True
        if (
            self.board.can_auto_complete()
            and layout.pill_auto.collidepoint(pos)
        ):
            self._pressed_ui_btn = "callout_auto"
            return True
        return False

    def _handle_chrome_mouse_up(self, pos: tuple[int, int]) -> None:
        """Dispatch action for a released compact 3D Bomba chrome button."""
        layout = self._layout()
        btns = layout.dock_btns
        pressed = self._pressed_ui_btn
        self._pressed_ui_btn = None
        if pressed is None or pressed == "bar_noop":
            return

        if pressed == "bar_undo" and btns["undo"].collidepoint(pos):
            self.undo_move()
        elif pressed == "bar_redo" and btns["redo"].collidepoint(pos):
            self.redo_move()
        elif pressed == "bar_hint" and btns["hint"].collidepoint(pos):
            self.trigger_hint()
        elif pressed == "bar_restart" and btns["restart"].collidepoint(pos):
            self.restart_current_deal()
        elif pressed == "bar_themes" and btns["themes"].collidepoint(pos):
            self.open_themes_menu()
        elif (
            pressed == "bar_settings"
            and "settings" in btns
            and btns["settings"].collidepoint(pos)
        ):
            self.open_settings_modal()
        elif pressed == "bar_deal" and btns["new_deal"].collidepoint(pos):
            self.open_new_deal_dialog()
        elif pressed == "top_session" and btns["statistics"].collidepoint(pos):
            self._show_session_modal = True
        elif pressed == "bar_rules" and btns["rules"].collidepoint(pos):
            self._show_rules_modal = True
        elif (
            pressed == "tr_fullscreen"
            and layout.fullscreen_btn.collidepoint(pos)
        ):
            self.toggle_fullscreen()
        elif pressed == "callout_auto" and layout.pill_auto.collidepoint(pos):
            if self.board.can_auto_complete():
                self.start_auto_complete()

    def _record_ui_move_if_changed(
        self,
        pre_state: _UiState,
        prev_undo_depth: int,
    ) -> None:
        """Sync UI state stack and score when an action commits a move."""
        if len(self.board.undo_stack) > prev_undo_depth:
            self.session.mark_move_made()
            total_delta = 0
            for rec in self.board.undo_stack[prev_undo_depth:]:
                total_delta += self.scorer.record_move(
                    rec, self.board.draw_count
                )
                if (
                    rec.flipped_source_top
                    and 0 <= rec.source_col < TABLEAU_COLUMNS
                ):
                    col = self.board.tableau[rec.source_col]
                    if col:
                        pos = self.tableau_positions(rec.source_col)[-1]
                        self.animations.schedule_flip(col[-1], pos)
            if total_delta != 0:
                last_rec = self.board.undo_stack[-1]
                self.animations.spawn_score_popup(
                    total_delta, self._move_popup_anchor(last_rec)
                )
            self.timer.start()
            self._ui_undo_stack.append(pre_state)
            self._ui_redo_stack.clear()
            self._loss_suppressed = False

    def _handle_click_selection(self, sel: Selection) -> None:
        """Execute click action: stock draw/recycle or card auto-move."""
        pre_state = self._capture_ui_state()
        prev_depth = len(self.board.undo_stack)

        if sel.zone == "stock":
            if not self._has_unseen_stock() and self.board.is_lost():
                self._loss_suppressed = False
                self._stock_exhausted = True
                return
            if self.board.stock:
                start = self.stock_pos
                drawn = self.board.draw_from_stock()
                self._seen_stock_ids.update(id(c) for c in drawn)
                self._unseen_stock_cards = sum(
                    1
                    for c in self.board.stock
                    if id(c) not in self._seen_stock_ids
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
        cw, ch = self.card_w, self.card_h
        drag_positions = self._current_drag_positions(sel)
        bx, by = drag_positions[0]
        drop_rect = pygame.Rect(bx, by, cw, ch)

        candidates: list[tuple[int, str, Suit | int]] = []

        if len(sel.cards) == 1:
            for suit in Suit:
                fx, fy = self.foundation_pos(suit)
                f_rect = pygame.Rect(fx, fy, cw, ch)
                clipped = drop_rect.clip(f_rect)
                area = clipped.width * clipped.height
                if area > 0:
                    candidates.append((area, "foundation", suit))

        tab_top = self.tableau_top
        for col in range(TABLEAU_COLUMNS):
            positions = self.tableau_positions(col)
            cx = self.col_x(col)
            bottom_y = (
                positions[-1][1] + ch + 30
                if positions
                else tab_top + ch + 30
            )
            col_rect = pygame.Rect(cx, tab_top, cw, bottom_y - tab_top)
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
        """Check if a tableau move makes real progress on the board."""
        return self.board.is_tableau_move_productive(
            src_col, card_idx, dst_col
        )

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
        """Render the Royal Archives table, Bomba chrome, cards, and modals."""
        self.renderer.draw_background(self.screen)
        self._draw_chrome()

        hidden_ids = self.animations.in_flight_card_ids()
        if self.dragging and self.selected is not None:
            hidden_ids.update(id(c) for c in self.selected.cards)

        self._draw_top_piles(hidden_ids)
        self._draw_tableau(hidden_ids)
        self._draw_drop_targets()
        self._draw_hint_overlay()
        self._draw_highlights()
        self._draw_dragged_cards()
        self.animations.draw(self.renderer, self.screen)
        self.animations.draw_popups(self.screen, self._popup_score_font)
        if self._pending_draw_count is not None:
            self._draw_new_deal_popup()
        elif self._theme_menu_page is not None:
            self._draw_themes_popup()
        elif self._show_saves_modal:
            self._draw_saves_popup()
        elif self._show_settings_modal:
            self._draw_settings_popup()
        elif self._show_rules_modal:
            self._draw_rules_popup()
        elif self._show_session_modal:
            self._draw_session_popup()
        elif (
            self.show_auto_complete_prompt
            and not self.animations.is_animating
        ):
            self._draw_auto_complete_popup()
        elif self.game_result is not None and not self.animations.is_animating:
            if self.game_result == "win":
                self.animations.draw_particles(self.screen)
            self._draw_end_overlay()
        self._draw_toast()

    def _draw_chrome(self) -> None:
        """Render compact 3D Bomba top badges, chronometer, and dock."""
        layout = self._layout()
        modal_open = (
            self._pending_draw_count is not None
            or self._show_session_modal
            or self._show_rules_modal
            or self._show_settings_modal
            or self._show_saves_modal
            or self._theme_menu_page is not None
        )
        interactive = not self.auto_completing and not modal_open
        has_hint = (
            self.game_result is None
            and not self.auto_completing
            and self._compute_hint_rects() is not None
        )
        can_auto = (
            self.board.can_auto_complete()
            and not self.auto_completing
            and self.game_result is None
        )
        self.chrome.draw_all(
            self.screen,
            layout,
            board=self.board,
            session=self.session,
            mouse_pos=self.mouse_pos,
            pressed_btn=self._pressed_ui_btn,
            can_undo=self.can_undo_ui and not modal_open,
            can_redo=self.can_redo_ui,
            has_hint=has_hint,
            can_auto=can_auto,
            interactive=interactive,
        )

    def _draw_hint_overlay(self) -> None:
        """Render glowing golden card outlines and curved hint guide arrow."""
        if (
            self._hint_rects is None
            or self._hint_timer <= 0.0
            or self.animations.is_animating
            or self.game_result is not None
        ):
            return
        src_rect, dst_rect = self._hint_rects
        self.renderer.draw_highlight(self.screen, src_rect, "hint")
        self.renderer.draw_highlight(self.screen, dst_rect, "hint")

        sx, sy = src_rect.centerx, src_rect.top + 22
        dx, dy = dst_rect.centerx, dst_rect.centery
        ctrl_x = (sx + dx) // 2
        ctrl_y = min(sy, dy) - 54
        pts: list[tuple[int, int]] = []
        steps = 22
        for step in range(steps + 1):
            t = step / steps
            inv = 1.0 - t
            px = int(round(inv * inv * sx + 2 * inv * t * ctrl_x + t * t * dx))
            py = int(round(inv * inv * sy + 2 * inv * t * ctrl_y + t * t * dy))
            pts.append((px, py))

        glow_surf = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        pygame.draw.lines(glow_surf, (255, 212, 92, 85), False, pts, 7)
        pygame.draw.lines(glow_surf, (255, 232, 148, 225), False, pts, 2)
        if len(pts) >= 2:
            ax, ay = pts[-1]
            px, py = pts[-3] if len(pts) >= 3 else pts[-2]
            ang = math.atan2(ay - py, ax - px)
            wing1 = (
                int(round(ax - 11 * math.cos(ang - 0.48))),
                int(round(ay - 11 * math.sin(ang - 0.48))),
            )
            wing2 = (
                int(round(ax - 11 * math.cos(ang + 0.48))),
                int(round(ay - 11 * math.sin(ang + 0.48))),
            )
            pygame.draw.polygon(
                glow_surf, (255, 232, 148, 235), [(ax, ay), wing1, wing2]
            )
        self.screen.blit(glow_surf, (0, 0))

    def _draw_top_piles(self, hidden_ids: set[int]) -> None:
        """Render stock, waste, and the four foundation piles."""
        cw, ch = self.card_w, self.card_h
        rad = self.renderer.card_radius
        sx, sy = self.stock_pos
        visible_stock = [
            c for c in self.board.stock if id(c) not in hidden_ids
        ]
        if visible_stock:
            layers = min((len(visible_stock) - 1) // 5 + 1, 5)
            for layer in range(layers - 1):
                depth = layers - 1 - layer
                edge_rect = pygame.Rect(sx - depth, sy + depth * 2, cw, ch)
                pygame.draw.rect(
                    self.screen,
                    (206, 182, 126),
                    edge_rect,
                    border_radius=rad,
                )
                pygame.draw.rect(
                    self.screen,
                    (118, 94, 52),
                    edge_rect,
                    width=1,
                    border_radius=rad,
                )
            self.renderer.draw_card(self.screen, visible_stock[-1], (sx, sy))
        else:
            self.renderer.draw_empty_slot(self.screen, (sx, sy), is_stock=True)

        wx, wy = self.waste_pos
        if self.board.waste:
            fan_step = max(14, int(round(cw * 0.26)))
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
                            (wx + idx * fan_step, wy),
                        )
            for idx, card in enumerate(fan_cards):
                if id(card) not in hidden_ids:
                    self.renderer.draw_card(
                        self.screen,
                        card,
                        (wx + idx * fan_step, wy),
                    )

        for suit in Suit:
            fx, fy = self.foundation_pos(suit)
            pile = [
                c
                for c in self.board.foundations[suit]
                if id(c) not in hidden_ids
            ]
            if pile:
                self.renderer.draw_card(self.screen, pile[-1], (fx, fy))
            else:
                self.renderer.draw_empty_slot(self.screen, (fx, fy), suit=suit)
            if self._foundation_pulses[suit] > 0.0:
                f_rect = pygame.Rect(fx, fy, cw, ch)
                self.renderer.draw_highlight(self.screen, f_rect, "selected")

    def _draw_tableau(self, hidden_ids: set[int]) -> None:
        """Render all seven tableau columns with 3D stacked card thickness."""
        cw, ch = self.card_w, self.card_h
        rad = self.renderer.card_radius
        tab_top = self.tableau_top
        for col_idx in range(TABLEAU_COLUMNS):
            x = self.col_x(col_idx)
            column = self.board.tableau[col_idx]
            if not any(id(c) not in hidden_ids for c in column):
                self.renderer.draw_empty_slot(self.screen, (x, tab_top))
            positions = self.tableau_positions(col_idx)
            for card, pos in zip(column, positions):
                if id(card) not in hidden_ids:
                    if not card.face_up:
                        edge = pygame.Rect(pos[0], pos[1] + 2, cw, ch)
                        pygame.draw.rect(
                            self.screen,
                            (214, 188, 130),
                            edge,
                            border_radius=rad,
                        )
                    self.renderer.draw_card(self.screen, card, pos)

    def _draw_drop_targets(self) -> None:
        """Highlight legal destination piles while dragging a card or stack."""
        if (
            not self.dragging
            or self.selected is None
            or not self.settings.drop_highlights
            or self.game_result is not None
        ):
            return

        sel = self.selected
        cw, ch = self.card_w, self.card_h
        bx, by = self._current_drag_positions(sel)[0]
        drop_rect = pygame.Rect(bx, by, cw, ch)
        valid_rects: list[pygame.Rect] = []

        if len(sel.cards) == 1:
            for suit in Suit:
                can_f = False
                if sel.zone == "waste":
                    can_f = self.board.can_move_waste_to_foundation(suit)
                elif sel.zone == "tableau":
                    col_len = len(self.board.tableau[sel.col_index])
                    if sel.card_index == col_len - 1:
                        can_f = self.board.can_move_tableau_to_foundation(
                            sel.col_index, suit
                        )
                if can_f:
                    fx, fy = self.foundation_pos(suit)
                    valid_rects.append(pygame.Rect(fx, fy, cw, ch))

        tab_top = self.tableau_top
        for col in range(TABLEAU_COLUMNS):
            can_t = False
            if sel.zone == "waste":
                can_t = self.board.can_move_waste_to_tableau(col)
            elif sel.zone == "tableau":
                can_t = self.board.can_move_tableau_to_tableau(
                    sel.col_index, sel.card_index, col
                )
            elif sel.zone == "foundation" and sel.suit is not None:
                can_t = self.board.can_move_foundation_to_tableau(
                    sel.suit, col
                )
            if can_t:
                positions = self.tableau_positions(col)
                tx, ty = (
                    positions[-1]
                    if positions
                    else (self.col_x(col), tab_top)
                )
                valid_rects.append(pygame.Rect(tx, ty, cw, ch))

        best_idx = -1
        best_area = 0
        for idx, rect in enumerate(valid_rects):
            clipped = drop_rect.clip(rect)
            area = clipped.width * clipped.height
            if area > best_area:
                best_area = area
                best_idx = idx

        for idx, rect in enumerate(valid_rects):
            style = "selected" if idx == best_idx else "target"
            self.renderer.draw_highlight(self.screen, rect, style)

    def _draw_highlights(self) -> None:
        """Render a subtle non-spoiler outline only on the hovered pile."""
        if (
            self.animations.is_animating
            or self.dragging
            or self.hovered is None
            or self.game_result is not None
            or self.show_auto_complete_prompt
            or self._pending_draw_count is not None
            or self._show_session_modal
            or self._show_rules_modal
            or self._show_settings_modal
            or self._show_saves_modal
            or self._theme_menu_page is not None
            or self.auto_completing
        ):
            return
        if self.hovered.rect.width != self.card_w:
            self.hovered = None
            return
        self.renderer.draw_highlight(self.screen, self.hovered.rect, "hover")

    def _draw_dragged_cards(self) -> None:
        """Render cards currently being dragged under the mouse cursor."""
        if not self.dragging or self.selected is None:
            return

        cw, ch = self.card_w, self.card_h
        positions = self._current_drag_positions(self.selected)
        for card, pos in zip(self.selected.cards, positions):
            self.renderer.draw_card(self.screen, card, pos, elevated=True)

        first_x, first_y = positions[0]
        last_y = positions[-1][1]
        drag_rect = pygame.Rect(
            first_x,
            first_y,
            cw,
            (last_y - first_y) + ch,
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
        self.chrome.draw_modal_frame(
            self.screen, box, "AUTO-COMPLETE READY", GOLD_SPECULAR
        )
        if self._banner_sub_font:
            sub = self._banner_sub_font.render(
                "All tableau cards revealed! Finish automatically?",
                True,
                TEXT_CREAM,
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
        danger: bool = False,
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
            elif danger:
                if active_press:
                    bg = (54, 18, 24)
                elif hovered:
                    bg = (102, 34, 44)
                else:
                    bg = (70, 24, 32)
                border = (242, 122, 128) if hovered else (168, 76, 84)
                fg_color = (255, 234, 236)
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
        self.chrome.draw_modal_frame(self.screen, box, title_txt, accent)

        if self._banner_sub_font:
            sub = self._banner_sub_font.render(sub_txt, True, TEXT_CREAM)
            self.screen.blit(
                sub, (box.centerx - sub.get_width() // 2, box.top + 64)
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
        """Render Session Summary and persistent All-Time High Scores."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 136))
        self.screen.blit(veil, (0, 0))

        box, reset_btn, close_btn = self._session_dialog_rects()
        gold = GOLD_SPECULAR
        self.chrome.draw_modal_frame(
            self.screen, box, "SESSION & HIGH SCORES", gold
        )

        if self._banner_sub_font:
            mult = (
                self.scorer.won_multiplier
                if self.scorer.won_multiplier is not None
                else self.timer.multiplier
            )
            win_est = self.scorer.calculate_final_score(mult)
            info_font = self._hud_font or self._banner_sub_font
            lines = [
                (
                    f"Played: {self.session.rounds_played}   •   "
                    f"Won: {self.session.rounds_won} "
                    f"({self.session.win_rate:.0f}%)   •   "
                    f"Streak: {self.session.current_streak} "
                    f"(Best {self.session.best_streak})",
                    (230, 234, 242),
                ),
                (
                    f"Session Best: {self.session.best_score:,}   •   "
                    f"Best Time: {self.session.formatted_best_time}   •   "
                    f"Avg Time: {self.session.formatted_avg_time}",
                    gold,
                ),
                (
                    f"Draw {self.board.draw_count} "
                    f"({self.board.deck_order.label})   •   "
                    f"Win Est: {win_est:,}   •   "
                    f"Session Total: {self.session.total_score:,}",
                    TEXT_MIST,
                ),
            ]
            for idx, (text, color) in enumerate(lines):
                surf = info_font.render(text, True, color)
                self.screen.blit(
                    surf,
                    (
                        box.centerx - surf.get_width() // 2,
                        box.top + 60 + idx * 23,
                    ),
                )

            rec_font = self._hud_font or self._banner_sub_font
            recent = self.session.history[-2:]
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
                            box.top + 136 + idx * 20,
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
                    (box.centerx - empty.get_width() // 2, box.top + 144),
                )

            hs_top = box.top + 188
            hs_h = max(92, reset_btn.top - 14 - hs_top)
            hs_well = pygame.Rect(
                box.left + 22, hs_top, box.width - 44, hs_h
            )
            self.chrome.draw_3d_well(self.screen, hs_well, radius=8)
            hdr_font = self._hud_label_font or rec_font
            hs_hdr = hdr_font.render(
                "ALL-TIME HIGH SCORES (TOP 5)", True, gold
            )
            self.screen.blit(
                hs_hdr,
                (hs_well.centerx - hs_hdr.get_width() // 2, hs_well.top + 8),
            )
            top_five = self.high_scores[:5]
            if top_five:
                for idx, entry in enumerate(top_five):
                    ry = hs_well.top + 30 + idx * 21
                    if ry + 18 > hs_well.bottom - 4:
                        break
                    rank_txt = (
                        f"#{idx + 1}   {entry.score:,} pts   •   "
                        f"{entry.formatted_time}   •   "
                        f"{entry.moves} moves   •   "
                        f"Draw {entry.draw_count}   ({entry.played_on})"
                    )
                    col = GOLD_LIGHT if idx == 0 else TEXT_CREAM
                    e_surf = rec_font.render(rank_txt, True, col)
                    self.screen.blit(
                        e_surf,
                        (hs_well.centerx - e_surf.get_width() // 2, ry),
                    )
            else:
                no_hs = rec_font.render(
                    "Win a round to record an all-time high score.",
                    True,
                    (148, 156, 170),
                )
                self.screen.blit(
                    no_hs,
                    (
                        hs_well.centerx - no_hs.get_width() // 2,
                        hs_well.centery + 2,
                    ),
                )

        saves_btn = self._session_saves_btn_rect(box)
        self._draw_action_button(
            saves_btn,
            "Sessions",
            enabled=self.persistence.enabled,
            hovered=(
                self.persistence.enabled
                and saves_btn.collidepoint(self.mouse_pos)
            ),
            pressed=self._pressed_ui_btn == "modal_session_saves",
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
        """Render New Deal modal with Draw Count and Deck Order selectors."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 130))
        self.screen.blit(veil, (0, 0))

        box, opt_rects, deal_btn, cancel_btn = self._new_deal_dialog_rects()
        order_rects = self._new_deal_deck_order_rects(box)
        self.chrome.draw_modal_frame(
            self.screen, box, "NEW DEAL", GOLD_SPECULAR
        )
        lbl_font = self._hud_font or self._banner_sub_font
        if lbl_font:
            draw_lbl = lbl_font.render(
                "Cards drawn per stock click:", True, TEXT_CREAM
            )
            self.screen.blit(
                draw_lbl,
                (box.centerx - draw_lbl.get_width() // 2, box.top + 64),
            )
            order_lbl = lbl_font.render(
                "Deck shuffling & deal order:", True, TEXT_CREAM
            )
            self.screen.blit(
                order_lbl,
                (box.centerx - order_lbl.get_width() // 2, box.top + 138),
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

        active_order = self._pending_deck_order or self.board.deck_order
        for order, rect in order_rects.items():
            self._draw_action_button(
                rect,
                order.label,
                enabled=True,
                hovered=rect.collidepoint(self.mouse_pos),
                pressed=self._pressed_ui_btn == f"opt_order_{order.value}",
                primary=order == active_order,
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

    def _draw_settings_popup(self) -> None:
        """Render the Game Settings & Session Persistence configuration UI."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 142))
        self.screen.blit(veil, (0, 0))

        box, options, save_btn, load_btn, close_btn = (
            self._settings_dialog_rects()
        )
        self.chrome.draw_modal_frame(
            self.screen, box, "SETTINGS & PERSISTENCE", GOLD_SPECULAR
        )

        lbl_font = self._hud_font or self._banner_sub_font
        row_titles = [
            ("draw_count", "Stock Draw Count"),
            ("deck_order", "Deck Deal Order"),
            ("animation_speed", "Animation Speed"),
            ("auto_complete_prompt", "Auto-Complete Prompt"),
            ("drop_highlights", "Drag Target Highlights"),
        ]
        current_values: dict[str, str | int | bool] = {
            "draw_count": self.board.draw_count,
            "deck_order": self.board.deck_order.value,
            "animation_speed": self.settings.animation_speed,
            "auto_complete_prompt": self.settings.auto_complete_prompt,
            "drop_highlights": self.settings.drop_highlights,
        }

        for key, title in row_titles:
            row_map = options[key]
            first_rect = next(iter(row_map.values()))
            if lbl_font is not None:
                t_surf = lbl_font.render(title, True, TEXT_CREAM)
                self.screen.blit(
                    t_surf,
                    (
                        box.left + 26,
                        first_rect.centery - t_surf.get_height() // 2,
                    ),
                )
            for val, rect in row_map.items():
                if isinstance(val, bool):
                    cap = "On" if val else "Off"
                elif key == "draw_count":
                    cap = f"Draw {val}"
                else:
                    cap = str(val).capitalize()
                self._draw_action_button(
                    rect,
                    cap,
                    enabled=True,
                    hovered=rect.collidepoint(self.mouse_pos),
                    pressed=self._pressed_ui_btn == f"cfg_{key}_{val}",
                    primary=current_values[key] == val,
                )

        can_save = self.persistence.enabled
        self._draw_action_button(
            save_btn,
            "Save New",
            enabled=can_save,
            hovered=can_save and save_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "cfg_action_save",
        )
        self._draw_action_button(
            load_btn,
            "Sessions",
            enabled=can_save,
            hovered=can_save and load_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "cfg_action_load",
        )
        self._draw_action_button(
            close_btn,
            "Done",
            enabled=True,
            hovered=close_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "cfg_action_close",
            primary=True,
        )

    def _fit_text(
        self,
        font: pygame.font.Font,
        text: str,
        max_width: int,
    ) -> str:
        """Truncate text with an ellipsis so its pixel width <= max_width."""
        if max_width <= 0 or font.size(text)[0] <= max_width:
            return text
        trimmed = text
        while len(trimmed) > 1 and font.size(trimmed + "…")[0] > max_width:
            trimmed = trimmed[:-1]
        return trimmed + "…"

    def _draw_saves_popup(self) -> None:
        """Render the multi-slot Saved Sessions Manager (Save/Load/Delete)."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 144))
        self.screen.blit(veil, (0, 0))

        rects = self._saves_dialog_rects()
        self.chrome.draw_modal_frame(
            self.screen, rects.box, "SAVED SESSIONS MANAGER", GOLD_SPECULAR
        )

        can_persist = self.persistence.enabled
        self.chrome.draw_3d_well(self.screen, rects.name_input, radius=7)
        inp_border = (
            GOLD_SPECULAR if self._save_name_focused else (124, 108, 72)
        )
        pygame.draw.rect(
            self.screen, inp_border, rects.name_input, width=1, border_radius=7
        )
        lbl_font = self._hud_font or self._banner_sub_font
        title_font = self._button_font or lbl_font
        tiny_font = self._hud_label_font or lbl_font

        if lbl_font is not None:
            cursor = "│" if self._save_name_focused else ""
            shown = (
                f"Name: {self._save_name_text}{cursor}"
                if self._save_name_text or self._save_name_focused
                else "Click to type session name..."
            )
            inp_col = (
                GOLD_SPECULAR
                if self._save_name_focused
                else TEXT_CREAM
            )
            fitted_inp = self._fit_text(
                lbl_font, shown, rects.name_input.width - 24
            )
            i_surf = lbl_font.render(fitted_inp, True, inp_col)
            self.screen.blit(
                i_surf,
                (
                    rects.name_input.left + 12,
                    rects.name_input.centery - i_surf.get_height() // 2,
                ),
            )

        self._draw_action_button(
            rects.create_btn,
            "+ Save New",
            enabled=can_persist,
            hovered=can_persist and rects.create_btn.collidepoint(
                self.mouse_pos
            ),
            pressed=self._pressed_ui_btn == "saves_create",
            primary=True,
        )

        if not self.saved_sessions:
            empty_box = pygame.Rect(
                rects.box.left + 24,
                rects.box.top + 106,
                rects.box.width - 48,
                rects.box.bottom - 166,
            )
            self.chrome.draw_3d_well(self.screen, empty_box, radius=8)
            if lbl_font is not None:
                msg = (
                    "No saved sessions yet. Type a name above and click "
                    "'+ Save New'."
                    if can_persist
                    else "Disk persistence is disabled in test mode."
                )
                e_surf = lbl_font.render(msg, True, TEXT_MIST)
                self.screen.blit(
                    e_surf,
                    (
                        empty_box.centerx - e_surf.get_width() // 2,
                        empty_box.centery - e_surf.get_height() // 2,
                    ),
                )
        else:
            for row_i, slot_idx in enumerate(rects.slot_indices):
                slot = self.saved_sessions[slot_idx]
                rr = rects.row_rects[row_i]
                is_active = slot.slot_id == self.active_slot_id
                self.chrome.draw_3d_well(self.screen, rr, radius=8)
                if is_active:
                    pygame.draw.rect(
                        self.screen,
                        GOLD_LIGHT,
                        rr,
                        width=1,
                        border_radius=8,
                    )

                lod_r = rects.load_btns[row_i]
                upd_r = rects.update_btns[row_i]
                del_r = rects.delete_btns[row_i]
                text_max_w = max(80, lod_r.left - rr.left - 24)

                if title_font is not None and lbl_font is not None:
                    badge = "  ★ ACTIVE" if is_active else ""
                    hdr_raw = f"{slot.name}{badge}   •   {slot.saved_at}"
                    hdr_txt = self._fit_text(title_font, hdr_raw, text_max_w)
                    hdr_col = GOLD_SPECULAR if is_active else TEXT_CREAM
                    h_surf = title_font.render(hdr_txt, True, hdr_col)
                    self.screen.blit(h_surf, (rr.left + 14, rr.top + 8))

                    sub_font = tiny_font or lbl_font
                    sub_txt = self._fit_text(
                        sub_font, slot.summary_line, text_max_w
                    )
                    s_surf = sub_font.render(sub_txt, True, TEXT_MIST)
                    self.screen.blit(
                        s_surf,
                        (rr.left + 14, rr.bottom - s_surf.get_height() - 8),
                    )

                sid = slot.slot_id
                self._draw_action_button(
                    lod_r,
                    "Load",
                    enabled=True,
                    hovered=lod_r.collidepoint(self.mouse_pos),
                    pressed=self._pressed_ui_btn == f"saves_load_{sid}",
                    primary=True,
                )
                self._draw_action_button(
                    upd_r,
                    "Update",
                    enabled=can_persist,
                    hovered=can_persist and upd_r.collidepoint(self.mouse_pos),
                    pressed=self._pressed_ui_btn == f"saves_upd_{sid}",
                )
                self._draw_action_button(
                    del_r,
                    "Delete",
                    enabled=True,
                    hovered=del_r.collidepoint(self.mouse_pos),
                    pressed=self._pressed_ui_btn == f"saves_del_{sid}",
                    danger=True,
                )

        self._draw_action_button(
            rects.back_btn,
            "‹ Settings",
            enabled=True,
            hovered=rects.back_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "saves_back",
        )
        if rects.prev_btn is not None and rects.next_btn is not None:
            can_prev = rects.page > 0
            can_next = rects.page + 1 < rects.page_count
            self._draw_action_button(
                rects.prev_btn,
                "‹ Prev",
                enabled=can_prev,
                hovered=can_prev and rects.prev_btn.collidepoint(
                    self.mouse_pos
                ),
                pressed=self._pressed_ui_btn == "saves_prev",
            )
            self._draw_action_button(
                rects.next_btn,
                "Next ›",
                enabled=can_next,
                hovered=can_next and rects.next_btn.collidepoint(
                    self.mouse_pos
                ),
                pressed=self._pressed_ui_btn == "saves_next",
            )
            if tiny_font is not None:
                pg_surf = tiny_font.render(
                    f"PAGE {rects.page + 1} / {rects.page_count}",
                    True,
                    GOLD_SPECULAR,
                )
                mid_x = (rects.prev_btn.right + rects.next_btn.left) // 2
                mid_y = rects.prev_btn.centery - pg_surf.get_height() // 2
                self.screen.blit(
                    pg_surf, (mid_x - pg_surf.get_width() // 2, mid_y)
                )
        self._draw_action_button(
            rects.close_btn,
            "Close",
            enabled=True,
            hovered=rects.close_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "saves_close",
            primary=True,
        )

    def _draw_toast(self) -> None:
        """Render a transient confirmation toast pill near top of playfield."""
        if (
            self._status_toast is None
            or self._status_toast_timer <= 0.0
            or self._hud_font is None
        ):
            return
        alpha = min(255, int(round(self._status_toast_timer * 320)))
        txt = self._hud_font.render(self._status_toast, True, GOLD_SPECULAR)
        pw = txt.get_width() + 34
        ph = txt.get_height() + 14
        pill = pygame.Surface((pw, ph), pygame.SRCALPHA)
        pygame.draw.rect(
            pill, (12, 26, 34, min(225, alpha)), pill.get_rect(), 0, 12
        )
        pygame.draw.rect(
            pill, (*GOLD_LIGHT, min(240, alpha)), pill.get_rect(), 1, 12
        )
        txt.set_alpha(alpha)
        pill.blit(txt, (17, 7))
        px = (self.win_width - pw) // 2
        py = max(12, self._layout().felt_rect.top - ph - 6)
        self.screen.blit(pill, (px, py))

    def _draw_themes_popup(self) -> None:
        """Render the 2-step Themes & Customization modal."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 140))
        self.screen.blit(veil, (0, 0))

        page = self._theme_menu_page or "hub"
        rects = self._theme_dialog_rects()
        self.chrome.draw_themes_modal(
            self.screen,
            page,
            rects,
            theme=self.theme,
            renderer=self.renderer,
            mouse_pos=self.mouse_pos,
        )

        if rects.back_btn is not None:
            self._draw_action_button(
                rects.back_btn,
                "‹ Back",
                enabled=True,
                hovered=rects.back_btn.collidepoint(self.mouse_pos),
                pressed=self._pressed_ui_btn == "theme_back",
            )
        if rects.prev_btn is not None and rects.next_btn is not None:
            can_prev = rects.subpage > 0
            can_next = rects.subpage + 1 < rects.page_count
            self._draw_action_button(
                rects.prev_btn,
                "‹ Prev",
                enabled=can_prev,
                hovered=can_prev and rects.prev_btn.collidepoint(
                    self.mouse_pos
                ),
                pressed=self._pressed_ui_btn == "theme_prev",
            )
            self._draw_action_button(
                rects.next_btn,
                "Next ›",
                enabled=can_next,
                hovered=can_next and rects.next_btn.collidepoint(
                    self.mouse_pos
                ),
                pressed=self._pressed_ui_btn == "theme_next",
            )
        self._draw_action_button(
            rects.close_btn,
            "Close" if page == "hub" else "Done",
            enabled=True,
            hovered=rects.close_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "theme_close",
            primary=True,
        )

    def _draw_rules_popup(self) -> None:
        """Render the Royal Archives Game Rules & Scoring Quick View modal."""
        veil = pygame.Surface(
            (self.win_width, self.win_height), pygame.SRCALPHA
        )
        veil.fill((0, 0, 0, 142))
        self.screen.blit(veil, (0, 0))

        box, close_btn = self._rules_dialog_rects()
        self.chrome.draw_modal_frame(
            self.screen, box, "ROYAL ARCHIVES • GAME RULES", GOLD_SPECULAR
        )

        inner = pygame.Rect(box.left + 22, box.top + 64, box.width - 44, 210)
        self.chrome.draw_3d_well(self.screen, inner, radius=8)

        r_font = self._hud_font or self._banner_sub_font
        b_font = self._button_font or r_font
        if r_font is not None and b_font is not None:
            entries = [
                ("Waste → Tableau", "+5 pts"),
                ("Waste / Tableau → Foundation", "+10 pts"),
                ("Reveal Hidden Tableau Card", "+5 pts"),
                ("Foundation → Tableau", "-15 pts"),
                ("Stock Recycle (Draw 1)", "-100 pts (0 free)"),
                ("Stock Recycle (Draw 2 / Draw 3)", "-20 pts (2 / 3 free)"),
                ("Undo Move", "Reverts delta - 5 pts"),
                ("Fast Victory Multiplier (<10m)", "x1.00 up to x11.00"),
            ]
            for idx, (action, pts) in enumerate(entries):
                ry = inner.top + 10 + idx * 24
                a_surf = r_font.render(action, True, TEXT_MIST)
                is_bonus = "+" in pts or "x1" in pts
                p_col = GOLD_LIGHT if is_bonus else TEXT_CREAM
                p_surf = b_font.render(pts, True, p_col)
                self.screen.blit(a_surf, (inner.left + 14, ry))
                self.screen.blit(
                    p_surf, (inner.right - 14 - p_surf.get_width(), ry)
                )

        self._draw_action_button(
            close_btn,
            "Close",
            enabled=True,
            hovered=close_btn.collidepoint(self.mouse_pos),
            pressed=self._pressed_ui_btn == "modal_rules_close",
            primary=True,
        )

    def run(self, seed: int | None = None) -> None:
        """Start the main 60 FPS game loop and auto-save on exit."""
        if seed is not None:
            self.start_new_deal(seed=seed)
        elif not self._restored_active_game:
            self.open_new_deal_dialog()
        running = True
        try:
            while running:
                dt = self.clock.tick(FPS) / 1000.0
                for event in pygame.event.get():
                    if not self.handle_event(event):
                        running = False
                        break
                self.update(dt)
                self.draw()
                pygame.display.flip()
        finally:
            self.save_state()
            pygame.quit()
