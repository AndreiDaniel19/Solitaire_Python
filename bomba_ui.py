"""Compact 3D Bomba Royal Archives HUD and 2-step Theme Customization Menu."""

from dataclasses import dataclass
import math

import pygame

from board import Board
from card_renderer import CardRenderer
from scoring import GameSession
from theme import ThemeManager

GOLD_SPECULAR = (255, 242, 186)
GOLD_LIGHT = (244, 206, 118)
GOLD_BASE = (198, 154, 72)
GOLD_SHADOW = (118, 84, 34)
BRONZE_DARK = (62, 42, 16)

ENAMEL_TOP = (24, 54, 66)
ENAMEL_BOT = (10, 22, 29)
WELL_TOP = (7, 16, 22)
WELL_BOT = (14, 30, 38)

TEXT_CREAM = (248, 242, 228)
TEXT_MIST = (188, 200, 210)
TEXT_DIM = (138, 152, 164)


@dataclass
class BombaLayout:
    """Responsive HUD and strict sunken-velvet playfield geometry."""

    felt_rect: pygame.Rect
    card_w: int
    card_h: int
    left_badge: pygame.Rect
    right_badge: pygame.Rect
    fullscreen_btn: pygame.Rect
    chrono_bar: pygame.Rect
    chrono_center: tuple[int, int]
    chrono_radius: int
    dock_box: pygame.Rect
    dock_btns: dict[str, pygame.Rect]
    pill_auto: pygame.Rect


@dataclass
class ThemeMenuRects:
    """Hit rectangles for the 2-step Themes & Customization modal."""

    box: pygame.Rect
    category_rects: dict[str, pygame.Rect]
    option_rects: list[pygame.Rect]
    back_btn: pygame.Rect | None
    close_btn: pygame.Rect
    option_indices: list[int]
    prev_btn: pygame.Rect | None = None
    next_btn: pygame.Rect | None = None
    subpage: int = 0
    page_count: int = 1


class BombaUI:
    """Renders compact 3D metallic gold HUD and 2-step theme gallery."""

    def __init__(self) -> None:
        self._panel_cache: dict[
            tuple[int, int, int, bool], pygame.Surface
        ] = {}
        self._well_cache: dict[tuple[int, int, int], pygame.Surface] = {}
        self._chrono_cache: dict[int, pygame.Surface] = {}

        self._f_ribbon = self._font("georgia", 10, bold=True)
        self._f_crest = self._font("georgia", 17, bold=True)
        self._f_modal_t = self._font("georgia", 19, bold=True)
        self._f_hdr = self._font("georgia", 13, bold=True)
        self._f_sec = self._font("segoeui", 11, bold=True)
        self._f_row = self._font("segoeui", 12)
        self._f_row_b = self._font("segoeui", 12, bold=True)
        self._f_tiny = self._font("segoeui", 10, bold=True)
        self._f_micro = self._font("segoeui", 9, bold=True)
        self._f_score = self._font("georgia", 17, bold=True)
        self._f_clock = self._font("georgia", 15, bold=True)

    @staticmethod
    def _font(
        family: str,
        size: int,
        bold: bool = False,
    ) -> pygame.font.Font:
        """Load a system font with safe fallback to Pygame's default."""
        loaded = pygame.font.SysFont(family, size, bold=bold)
        return loaded if loaded is not None else pygame.font.Font(None, size)

    def compute_layout(self, win_w: int, win_h: int) -> BombaLayout:
        """Compute slim top/bottom HUD and strict sunken-velvet card bounds."""
        cx = win_w // 2
        compact = win_h < 620

        # Sunken 3D velvet felt safe zone (strictly inside carved wood rails!)
        felt_left = int(round(win_w * 0.185))
        felt_right = int(round(win_w * 0.815))
        felt_top = int(round(win_h * 0.220))
        felt_bottom = int(round(win_h * 0.782))
        felt_rect = pygame.Rect(
            felt_left,
            felt_top,
            max(420, felt_right - felt_left),
            max(260, felt_bottom - felt_top),
        )

        # Dynamic card size proportional to velvet area so cards never spill
        h_target = int(round(felt_rect.height * 0.268))
        max_cw = int((felt_rect.width - 6 * 12) / 7)
        card_w = max(
            52, min(94, min(int(round(h_target * 0.712)), max_cw))
        )
        card_h = int(round(card_w / 0.712))

        # Slim Top HUD (sits strictly above felt_top over top wood/library)
        cb_w = 368 if compact else 412
        cb_h = 44 if compact else 50
        cb_y = 21 if compact else 24
        chrono_bar = pygame.Rect(cx - cb_w // 2, cb_y, cb_w, cb_h)
        chrono_radius = 25 if compact else 29
        chrono_center = (cx, chrono_bar.centery)

        badge_w = min(226, max(168, chrono_bar.left - 28))
        badge_h = 42 if compact else 46
        badge_y = cb_y + 1
        left_badge = pygame.Rect(16, badge_y, badge_w, badge_h)
        right_badge = pygame.Rect(
            win_w - 16 - badge_w, badge_y, badge_w, badge_h
        )
        fullscreen_btn = pygame.Rect(
            right_badge.right - 38,
            right_badge.centery - 12,
            28,
            24,
        )

        # Slim Floating Bottom Dock (centered on foreground wood rail)
        dock_h = 48 if compact else 54
        dock_w = min(650, max(520, int(win_w * 0.49)))
        dock_box = pygame.Rect(
            cx - dock_w // 2, win_h - dock_h - 6, dock_w, dock_h
        )

        med_sz = 48 if compact else 54
        center_med = pygame.Rect(0, 0, med_sz, med_sz)
        center_med.center = (cx, dock_box.top + dock_h // 2 - 4)

        dock_btns: dict[str, pygame.Rect] = {"new_deal": center_med}
        bw, bh = 58, 38 if compact else 42
        by = dock_box.top + 3

        l_keys = ("undo", "redo", "hint")
        l_span = center_med.left - (dock_box.left + 18)
        l_step = l_span // len(l_keys)
        for i, k in enumerate(l_keys):
            bx = dock_box.left + 18 + i * l_step + (l_step - bw) // 2
            dock_btns[k] = pygame.Rect(bx, by, bw, bh)

        r_keys = ("restart", "themes", "statistics", "rules")
        bw_r = 52
        r_start = center_med.right + 6
        r_span = (dock_box.right - 16) - r_start
        r_step = r_span // len(r_keys)
        for i, k in enumerate(r_keys):
            bx = r_start + i * r_step + (r_step - bw_r) // 2
            dock_btns[k] = pygame.Rect(bx, by, bw_r, bh)

        pill_auto = pygame.Rect(cx - 104, dock_box.top - 22, 208, 19)

        return BombaLayout(
            felt_rect=felt_rect,
            card_w=card_w,
            card_h=card_h,
            left_badge=left_badge,
            right_badge=right_badge,
            fullscreen_btn=fullscreen_btn,
            chrono_bar=chrono_bar,
            chrono_center=chrono_center,
            chrono_radius=chrono_radius,
            dock_box=dock_box,
            dock_btns=dock_btns,
            pill_auto=pill_auto,
        )

    def compute_theme_menu_rects(
        self,
        win_w: int,
        win_h: int,
        page: str,
        option_count: int,
        subpage: int = 0,
    ) -> ThemeMenuRects:
        """Compute modal rectangles for the 2-step Customization Menu."""
        if page == "hub":
            bw = min(592, win_w - 40)
            bh = min(330, win_h - 36)
            box = pygame.Rect(0, 0, bw, bh)
            box.center = (win_w // 2, win_h // 2)

            gap = 16
            cw = (bw - 56 - 2 * gap) // 3
            ch = bh - 134
            sx = box.left + 28
            cy = box.top + 74
            cats = {
                "tables": pygame.Rect(sx, cy, cw, ch),
                "backs": pygame.Rect(sx + cw + gap, cy, cw, ch),
                "faces": pygame.Rect(sx + 2 * (cw + gap), cy, cw, ch),
            }
            close_btn = pygame.Rect(0, 0, 156, 36)
            close_btn.topleft = (
                box.centerx - close_btn.width // 2,
                box.bottom - 48,
            )
            return ThemeMenuRects(
                box=box,
                category_rects=cats,
                option_rects=[],
                back_btn=None,
                close_btn=close_btn,
                option_indices=[],
            )

        cols = 3 if page == "faces" else 4
        rows = 2
        per_page = cols * rows
        page_count = max(1, math.ceil(option_count / per_page))
        cur_sub = max(0, min(subpage, page_count - 1))
        start_i = cur_sub * per_page
        end_i = min(option_count, start_i + per_page)
        indices = list(range(start_i, end_i))

        bw = min(684 if cols == 4 else 588, win_w - 36)
        bh = min(428, win_h - 28)
        box = pygame.Rect(0, 0, bw, bh)
        box.center = (win_w // 2, win_h // 2)

        gx = box.left + 24
        gy = box.top + 66
        gw = bw - 48
        gh = bh - 128
        h_gap = 14
        v_gap = 12
        tw = (gw - (cols - 1) * h_gap) // cols
        th = (gh - (rows - 1) * v_gap) // rows

        opts: list[pygame.Rect] = []
        for slot in range(len(indices)):
            r_idx, c_idx = divmod(slot, cols)
            opts.append(
                pygame.Rect(
                    gx + c_idx * (tw + h_gap),
                    gy + r_idx * (th + v_gap),
                    tw,
                    th,
                )
            )

        by = box.bottom - 48
        if page_count > 1:
            back_btn = pygame.Rect(box.left + 24, by, 126, 36)
            prev_btn = pygame.Rect(box.centerx - 120, by + 1, 76, 34)
            next_btn = pygame.Rect(box.centerx + 44, by + 1, 76, 34)
            close_btn = pygame.Rect(box.right - 24 - 124, by, 124, 36)
        else:
            prev_btn = None
            next_btn = None
            back_btn = pygame.Rect(0, 0, 168, 36)
            close_btn = pygame.Rect(0, 0, 144, 36)
            tot = back_btn.width + 16 + close_btn.width
            bx = box.centerx - tot // 2
            back_btn.topleft = (bx, by)
            close_btn.topleft = (back_btn.right + 16, by)

        return ThemeMenuRects(
            box=box,
            category_rects={},
            option_rects=opts,
            back_btn=back_btn,
            close_btn=close_btn,
            option_indices=indices,
            prev_btn=prev_btn,
            next_btn=next_btn,
            subpage=cur_sub,
            page_count=page_count,
        )

    # --- Cached 3D Beveled Plaques & Sunken Wells ---

    def _get_3d_panel(
        self,
        size: tuple[int, int],
        radius: int = 12,
        gems: bool = True,
    ) -> pygame.Surface:
        """Return a cached 3D metallic-gold & shaded-enamel plaque surface."""
        key = (size[0], size[1], radius, gems)
        cached = self._panel_cache.get(key)
        if cached is not None:
            return cached

        pad = 7
        w, h = size
        surf = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)

        for step in range(3, 0, -1):
            grow = step * 2
            sr = pygame.Rect(
                pad - grow // 2 + 2,
                pad - grow // 2 + 3 + step,
                w + grow,
                h + grow,
            )
            pygame.draw.rect(
                surf,
                (0, 0, 0, 42 * (4 - step)),
                sr,
                border_radius=radius + step,
            )

        frame_grad = pygame.Surface((w, h), pygame.SRCALPHA)
        for y in range(h):
            t = y / max(1, h - 1)
            if t < 0.35:
                col = self._lerp(GOLD_SPECULAR, GOLD_LIGHT, t / 0.35)
            else:
                col = self._lerp(GOLD_LIGHT, GOLD_SHADOW, (t - 0.35) / 0.65)
            pygame.draw.line(frame_grad, (*col, 240), (0, y), (w, y))

        mask = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(
            mask,
            (255, 255, 255, 255),
            mask.get_rect(),
            border_radius=radius,
        )
        frame_grad.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        surf.blit(frame_grad, (pad, pad))

        outer = pygame.Rect(pad, pad, w, h)
        pygame.draw.rect(
            surf, BRONZE_DARK, outer, width=1, border_radius=radius
        )

        body_r = outer.inflate(-4, -4)
        rad_in = max(3, radius - 2)
        enamel = pygame.Surface(body_r.size, pygame.SRCALPHA)
        bh = max(1, body_r.height)
        for y in range(bh):
            col = self._lerp(ENAMEL_TOP, ENAMEL_BOT, y / max(1, bh - 1))
            pygame.draw.line(enamel, (*col, 222), (0, y), (body_r.width, y))
        emask = pygame.Surface(body_r.size, pygame.SRCALPHA)
        pygame.draw.rect(
            emask,
            (255, 255, 255, 255),
            emask.get_rect(),
            border_radius=rad_in,
        )
        enamel.blit(emask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        surf.blit(enamel, body_r.topleft)

        pygame.draw.line(
            surf,
            (0, 0, 0, 145),
            (body_r.left + rad_in, body_r.top + 1),
            (body_r.right - rad_in, body_r.top + 1),
            1,
        )

        if gems and w >= 120 and h >= 40:
            for gx, gy in (
                (outer.left + 5, outer.top + 5),
                (outer.right - 5, outer.top + 5),
                (outer.left + 5, outer.bottom - 5),
                (outer.right - 5, outer.bottom - 5),
            ):
                self._draw_3d_gem(surf, (gx, gy), 3)

        self._panel_cache[key] = surf
        return surf

    def draw_3d_panel(
        self,
        target: pygame.Surface,
        rect: pygame.Rect,
        *,
        radius: int = 12,
        gems: bool = True,
    ) -> None:
        """Blit a cached 3D metallic-gold & enamel plaque at rect."""
        surf = self._get_3d_panel(rect.size, radius=radius, gems=gems)
        target.blit(surf, (rect.x - 7, rect.y - 7))

    def draw_3d_well(
        self,
        target: pygame.Surface,
        rect: pygame.Rect,
        radius: int = 7,
    ) -> None:
        """Draw a cached 3D sunken inner box with top shadow & bottom rim."""
        key = (rect.width, rect.height, radius)
        cached = self._well_cache.get(key)
        if cached is None:
            w, h = rect.size
            cached = pygame.Surface((w, h), pygame.SRCALPHA)
            for y in range(h):
                col = self._lerp(WELL_TOP, WELL_BOT, y / max(1, h - 1))
                pygame.draw.line(cached, (*col, 212), (0, y), (w, y))
            mask = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(
                mask,
                (255, 255, 255, 255),
                mask.get_rect(),
                border_radius=radius,
            )
            cached.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            pygame.draw.rect(
                cached, (*GOLD_SHADOW, 175), cached.get_rect(), 1, radius
            )
            pygame.draw.line(
                cached, (0, 0, 0, 160), (radius, 1), (w - radius, 1), 2
            )
            self._well_cache[key] = cached
        target.blit(cached, rect.topleft)

    @staticmethod
    def _lerp(
        c1: tuple[int, int, int],
        c2: tuple[int, int, int],
        t: float,
    ) -> tuple[int, int, int]:
        """Linearly interpolate between two RGB colors."""
        k = max(0.0, min(1.0, t))
        return (
            int(c1[0] + (c2[0] - c1[0]) * k),
            int(c1[1] + (c2[1] - c1[1]) * k),
            int(c1[2] + (c2[2] - c1[2]) * k),
        )

    @staticmethod
    def _draw_3d_gem(
        target: pygame.Surface,
        center: tuple[int, int],
        size: int,
    ) -> None:
        """Render a 4-facet 3D sapphire diamond gem in a gold bezel."""
        cx, cy = center
        top, right = (cx, cy - size), (cx + size, cy)
        bot, left = (cx, cy + size), (cx - size, cy)
        pygame.draw.polygon(target, (195, 236, 255), [center, left, top])
        pygame.draw.polygon(target, (112, 184, 248), [center, top, right])
        pygame.draw.polygon(target, (56, 122, 206), [center, bot, left])
        pygame.draw.polygon(target, (24, 64, 136), [center, right, bot])
        pygame.draw.polygon(
            target, GOLD_SPECULAR, [top, right, bot, left], 1
        )

    @staticmethod
    def _draw_star4(
        target: pygame.Surface,
        center: tuple[int, int],
        outer: int,
        color: tuple[int, int, int] = GOLD_SPECULAR,
    ) -> None:
        """Draw a crisp 4-point heraldic golden star."""
        cx, cy = center
        inner = max(1, outer // 3)
        pts = [
            (cx, cy - outer),
            (cx + inner, cy - inner),
            (cx + outer, cy),
            (cx + inner, cy + inner),
            (cx, cy + outer),
            (cx - inner, cy + inner),
            (cx - outer, cy),
            (cx - inner, cy - inner),
        ]
        pygame.draw.polygon(target, color, pts)

    def draw_3d_ribbon(
        self,
        target: pygame.Surface,
        center: tuple[int, int],
        text: str,
        *,
        width: int | None = None,
        height: int = 16,
        gold_text: bool = True,
        stars: bool = True,
    ) -> pygame.Rect:
        """Render a slim 3D beveled bronze-and-gold heraldic nameplate."""
        lbl = self._f_ribbon.render(
            text, True, GOLD_SPECULAR if gold_text else TEXT_CREAM
        )
        pad = 36 if stars else 22
        w = width if width is not None else lbl.get_width() + pad
        cx, cy = center
        hw, hh = w // 2, height // 2
        pts = [
            (cx - hw, cy),
            (cx - hw + 7, cy - hh),
            (cx + hw - 7, cy - hh),
            (cx + hw, cy),
            (cx + hw - 7, cy + hh),
            (cx - hw + 7, cy + hh),
        ]
        pygame.draw.polygon(target, (18, 32, 40), pts)
        pygame.draw.lines(target, GOLD_SPECULAR, False, pts[:4], 1)
        pygame.draw.lines(
            target, GOLD_BASE, False, [pts[3], pts[4], pts[5], pts[0]], 1
        )
        if stars:
            self._draw_star4(target, (cx - hw + 10, cy), 3)
            self._draw_star4(target, (cx + hw - 10, cy), 3)
        target.blit(
            lbl, (cx - lbl.get_width() // 2, cy - lbl.get_height() // 2)
        )
        return pygame.Rect(cx - hw, cy - hh, w, height)

    def draw_modal_frame(
        self,
        target: pygame.Surface,
        box: pygame.Rect,
        title_text: str,
        accent: tuple[int, int, int] = GOLD_LIGHT,
    ) -> None:
        """Render a 3D sculpted Royal Archives modal frame with Bomba crest."""
        self.draw_3d_panel(target, box, radius=14, gems=True)
        self.draw_3d_ribbon(
            target,
            (box.centerx, box.top),
            "BOMBA STUDIOS • ROYAL ARCHIVES",
            gold_text=True,
            stars=True,
        )
        t_shadow = self._f_modal_t.render(title_text, True, (0, 0, 0))
        t_surf = self._f_modal_t.render(title_text, True, accent)
        tx = box.centerx - t_surf.get_width() // 2
        target.blit(t_shadow, (tx + 1, box.top + 18))
        target.blit(t_surf, (tx, box.top + 17))
        dy = box.top + 46
        pygame.draw.line(
            target, GOLD_SHADOW, (box.left + 26, dy), (box.right - 26, dy), 1
        )
        self._draw_star4(target, (box.centerx, dy), 4)

    # --- Slim Compact HUD Renderers (Leaves 3D Table Unobstructed!) ---

    def draw_all(
        self,
        target: pygame.Surface,
        layout: BombaLayout,
        *,
        board: Board,
        session: GameSession,
        mouse_pos: tuple[int, int],
        pressed_btn: str | None,
        can_undo: bool,
        can_redo: bool,
        has_hint: bool,
        can_auto: bool,
        interactive: bool,
    ) -> None:
        """Render slim top badges, 3D chronometer, and compact bottom dock."""
        self._draw_top_hud(
            target,
            layout,
            board,
            session,
            mouse_pos,
            pressed_btn,
            interactive,
        )
        has_cards = bool(
            board.stock
            or board.waste
            or any(board.tableau)
            or any(board.foundations.values())
        )
        self._draw_bottom_dock(
            target,
            layout,
            session,
            mouse_pos,
            pressed_btn,
            can_undo=can_undo,
            can_redo=can_redo,
            has_hint=has_hint,
            can_auto=can_auto,
            has_cards=has_cards,
            interactive=interactive,
        )

    def _draw_top_hud(
        self,
        target: pygame.Surface,
        layout: BombaLayout,
        board: Board,
        session: GameSession,
        mouse_pos: tuple[int, int],
        pressed_btn: str | None,
        interactive: bool,
    ) -> None:
        """Draw slim corner badges & compact 3D brass chronometer crest."""
        # 1. Slim Left Badge: Klondike mode + Streak + Bomba Production tag
        lb = layout.left_badge
        self.draw_3d_panel(target, lb, radius=10)
        m_txt = f"KLONDIKE  •  DRAW {board.draw_count}"
        s_txt = f"WIN STREAK: {session.current_streak}"
        m_surf = self._f_tiny.render(m_txt, True, GOLD_SPECULAR)
        s_surf = self._f_micro.render(s_txt, True, TEXT_MIST)
        target.blit(
            m_surf, (lb.centerx - m_surf.get_width() // 2, lb.top + 6)
        )
        target.blit(
            s_surf, (lb.centerx - s_surf.get_width() // 2, lb.top + 21)
        )
        self.draw_3d_ribbon(
            target,
            (lb.centerx, lb.bottom + 1),
            "A 'BOMBA' PRODUCTION",
            height=14,
            stars=False,
        )

        # 2. Slim Right Badge: Best, Win Rate, Foundation %, and F11 button
        rb = layout.right_badge
        self.draw_3d_panel(target, rb, radius=10)
        tot_f = sum(len(p) for p in board.foundations.values())
        pct = int(round((tot_f / 52.0) * 100))
        best_str = (
            f"BEST: {session.best_score:,}  •  "
            f"TIME: {session.formatted_best_time}"
        )
        r1 = self._f_micro.render(best_str, True, GOLD_SPECULAR)
        r2 = self._f_micro.render(
            f"WIN: {session.win_rate:.0f}%  •  FOUND: {pct}%",
            True,
            TEXT_MIST,
        )
        text_area_cx = (rb.left + 10 + layout.fullscreen_btn.left - 4) // 2
        target.blit(r1, (text_area_cx - r1.get_width() // 2, rb.top + 6))
        target.blit(r2, (text_area_cx - r2.get_width() // 2, rb.top + 21))

        fb = layout.fullscreen_btn
        fb_hov = interactive and fb.collidepoint(mouse_pos)
        fb_prs = fb_hov and pressed_btn == "tr_fullscreen"
        f_rect = fb.move(0, 1) if fb_prs else fb
        pygame.draw.rect(
            target,
            (38, 72, 86) if fb_hov else (18, 36, 46),
            f_rect,
            border_radius=5,
        )
        pygame.draw.rect(
            target,
            GOLD_SPECULAR if fb_hov else GOLD_BASE,
            f_rect,
            1,
            border_radius=5,
        )
        fl = self._f_micro.render("F11", True, GOLD_SPECULAR)
        target.blit(
            fl,
            (
                f_rect.centerx - fl.get_width() // 2,
                f_rect.centery - fl.get_height() // 2,
            ),
        )

        # 3. Center Royal Crest Ribbon + Compact 3D Brass Gear Chronometer
        cb = layout.chrono_bar
        self.draw_3d_ribbon(
            target,
            (cb.centerx, 11),
            "SOLITAIRE • ROYAL ARCHIVES  —  BY 'BOMBA'",
            height=15,
            gold_text=True,
            stars=True,
        )
        self.draw_3d_panel(target, cb, radius=16, gems=False)

        scorer = session.scorer
        timer = session.timer
        mult = (
            scorer.won_multiplier
            if scorer.won_multiplier is not None
            else timer.multiplier
        )

        gl = layout.chrono_center[0] - layout.chrono_radius - 6
        lcx = (cb.left + 10 + gl) // 2
        sv = self._f_score.render(
            f"{scorer.display_score:,}", True, TEXT_CREAM
        )
        sl = self._f_micro.render(
            f"SCORE  •  DECK {len(board.stock)}", True, TEXT_MIST
        )
        target.blit(sv, (lcx - sv.get_width() // 2, cb.top + 4))
        target.blit(sl, (lcx - sl.get_width() // 2, cb.bottom - 16))

        gr = layout.chrono_center[0] + layout.chrono_radius + 6
        rcx = (gr + cb.right - 10) // 2
        mv_col = GOLD_SPECULAR if mult > 1.005 else TEXT_CREAM
        mv = self._f_row_b.render(f"x{mult:.2f}", True, mv_col)
        ml = self._f_micro.render(
            f"MULT  •  MOVES {scorer.moves}", True, TEXT_MIST
        )
        target.blit(mv, (rcx - mv.get_width() // 2, cb.top + 6))
        target.blit(ml, (rcx - ml.get_width() // 2, cb.bottom - 16))

        pad = 16
        chrono_surf = self._get_3d_chronometer(layout.chrono_radius)
        target.blit(
            chrono_surf,
            (
                layout.chrono_center[0] - layout.chrono_radius - pad,
                layout.chrono_center[1] - layout.chrono_radius - pad,
            ),
        )
        tv = self._f_clock.render(timer.formatted, True, TEXT_CREAM)
        cx, cy = layout.chrono_center
        target.blit(
            tv, (cx - tv.get_width() // 2, cy - tv.get_height() // 2)
        )

    def _get_3d_chronometer(self, radius: int) -> pygame.Surface:
        """Build cached compact 3D interlocking brass gears & glass dial."""
        cached = self._chrono_cache.get(radius)
        if cached is not None:
            return cached
        pad = 16
        sz = (radius + pad) * 2
        surf = pygame.Surface((sz, sz), pygame.SRCALPHA)
        cx = cy = radius + pad

        for ox, oy, sub_r in (
            (-radius + 3, -radius + 8, 10),
            (radius - 3, -radius + 8, 10),
            (-radius + 4, radius - 8, 10),
            (radius - 4, radius - 8, 10),
        ):
            self._paint_3d_gear(
                surf, (cx + ox, cy + oy), sub_r, teeth=8, dark=True
            )

        pygame.draw.circle(surf, (0, 0, 0, 140), (cx + 1, cy + 3), radius + 4)
        self._paint_3d_gear(surf, (cx, cy), radius, teeth=16, dark=False)
        pygame.draw.circle(surf, (10, 22, 32), (cx, cy), radius - 4)
        pygame.draw.circle(surf, GOLD_BASE, (cx, cy), radius - 7, 1)

        glass = pygame.Surface((sz, sz), pygame.SRCALPHA)
        pygame.draw.ellipse(
            glass,
            (255, 255, 255, 24),
            pygame.Rect(
                cx - radius + 8,
                cy - radius + 6,
                (radius - 8) * 2,
                radius - 5,
            ),
        )
        surf.blit(glass, (0, 0))
        self._chrono_cache[radius] = surf
        return surf

    def _paint_3d_gear(
        self,
        surf: pygame.Surface,
        center: tuple[int, int],
        radius: int,
        *,
        teeth: int,
        dark: bool,
    ) -> None:
        """Render a 3D bevel-lit brass cogwheel onto surf."""
        cx, cy = center
        hi = GOLD_BASE if dark else GOLD_SPECULAR
        mid = GOLD_SHADOW if dark else GOLD_LIGHT
        lo = BRONZE_DARK if dark else GOLD_SHADOW
        for idx in range(teeth):
            ang = (2.0 * math.pi * idx) / teeth
            a1, a2 = ang - 0.09, ang + 0.09
            ri, ro = radius - 2, radius + 4
            pts = [
                (
                    int(round(cx + ri * math.cos(a1 - 0.04))),
                    int(round(cy + ri * math.sin(a1 - 0.04))),
                ),
                (
                    int(round(cx + ro * math.cos(a1))),
                    int(round(cy + ro * math.sin(a1))),
                ),
                (
                    int(round(cx + ro * math.cos(a2))),
                    int(round(cy + ro * math.sin(a2))),
                ),
                (
                    int(round(cx + ri * math.cos(a2 + 0.04))),
                    int(round(cy + ri * math.sin(a2 + 0.04))),
                ),
            ]
            pygame.draw.polygon(
                surf, hi if math.sin(ang) < 0 else mid, pts
            )
            pygame.draw.polygon(surf, lo, pts, 1)

        pygame.draw.circle(surf, lo, center, radius)
        pygame.draw.circle(surf, mid, center, radius - 1)
        pygame.draw.circle(surf, hi, (cx, cy - 1), radius - 2, 2)

    def _draw_bottom_dock(
        self,
        target: pygame.Surface,
        layout: BombaLayout,
        session: GameSession,
        mouse_pos: tuple[int, int],
        pressed_btn: str | None,
        *,
        can_undo: bool,
        can_redo: bool,
        has_hint: bool,
        can_auto: bool,
        has_cards: bool,
        interactive: bool,
    ) -> None:
        """Render slim 3D dock centered on the bottom carved wooden rail."""
        if can_auto and interactive:
            pa = layout.pill_auto
            hov_a = pa.collidepoint(mouse_pos)
            ps = pygame.Surface(pa.size, pygame.SRCALPHA)
            pygame.draw.rect(
                ps,
                (40, 72, 82, 236) if hov_a else (14, 30, 38, 222),
                ps.get_rect(),
                border_radius=9,
            )
            pygame.draw.rect(
                ps, GOLD_SPECULAR, ps.get_rect(), 1, border_radius=9
            )
            target.blit(ps, pa.topleft)
            al = self._f_micro.render(
                "AUTO-COMPLETE READY  (A)", True, GOLD_SPECULAR
            )
            target.blit(
                al,
                (
                    pa.centerx - al.get_width() // 2,
                    pa.centery - al.get_height() // 2,
                ),
            )

        db = layout.dock_box
        self.draw_3d_panel(target, db, radius=20, gems=False)

        items = (
            ("undo", "undo", "UNDO", can_undo, "bar_undo"),
            ("redo", "redo", "REDO", can_redo, "bar_redo"),
            ("hint", "hint", "HINT", has_hint, "bar_hint"),
            ("restart", "restart", "RETRY", has_cards, "bar_restart"),
            ("themes", "palette", "THEMES", True, "bar_themes"),
            ("statistics", "stats", "STATS", True, "top_session"),
            ("rules", "crown", "RULES", True, "bar_rules"),
        )
        for key, ik, cap, en, pid in items:
            r = layout.dock_btns[key]
            hov = interactive and en and r.collidepoint(mouse_pos)
            prs = hov and pressed_btn == pid
            self._draw_3d_dock_item(target, r, ik, cap, en, hov, prs)

        # Raised center 3D New Deal medallion
        med = layout.dock_btns["new_deal"]
        hov = interactive and med.collidepoint(mouse_pos)
        prs = hov and pressed_btn == "bar_deal"
        mc = (med.centerx, med.centery - 2 + (1 if prs else 0))
        mr = med.width // 2 - 4
        pygame.draw.circle(target, (0, 0, 0), (mc[0] + 1, mc[1] + 2), mr + 4)
        pygame.draw.circle(target, BRONZE_DARK, mc, mr + 3)
        pygame.draw.circle(
            target, GOLD_SPECULAR if hov else GOLD_LIGHT, mc, mr + 1
        )
        pygame.draw.circle(target, (14, 32, 40), mc, mr - 2)
        for ang, ox in ((14, -3), (-12, 4)):
            cs = pygame.Surface((13, 18), pygame.SRCALPHA)
            pygame.draw.rect(
                cs, GOLD_SPECULAR, cs.get_rect(), border_radius=2
            )
            pygame.draw.rect(
                cs,
                (18, 36, 50),
                cs.get_rect().inflate(-3, -3),
                border_radius=1,
            )
            rot = pygame.transform.rotate(cs, ang)
            target.blit(
                rot,
                (
                    mc[0] + ox - rot.get_width() // 2,
                    mc[1] - rot.get_height() // 2,
                ),
            )
        pill = pygame.Rect(0, 0, 56, 12)
        pill.center = (mc[0], mc[1] + mr + 1)
        pygame.draw.rect(target, (12, 24, 30), pill, border_radius=5)
        pygame.draw.rect(
            target,
            GOLD_SPECULAR if hov else GOLD_BASE,
            pill,
            1,
            border_radius=5,
        )
        nl = self._f_micro.render(
            "DEAL", True, GOLD_SPECULAR if hov else TEXT_CREAM
        )
        target.blit(
            nl,
            (
                pill.centerx - nl.get_width() // 2,
                pill.centery - nl.get_height() // 2,
            ),
        )

        self.draw_3d_ribbon(
            target,
            (db.centerx, db.bottom + 1),
            "DESIGNED & DEVELOPED BY 'BOMBA'  •  © BOMBA STUDIOS",
            height=13,
            gold_text=True,
            stars=False,
        )

    def _draw_3d_dock_item(
        self,
        target: pygame.Surface,
        rect: pygame.Rect,
        icon_kind: str,
        label: str,
        enabled: bool,
        hovered: bool,
        pressed: bool,
    ) -> None:
        """Render a compact 3D circular medallion button on the dock."""
        dy = 1 if pressed else 0
        ic = (rect.centerx, rect.top + 13 + dy)
        r = 11
        pygame.draw.circle(target, (0, 0, 0), (ic[0] + 1, ic[1] + 2), r + 1)
        if not enabled:
            bg, bdr, fg = (16, 24, 30), (68, 78, 88), (92, 102, 112)
        elif hovered:
            bg, bdr, fg = (38, 76, 90), GOLD_SPECULAR, GOLD_SPECULAR
        else:
            bg, bdr, fg = (20, 42, 54), GOLD_BASE, GOLD_LIGHT
        pygame.draw.circle(target, bg, ic, r)
        pygame.draw.circle(target, bdr, ic, r, 2 if hovered else 1)
        self._draw_icon(target, ic, icon_kind, fg, scale=0.82)

        cs = self._f_micro.render(
            label,
            True,
            GOLD_SPECULAR if hovered else (TEXT_CREAM if enabled else fg),
        )
        target.blit(
            cs, (rect.centerx - cs.get_width() // 2, rect.top + 26 + dy)
        )

    # --- 2-Step Themes & Customization Modal Renderer ---

    def draw_themes_modal(
        self,
        target: pygame.Surface,
        page: str,
        rects: ThemeMenuRects,
        *,
        theme: ThemeManager,
        renderer: CardRenderer,
        mouse_pos: tuple[int, int],
    ) -> None:
        """Render Step 1 (3 categories) or Step 2 (full options gallery)."""
        titles = {
            "hub": "THEMES & CUSTOMIZATION",
            "tables": f"3D GAMING TABLES  ({len(theme.backgrounds)} OPTIONS)",
            "backs": f"ROYAL CARD BACKS  ({len(theme.card_backs)} OPTIONS)",
            "faces": f"CARD FACE STYLES  ({len(theme.palettes)} OPTIONS)",
        }
        self.draw_modal_frame(
            target, rects.box, titles.get(page, "CUSTOMIZATION"), GOLD_SPECULAR
        )

        if page == "hub":
            sub = self._f_row.render(
                "Choose a customization category to browse all designs:",
                True,
                TEXT_MIST,
            )
            target.blit(
                sub,
                (rects.box.centerx - sub.get_width() // 2, rects.box.top + 50),
            )
            cards = [
                (
                    "tables",
                    "3D TABLES",
                    theme.background_label,
                    f"{len(theme.backgrounds)} TABLES  ›",
                ),
                (
                    "backs",
                    "CARD BACKS",
                    theme.card_back_label,
                    f"{len(theme.card_backs)} DESIGNS  ›",
                ),
                (
                    "faces",
                    "CARD FACES",
                    theme.palette.name,
                    f"{len(theme.palettes)} STYLES  ›",
                ),
            ]
            for key, hdr, active_name, count_txt in cards:
                cr = rects.category_rects[key]
                hov = cr.collidepoint(mouse_pos)
                self.draw_3d_well(target, cr, radius=10)
                if hov:
                    pygame.draw.rect(
                        target, GOLD_SPECULAR, cr, width=2, border_radius=10
                    )

                hs = self._f_hdr.render(hdr, True, GOLD_SPECULAR)
                target.blit(
                    hs, (cr.centerx - hs.get_width() // 2, cr.top + 10)
                )

                # Live visual preview inside category card
                if key == "tables":
                    tw = min(cr.width - 24, 132)
                    th = max(48, min(cr.height - 92, int(tw * 0.58)))
                    prev = renderer.get_table_thumbnail(
                        theme.background_index, (tw, th)
                    )
                elif key == "backs":
                    th = max(56, min(cr.height - 88, 86))
                    tw = int(round(th * 0.71))
                    prev = renderer.get_back_thumbnail(
                        theme.back_index, (tw, th)
                    )
                else:
                    th = max(56, min(cr.height - 86, 88))
                    tw = min(cr.width - 16, int(round(th * 1.48)))
                    prev = renderer.get_face_preview(
                        theme.palette_index, (tw, th)
                    )

                px = cr.centerx - prev.get_width() // 2
                py = cr.top + 34 + (cr.height - 86 - prev.get_height()) // 2
                if key != "faces":
                    sh_rect = pygame.Rect(
                        px + 2, py + 3, prev.get_width(), prev.get_height()
                    )
                    pygame.draw.rect(
                        target, (0, 0, 0), sh_rect, border_radius=6
                    )
                target.blit(prev, (px, py))

                ns = self._f_tiny.render(active_name, True, TEXT_CREAM)
                target.blit(
                    ns, (cr.centerx - ns.get_width() // 2, cr.bottom - 44)
                )

                pill = pygame.Rect(0, 0, cr.width - 28, 20)
                pill.center = (cr.centerx, cr.bottom - 16)
                pygame.draw.rect(
                    target,
                    (40, 74, 86) if hov else (18, 36, 46),
                    pill,
                    border_radius=9,
                )
                pygame.draw.rect(
                    target,
                    GOLD_SPECULAR if hov else GOLD_BASE,
                    pill,
                    1,
                    border_radius=9,
                )
                cs = self._f_micro.render(count_txt, True, GOLD_SPECULAR)
                target.blit(
                    cs,
                    (
                        pill.centerx - cs.get_width() // 2,
                        pill.centery - cs.get_height() // 2,
                    ),
                )
            return

        # Step 2: Paginated options gallery for tables / backs / faces
        for idx, tile in zip(rects.option_indices, rects.option_rects):
            hov = tile.collidepoint(mouse_pos)
            if page == "tables":
                active = idx == theme.background_index
                label = theme.table_label_at(idx)
                pw = tile.width - 16
                ph = max(44, tile.height - 34)
                prev = renderer.get_table_thumbnail(idx, (pw, ph))
            elif page == "backs":
                active = idx == theme.back_index
                label = theme.back_label_at(idx)
                ph = max(50, tile.height - 34)
                pw = min(tile.width - 20, int(round(ph * 0.71)))
                prev = renderer.get_back_thumbnail(idx, (pw, ph))
            else:
                active = idx == theme.palette_index
                label = theme.palettes[idx].name
                ph = max(54, tile.height - 32)
                pw = tile.width - 14
                prev = renderer.get_face_preview(idx, (pw, ph))

            self.draw_3d_well(target, tile, radius=9)
            if active:
                pygame.draw.rect(
                    target, GOLD_SPECULAR, tile, width=2, border_radius=9
                )
            elif hov:
                pygame.draw.rect(
                    target, GOLD_LIGHT, tile, width=1, border_radius=9
                )

            px = tile.centerx - prev.get_width() // 2
            py = tile.top + 7
            target.blit(prev, (px, py))

            ls = self._f_tiny.render(
                label, True, GOLD_SPECULAR if active else TEXT_CREAM
            )
            target.blit(
                ls, (tile.centerx - ls.get_width() // 2, tile.bottom - 20)
            )

        if (
            rects.page_count > 1
            and rects.prev_btn is not None
            and rects.next_btn is not None
        ):
            pg_lbl = self._f_tiny.render(
                f"PAGE {rects.subpage + 1} / {rects.page_count}",
                True,
                GOLD_SPECULAR,
            )
            mid_x = (rects.prev_btn.right + rects.next_btn.left) // 2
            mid_y = rects.prev_btn.centery - pg_lbl.get_height() // 2
            target.blit(pg_lbl, (mid_x - pg_lbl.get_width() // 2, mid_y))

    def _draw_icon(
        self,
        target: pygame.Surface,
        center: tuple[int, int],
        kind: str,
        color: tuple[int, int, int],
        *,
        scale: float = 1.0,
    ) -> None:
        """Draw crisp pure-vector icons."""
        cx, cy = center
        if kind in ("undo", "redo"):
            d = -1 if kind == "undo" else 1
            r = max(3, int(round(4.5 * scale)))
            pts: list[tuple[int, int]] = [(cx + d * 2, cy + r)]
            for step in range(9):
                a = math.pi * step / 8
                px = cx - d * 2 - d * r * math.sin(a)
                py = cy + 1 + r * math.cos(a)
                pts.append((int(round(px)), int(round(py))))
            pts.append((cx + d * 2, cy - r + 1))
            pygame.draw.lines(target, color, False, pts, 2)
            pygame.draw.polygon(
                target,
                color,
                [
                    (cx + d * 6, cy - r + 1),
                    (cx + d * 2, cy - r - 3),
                    (cx + d * 2, cy - r + 4),
                ],
            )
        elif kind == "restart":
            r = max(4, int(round(5.0 * scale)))
            pts = []
            for i in range(12):
                ang = -0.3 + 1.55 * math.pi * i / 11
                pts.append(
                    (
                        int(round(cx + r * math.cos(ang))),
                        int(round(cy + r * math.sin(ang))),
                    )
                )
            pygame.draw.lines(target, color, False, pts, 2)
            hx, hy = pts[-1]
            pygame.draw.polygon(
                target,
                color,
                [(hx + 4, hy), (hx - 2, hy - 4), (hx - 2, hy + 3)],
            )
        elif kind == "hint":
            pygame.draw.line(
                target, color, (cx - 5, cy + 5), (cx + 2, cy - 2), 2
            )
            self._draw_star4(target, (cx + 3, cy - 3), 4, color)
        elif kind == "palette":
            pygame.draw.circle(target, color, (cx, cy), 5, 1)
            for ox, oy in ((-2, -2), (2, -2), (2, 2)):
                pygame.draw.circle(target, color, (cx + ox, cy + oy), 1)
        elif kind == "stats":
            for ox, bh in ((-4, 4), (0, 7), (4, 10)):
                pygame.draw.rect(
                    target,
                    color,
                    pygame.Rect(cx + ox - 1, cy + 5 - bh, 3, bh),
                )
        elif kind == "crown":
            pts = [
                (cx - 5, cy + 4),
                (cx - 6, cy - 2),
                (cx - 2, cy + 1),
                (cx, cy - 4),
                (cx + 2, cy + 1),
                (cx + 6, cy - 2),
                (cx + 5, cy + 4),
            ]
            pygame.draw.polygon(target, color, pts, 2)
