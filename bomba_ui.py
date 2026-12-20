"""Compact 3D Bomba Royal Archives HUD and 2-step Theme Customization Menu."""

from collections.abc import Callable
from dataclasses import dataclass
import math

import numpy as np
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

GLASS_TOP = (26, 82, 92)
GLASS_BOT = (6, 30, 38)
WOOD_DARK = (30, 12, 6)
WOOD_LIGHT = (122, 54, 26)
GEM_SAPPHIRE = (
    (195, 236, 255),
    (112, 184, 248),
    (56, 122, 206),
    (24, 64, 136),
)
GEM_VIOLET = (
    (232, 214, 255),
    (170, 130, 240),
    (110, 70, 200),
    (56, 30, 120),
)

TITLE_FONT = "perpetuatitling,georgia"
LABEL_FONT = "segoeui"
NUMBER_FONT = "bahnschrift,segoeui"

# Supersampling factor: shapes are drawn this many times larger, then
# smooth-scaled down, which gives anti-aliased edges to every HUD element.
SS = 3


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
    title_rect: pygame.Rect
    deck_tab: pygame.Rect
    mult_tab: pygame.Rect
    scale: float = 1.0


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
            tuple[int, int, int, bool, bool], pygame.Surface
        ] = {}
        self._well_cache: dict[tuple[int, int, int], pygame.Surface] = {}
        self._chrono_cache: dict[int, pygame.Surface] = {}
        self._ribbon_cache: dict[
            tuple[int, int, bool, bool], pygame.Surface
        ] = {}
        self._medal_cache: dict[tuple, pygame.Surface] = {}
        self._glass_cache: dict[
            tuple, tuple[pygame.Surface, pygame.Surface]
        ] = {}
        self._wood_cache: dict[tuple[int, int], pygame.Surface] = {}
        self._dock_cache: dict[tuple, pygame.Surface] = {}
        self._flourish_cache: dict[tuple[int, int], pygame.Surface] = {}
        self._gold_strip_cache: dict[int, pygame.Surface] = {}
        self._hud_fonts: dict[tuple[str, int, bool], pygame.font.Font] = {}

        self._f_ribbon = self._font("georgia", 10, bold=True)
        self._f_badge = self._font("segoeui", 11, bold=True)
        self._f_badge_sub = self._font("segoeui", 10, bold=True)
        self._f_crest = self._font("georgia", 17, bold=True)
        self._f_modal_t = self._font("georgia", 19, bold=True)
        self._f_hdr = self._font("georgia", 13, bold=True)
        self._f_sec = self._font("segoeui", 11, bold=True)
        self._f_row = self._font("segoeui", 12)
        self._f_row_b = self._font("segoeui", 12, bold=True)
        self._f_tiny = self._font("segoeui", 10, bold=True)
        self._f_micro = self._font("segoeui", 9, bold=True)
        # Cambria uses lining digits, so "0" never looks like a letter "o"
        self._f_score = self._font("cambria,georgia", 17, bold=True)
        self._f_clock = self._font("cambria,georgia", 15, bold=True)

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
        """Compute ornate top/bottom HUD and sunken-velvet card bounds."""
        cx = win_w // 2
        # Uniform HUD scale: 1.0 at the 1360x696 design size
        k = max(0.8, min(1.45, min(win_w / 1360.0, win_h / 696.0)))

        def sc(value: float) -> int:
            return int(round(value * k))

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

        # Top center: title plaque, score bar, chronometer, hanging tabs
        title_rect = pygame.Rect(0, 0, sc(410), sc(42))
        title_rect.midtop = (cx, sc(5))
        chrono_bar = pygame.Rect(0, 0, sc(500), sc(48))
        chrono_bar.midtop = (cx, sc(54))
        chrono_radius = sc(31)
        chrono_center = (cx, chrono_bar.centery + sc(2))
        tab_w, tab_h = sc(168), sc(24)
        tab_gap = chrono_radius + sc(14)
        deck_tab = pygame.Rect(
            cx - tab_gap - tab_w, chrono_bar.bottom - sc(3), tab_w, tab_h
        )
        mult_tab = pygame.Rect(
            cx + tab_gap, chrono_bar.bottom - sc(3), tab_w, tab_h
        )

        # Top corners: game-mode badge (left) and records badge (right)
        badge_w = min(sc(236), max(160, chrono_bar.left - sc(30)))
        badge_h = sc(88)
        left_badge = pygame.Rect(sc(14), sc(10), badge_w, badge_h)
        right_badge = pygame.Rect(
            win_w - sc(14) - badge_w, sc(10), badge_w, badge_h
        )
        fullscreen_btn = pygame.Rect(0, 0, sc(36), sc(42))
        fullscreen_btn.midright = (
            right_badge.right - sc(12),
            right_badge.centery,
        )

        # Bottom mahogany dock (rests on the foreground wood rail)
        dock_h = sc(96)
        dock_w = max(sc(680), min(sc(824), int(win_w * 0.61)))
        dock_box = pygame.Rect(
            cx - dock_w // 2, win_h - dock_h, dock_w, dock_h
        )

        med_sz = sc(72)
        center_med = pygame.Rect(0, 0, med_sz, med_sz)
        center_med.center = (cx, dock_box.top + sc(28))

        dock_btns: dict[str, pygame.Rect] = {"new_deal": center_med}
        bh = sc(56)
        by = dock_box.top + sc(20)
        side_pad = sc(52)

        l_keys = ("undo", "redo", "hint", "restart")
        l_span = center_med.left - sc(10) - (dock_box.left + side_pad)
        l_step = max(1, l_span // len(l_keys))
        bw = max(sc(48), min(sc(74), l_step - 4))
        for i, key in enumerate(l_keys):
            bx = dock_box.left + side_pad + i * l_step + (l_step - bw) // 2
            dock_btns[key] = pygame.Rect(bx, by, bw, bh)

        r_keys = ("themes", "settings", "statistics", "rules")
        r_start = center_med.right + sc(10)
        r_span = (dock_box.right - side_pad) - r_start
        r_step = max(1, r_span // len(r_keys))
        rbw = max(sc(48), min(sc(74), r_step - 4))
        for i, key in enumerate(r_keys):
            bx = r_start + i * r_step + (r_step - rbw) // 2
            dock_btns[key] = pygame.Rect(bx, by, rbw, bh)

        pill_auto = pygame.Rect(0, 0, sc(236), sc(22))
        pill_auto.midbottom = (cx, center_med.top - sc(6))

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
            title_rect=title_rect,
            deck_tab=deck_tab,
            mult_tab=mult_tab,
            scale=k,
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

    # --- Supersampling Helpers (anti-aliased shapes) ---

    @staticmethod
    def _downsample(
        big: pygame.Surface,
        size: tuple[int, int],
    ) -> pygame.Surface:
        """Smoothly shrink a supersampled surface to its final size."""
        return pygame.transform.smoothscale(
            big, (max(1, size[0]), max(1, size[1]))
        )

    @classmethod
    def _gradient_rrect(
        cls,
        size: tuple[int, int],
        radius: int,
        top: tuple[int, int, int],
        bottom: tuple[int, int, int],
        alpha: int = 255,
        mid: tuple[int, int, int] | None = None,
        mid_at: float = 0.5,
    ) -> pygame.Surface:
        """Return a rounded rectangle filled with a vertical gradient."""
        w, h = max(1, size[0]), max(1, size[1])
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        for y in range(h):
            t = y / max(1, h - 1)
            if mid is None:
                col = cls._lerp(top, bottom, t)
            elif t < mid_at:
                col = cls._lerp(top, mid, t / mid_at)
            else:
                col = cls._lerp(mid, bottom, (t - mid_at) / (1.0 - mid_at))
            pygame.draw.line(surf, (*col, alpha), (0, y), (w, y))
        return cls._apply_rrect_mask(surf, radius)

    @staticmethod
    def _apply_rrect_mask(
        surf: pygame.Surface,
        radius: int,
    ) -> pygame.Surface:
        """Clip surf to a rounded rectangle covering its whole area."""
        mask = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        pygame.draw.rect(
            mask,
            (255, 255, 255, 255),
            mask.get_rect(),
            border_radius=radius,
        )
        surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        return surf

    @classmethod
    def _alpha_band(
        cls,
        size: tuple[int, int],
        radius: int,
        color: tuple[int, int, int],
        alpha_from: int,
        alpha_to: int,
        y_from: int,
        y_to: int,
    ) -> pygame.Surface:
        """Return a rounded overlay whose alpha fades between two rows."""
        w, h = max(1, size[0]), max(1, size[1])
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        span = max(1, y_to - y_from)
        for y in range(max(0, y_from), min(h, y_to)):
            t = (y - y_from) / span
            a = int(alpha_from + (alpha_to - alpha_from) * t)
            pygame.draw.line(surf, (*color, a), (0, y), (w, y))
        return cls._apply_rrect_mask(surf, radius)

    @staticmethod
    def _thick_polyline(
        surf: pygame.Surface,
        color: tuple[int, int, int],
        points: list[tuple[int, int]],
        width: int,
        closed: bool = False,
    ) -> None:
        """Draw a thick polyline with rounded joints (no corner gaps)."""
        pygame.draw.lines(surf, color, closed, points, width)
        joint_r = max(1, width // 2)
        for pt in points:
            pygame.draw.circle(surf, color, pt, joint_r)

    def _draw_text(
        self,
        target: pygame.Surface,
        font: pygame.font.Font,
        text: str,
        color: tuple[int, int, int],
        centerx: int,
        top: int,
        max_width: int | None = None,
    ) -> None:
        """Blit centered text with a soft 1px drop shadow, shrunk to fit."""
        shadow = font.render(text, True, (0, 0, 0))
        surf = font.render(text, True, color)
        if max_width is not None and surf.get_width() > max_width > 0:
            k = max_width / surf.get_width()
            new_size = (max_width, max(1, int(surf.get_height() * k)))
            top += (surf.get_height() - new_size[1]) // 2
            surf = pygame.transform.smoothscale(surf, new_size)
            shadow = pygame.transform.smoothscale(shadow, new_size)
        shadow.set_alpha(170)
        x = centerx - surf.get_width() // 2
        target.blit(shadow, (x + 1, top + 1))
        target.blit(surf, (x, top))

    # --- Cached 3D Beveled Plaques & Sunken Wells ---

    def _get_3d_panel(
        self,
        size: tuple[int, int],
        radius: int = 12,
        gems: bool = True,
        ornate: bool = False,
    ) -> pygame.Surface:
        """Return a cached 3D metallic-gold & shaded-enamel plaque surface."""
        key = (size[0], size[1], radius, gems, ornate)
        cached = self._panel_cache.get(key)
        if cached is not None:
            return cached

        pad = 7
        w, h = size
        surf = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)

        # Soft blurred drop shadow under the plaque
        shadow = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        pygame.draw.rect(
            shadow,
            (0, 0, 0, 175),
            pygame.Rect(pad + 1, pad + 3, w - 2, h),
            border_radius=radius,
        )
        surf.blit(pygame.transform.gaussian_blur(shadow, 3), (0, 0))

        s = SS
        bw, bh = w * s, h * s
        big = pygame.Surface((bw, bh), pygame.SRCALPHA)

        # Dark bronze outer rim
        pygame.draw.rect(
            big, BRONZE_DARK, big.get_rect(), border_radius=radius * s
        )
        # Polished gold bezel (bright top, deep bottom)
        bezel = pygame.Rect(0, 0, bw, bh).inflate(-2 * s, -2 * s)
        big.blit(
            self._gradient_rrect(
                bezel.size,
                (radius - 1) * s,
                GOLD_SPECULAR,
                GOLD_SHADOW,
                mid=GOLD_LIGHT,
                mid_at=0.35,
            ),
            bezel.topleft,
        )
        # Engraved groove between bezel and enamel
        groove = bezel.inflate(-4 * s, -4 * s)
        rad_g = max(2, radius - 3) * s
        pygame.draw.rect(big, (26, 18, 8), groove, border_radius=rad_g)

        # Shaded enamel body
        body = groove.inflate(-2 * s, -2 * s)
        rad_b = max(2, radius - 4) * s
        big.blit(
            self._gradient_rrect(
                body.size, rad_b, ENAMEL_TOP, ENAMEL_BOT, 236
            ),
            body.topleft,
        )
        # Inner top shadow, glass gloss, and bottom rim reflection
        big.blit(
            self._alpha_band(
                body.size, rad_b, (0, 0, 0), 120, 0, 0, 3 * s
            ),
            body.topleft,
        )
        big.blit(
            self._alpha_band(
                body.size,
                rad_b,
                (255, 255, 255),
                22,
                0,
                3 * s,
                body.height // 2,
            ),
            body.topleft,
        )
        big.blit(
            self._alpha_band(
                body.size,
                rad_b,
                GOLD_LIGHT,
                0,
                60,
                body.height - 2 * s,
                body.height,
            ),
            body.topleft,
        )

        if ornate:
            # Fine inner gold line, like an engraved double frame
            inner = body.inflate(-6 * s, -6 * s)
            pygame.draw.rect(
                big,
                (*GOLD_BASE, 150),
                inner,
                s,
                border_radius=max(2, radius - 6) * s,
            )

        if gems and w >= 120 and h >= 40:
            g = 4 if ornate else 3
            o = g + 2
            for gx, gy in ((o, o), (w - o, o), (o, h - o), (w - o, h - o)):
                self._draw_3d_gem(
                    big, (gx * s, gy * s), g * s, outline=s + s // 2
                )

        surf.blit(self._downsample(big, (w, h)), (pad, pad))
        self._panel_cache[key] = surf
        return surf

    def draw_3d_panel(
        self,
        target: pygame.Surface,
        rect: pygame.Rect,
        *,
        radius: int = 12,
        gems: bool = True,
        ornate: bool = False,
    ) -> None:
        """Blit a cached 3D metallic-gold & enamel plaque at rect."""
        surf = self._get_3d_panel(
            rect.size, radius=radius, gems=gems, ornate=ornate
        )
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
            s = SS
            w, h = rect.size
            big = self._gradient_rrect(
                (w * s, h * s), radius * s, WELL_TOP, WELL_BOT, 216
            )
            big.blit(
                self._alpha_band(
                    big.get_size(), radius * s, (0, 0, 0), 150, 0, 0, 4 * s
                ),
                (0, 0),
            )
            big.blit(
                self._alpha_band(
                    big.get_size(),
                    radius * s,
                    GOLD_LIGHT,
                    0,
                    45,
                    h * s - 2 * s,
                    h * s,
                ),
                (0, 0),
            )
            pygame.draw.rect(
                big,
                (*GOLD_SHADOW, 190),
                big.get_rect(),
                s,
                border_radius=radius * s,
            )
            cached = self._downsample(big, (w, h))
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
        outline: int = 1,
        palette: tuple[tuple[int, int, int], ...] = GEM_SAPPHIRE,
    ) -> None:
        """Render a 4-facet 3D diamond gem in a gold bezel."""
        cx, cy = center
        top, right = (cx, cy - size), (cx + size, cy)
        bot, left = (cx, cy + size), (cx - size, cy)
        pygame.draw.polygon(target, palette[0], [center, left, top])
        pygame.draw.polygon(target, palette[1], [center, top, right])
        pygame.draw.polygon(target, palette[2], [center, bot, left])
        pygame.draw.polygon(target, palette[3], [center, right, bot])
        pygame.draw.polygon(
            target, GOLD_SPECULAR, [top, right, bot, left], outline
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

    def _get_ribbon_plate(
        self,
        width: int,
        height: int,
        stars: bool,
        gems: bool = False,
    ) -> pygame.Surface:
        """Return a cached anti-aliased hexagonal bronze nameplate.

        The returned surface has a transparent margin around the plate, so
        callers should center it on the plate's center point.
        """
        key = (width, height, stars, gems)
        cached = self._ribbon_cache.get(key)
        if cached is not None:
            return cached
        s = SS
        gem_r = max(3, height // 6) if gems else 0
        m = 1 + gem_r
        out_w, out_h = width + 2 * m, height + 2 * m
        big = pygame.Surface((out_w * s, out_h * s), pygame.SRCALPHA)
        hh = height / 2.0
        tip = max(7.0, height * 0.42)
        raw = [
            (0, hh),
            (tip, 0),
            (width - tip, 0),
            (width, hh),
            (width - tip, height),
            (tip, height),
        ]
        pts = [
            (int(round((x + m) * s)), int(round((y + m) * s))) for x, y in raw
        ]

        fill = self._gradient_rrect(
            big.get_size(), 0, (34, 58, 68), (10, 20, 26)
        )
        shape = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        pygame.draw.polygon(shape, (255, 255, 255, 255), pts)
        fill.blit(shape, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        big.blit(fill, (0, 0))

        line_w = s if height < 24 else 2 * s
        if height >= 24:
            # Engraved inner outline for large plaques
            inner = [
                (int(round((x + m) * s)), int(round((y + m) * s)))
                for x, y in (
                    (4, hh),
                    (tip + 2, 3.5),
                    (width - tip - 2, 3.5),
                    (width - 4, hh),
                    (width - tip - 2, height - 3.5),
                    (tip + 2, height - 3.5),
                )
            ]
            self._thick_polyline(big, GOLD_SHADOW, inner, s, closed=True)
        self._thick_polyline(
            big, GOLD_BASE, [pts[3], pts[4], pts[5], pts[0]], line_w
        )
        self._thick_polyline(big, GOLD_SPECULAR, pts[:4], line_w)
        if gems:
            for x, y in (pts[0], pts[3]):
                self._draw_3d_gem(big, (x, y), gem_r * s, outline=s)
        if stars:
            cy = int(round((hh + m) * s))
            self._draw_star4(big, ((m + 10) * s, cy), 3 * s)
            self._draw_star4(big, ((m + width - 10) * s, cy), 3 * s)

        cached = self._downsample(big, (out_w, out_h))
        self._ribbon_cache[key] = cached
        return cached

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
        font: pygame.font.Font | None = None,
    ) -> pygame.Rect:
        """Render a slim 3D beveled bronze-and-gold heraldic nameplate."""
        fnt = font if font is not None else self._f_ribbon
        text_w = fnt.size(text)[0]
        pad = 36 if stars else 22
        pad += int(height * 0.5)
        w = width if width is not None else text_w + pad
        cx, cy = center
        hw, hh = w // 2, height // 2
        plate = self._get_ribbon_plate(w, height, stars)
        target.blit(plate, plate.get_rect(center=(cx, cy)))
        self._blit_text(
            target,
            fnt,
            text,
            (cx, cy),
            gold=gold_text,
            color=TEXT_CREAM,
            anchor="center",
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

    # --- HUD Text, Fonts & Ornament Helpers ---

    def _hud_font(
        self,
        family: str,
        size: float,
        bold: bool,
        k: float,
    ) -> pygame.font.Font:
        """Return a cached HUD font scaled by the layout factor k."""
        px = max(7, int(round(size * k)))
        key = (family, px, bold)
        font = self._hud_fonts.get(key)
        if font is None:
            font = self._font(family, px, bold=bold)
            self._hud_fonts[key] = font
        return font

    def _gold_gradient(self, height: int) -> pygame.Surface:
        """Return a cached 1px-wide polished-gold vertical gradient strip."""
        strip = self._gold_strip_cache.get(height)
        if strip is None:
            strip = pygame.Surface((1, max(1, height)), pygame.SRCALPHA)
            for y in range(height):
                t = y / max(1, height - 1)
                if t < 0.45:
                    col = self._lerp(GOLD_SPECULAR, GOLD_LIGHT, t / 0.45)
                else:
                    col = self._lerp(GOLD_LIGHT, GOLD_BASE, (t - 0.45) / 0.55)
                strip.set_at((0, y), (*col, 255))
            self._gold_strip_cache[height] = strip
        return strip

    def _blit_text(
        self,
        target: pygame.Surface,
        font: pygame.font.Font,
        text: str,
        pos: tuple[int, int],
        *,
        color: tuple[int, int, int] = TEXT_CREAM,
        gold: bool = False,
        anchor: str = "midtop",
        max_width: int | None = None,
    ) -> pygame.Rect:
        """Blit text with a drop shadow; gold=True uses a metal gradient."""
        if gold:
            surf = font.render(text, True, (255, 255, 255))
            grad = pygame.transform.scale(
                self._gold_gradient(surf.get_height()), surf.get_size()
            )
            grad.blit(surf, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            surf = grad
        else:
            surf = font.render(text, True, color)
        shadow = font.render(text, True, (0, 0, 0))
        if max_width is not None and surf.get_width() > max_width > 0:
            k = max_width / surf.get_width()
            size = (max_width, max(1, int(surf.get_height() * k)))
            surf = pygame.transform.smoothscale(surf, size)
            shadow = pygame.transform.smoothscale(shadow, size)
        shadow.set_alpha(185)
        rect = surf.get_rect(**{anchor: pos})
        target.blit(shadow, (rect.x + 1, rect.y + 1))
        target.blit(surf, rect.topleft)
        return rect

    def _get_flourish(self, half_w: int, height: int) -> pygame.Surface:
        """Return a cached symmetric gold scroll ornament with a center gem."""
        key = (half_w, height)
        cached = self._flourish_cache.get(key)
        if cached is not None:
            return cached
        s = SS
        w, h = half_w * 2, height
        big = pygame.Surface((w * s, h * s), pygame.SRCALPHA)
        cx, cy = w * s // 2, h * s // 2
        stroke = max(s, int(round(1.4 * s)))
        amp = h * s * 0.32
        length = (half_w - 4) * s
        curl_r = max(2 * s, int(h * s * 0.30))
        for d in (-1, 1):
            pts: list[tuple[int, int]] = []
            for i in range(25):
                t = i / 24
                x = cx + d * (5 * s + t * (length - curl_r * 2))
                y = cy - amp * math.sin(math.pi * t) * 0.9 + amp * 0.35 * t
                pts.append((int(round(x)), int(round(y))))
            ex, ey = pts[-1]
            ccx = ex + d * curl_r
            for i in range(1, 22):
                a = math.pi + (2.2 * math.pi * i / 21)
                rr = curl_r * (1.0 - 0.6 * i / 21)
                x = ccx + d * rr * math.cos(a)
                y = ey + rr * math.sin(a)
                pts.append((int(round(x)), int(round(y))))
            self._thick_polyline(big, GOLD_SHADOW, [
                (x + s, y + s) for x, y in pts
            ], stroke)
            self._thick_polyline(big, GOLD_LIGHT, pts, stroke)
            # Small leaf near the start of each scroll
            lx = cx + d * (length * 0.32)
            pygame.draw.ellipse(
                big,
                GOLD_BASE,
                pygame.Rect(
                    int(lx - 3 * s), int(cy + amp * 0.15), 6 * s, 3 * s
                ),
            )
        self._draw_3d_gem(big, (cx, cy), int(h * s * 0.36), outline=s)
        cached = self._downsample(big, (w, h))
        self._flourish_cache[key] = cached
        return cached



    # --- Ornate HUD Renderers (Leaves 3D Table Unobstructed!) ---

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
        """Render corner badges, 3D chronometer bar, and bottom dock."""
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
        """Draw both corner badges and the central score & time crest."""
        self._draw_mode_badge(target, layout, board, session)
        self._draw_records_badge(
            target, layout, board, session, mouse_pos, pressed_btn,
            interactive,
        )
        self._draw_score_crest(target, layout, board, session)

    def _draw_mode_badge(
        self,
        target: pygame.Surface,
        layout: BombaLayout,
        board: Board,
        session: GameSession,
    ) -> None:
        """Left badge: game mode plaque, win streak, and Bomba tag."""
        k = layout.scale
        lb = layout.left_badge
        self.draw_glass_plate(target, lb, "chamfer")
        flo = self._get_flourish(int(46 * k), int(12 * k))
        target.blit(flo, flo.get_rect(center=(lb.centerx, lb.top + 1)))

        plaque = pygame.Rect(0, 0, lb.width - int(30 * k), int(46 * k))
        plaque.midtop = (lb.centerx, lb.top + int(8 * k))
        self.draw_glass_plate(target, plaque, "hex")
        self._blit_text(
            target,
            self._hud_font(TITLE_FONT, 15, True, k),
            "KLONDIKE SOLITAIRE",
            (plaque.centerx, plaque.centery + int(2 * k)),
            gold=True,
            anchor="midbottom",
            max_width=plaque.width - int(36 * k),
        )
        mode_sub = (
            f"DRAW {board.draw_count} • {board.deck_order.label.upper()}"
        )
        self._blit_text(
            target,
            self._hud_font(LABEL_FONT, 11, True, k),
            mode_sub,
            (plaque.centerx, plaque.centery + int(1 * k)),
            color=TEXT_CREAM,
            anchor="midtop",
            max_width=plaque.width - int(24 * k),
        )

        self.draw_3d_ribbon(
            target,
            (lb.centerx, lb.top + int(67 * k)),
            f"WIN STREAK: {session.current_streak}",
            height=int(18 * k),
            stars=True,
            gold_text=False,
            font=self._hud_font(LABEL_FONT, 12, True, k),
        )
        self.draw_3d_ribbon(
            target,
            (lb.centerx, lb.bottom + 1),
            "A 'BOMBA' PRODUCTION",
            height=int(15 * k),
            stars=False,
            font=self._hud_font(LABEL_FONT, 10, True, k),
        )

    def _draw_records_badge(
        self,
        target: pygame.Surface,
        layout: BombaLayout,
        board: Board,
        session: GameSession,
        mouse_pos: tuple[int, int],
        pressed_btn: str | None,
        interactive: bool,
    ) -> None:
        """Right badge: record rows and the F11 fullscreen button."""
        k = layout.scale
        rb = layout.right_badge
        fb = layout.fullscreen_btn
        self.draw_glass_plate(target, rb, "chamfer")
        flo = self._get_flourish(int(46 * k), int(12 * k))
        target.blit(flo, flo.get_rect(center=(rb.centerx, rb.top + 1)))

        tot_f = sum(len(p) for p in board.foundations.values())
        pct = int(round((tot_f / 52.0) * 100))
        rows = (
            ("PERSONAL BEST:", f"{session.best_score:,}"),
            ("RECORD TIME:", session.formatted_best_time),
            ("WIN RATE:", f"{session.win_rate:.0f}%"),
            ("FOUNDATIONS:", f"{pct}%"),
        )
        lbl_font = self._hud_font(LABEL_FONT, 11, True, k)
        val_font = self._hud_font(NUMBER_FONT, 14, True, k)
        left = rb.left + int(16 * k)
        right = fb.left - int(12 * k)
        row_h = (rb.height - int(18 * k)) / len(rows)
        for i, (label, value) in enumerate(rows):
            cy = int(rb.top + int(9 * k) + row_h * (i + 0.5))
            self._blit_text(
                target, lbl_font, label, (left, cy),
                gold=True, anchor="midleft",
            )
            self._blit_text(
                target, val_font, value, (right, cy),
                color=TEXT_CREAM, anchor="midright",
            )

        div_x = fb.left - int(6 * k)
        pygame.draw.line(
            target, GOLD_SHADOW,
            (div_x, rb.top + int(12 * k)), (div_x, rb.bottom - int(12 * k)), 1,
        )

        fb_hov = interactive and fb.collidepoint(mouse_pos)
        fb_prs = fb_hov and pressed_btn == "tr_fullscreen"
        f_rect = fb.move(0, 1) if fb_prs else fb
        self.draw_glass_plate(target, f_rect, "chamfer", gems=False)
        ic_col = GOLD_SPECULAR if fb_hov else GOLD_LIGHT
        icon = self._get_icon("fullscreen", ic_col, 1.15 * k)
        target.blit(
            icon,
            icon.get_rect(center=(f_rect.centerx, f_rect.top + int(15 * k))),
        )
        self._blit_text(
            target,
            self._hud_font(LABEL_FONT, 10, True, k),
            "F11",
            (f_rect.centerx, f_rect.bottom - int(4 * k)),
            color=ic_col,
            anchor="midbottom",
        )

    def _draw_score_crest(
        self,
        target: pygame.Surface,
        layout: BombaLayout,
        board: Board,
        session: GameSession,
    ) -> None:
        """Center crest: title plaque, score/moves bar, tabs, chronometer."""
        k = layout.scale
        tr = layout.title_rect
        for d in (-1, 1):
            flo = self._get_flourish(int(30 * k), int(10 * k))
            fx = tr.centerx + d * (tr.width // 2 + int(24 * k))
            target.blit(flo, flo.get_rect(center=(fx, tr.centery)))
        self.draw_glass_plate(target, tr, "hex")
        self._blit_text(
            target,
            self._hud_font(TITLE_FONT, 19, True, k),
            "SOLITAIRE • ROYAL ARCHIVES",
            (tr.centerx, tr.top + int(4 * k)),
            gold=True,
            max_width=tr.width - int(50 * k),
        )
        self._blit_text(
            target,
            self._hud_font(LABEL_FONT, 10, True, k),
            "DEVELOPED BY BOMBA",
            (tr.centerx, tr.bottom - int(6 * k)),
            color=TEXT_MIST,
            anchor="midbottom",
        )

        scorer = session.scorer
        timer = session.timer
        mult = (
            scorer.won_multiplier
            if scorer.won_multiplier is not None
            else timer.multiplier
        )

        # Tabs hang behind the bar, so draw them first
        tab_font = self._hud_font(LABEL_FONT, 10, True, k)
        tab_val = self._hud_font(NUMBER_FONT, 14, True, k)
        for tab, label, value, hot in (
            (layout.deck_tab, "DECK REMAINING:", f"{len(board.stock)}", False),
            (layout.mult_tab, "MULTIPLIER:", f"x{mult:.2f}", mult > 1.005),
        ):
            self.draw_glass_plate(target, tab, "tab", gems=False)
            ty = tab.centery + int(2 * k)
            self._blit_text(
                target, tab_font, label, (tab.centerx + int(8 * k), ty),
                color=TEXT_MIST, anchor="midright",
            )
            self._blit_text(
                target, tab_val, value, (tab.centerx + int(12 * k), ty),
                gold=hot, color=TEXT_CREAM, anchor="midleft",
            )

        cb = layout.chrono_bar
        self.draw_glass_plate(target, cb, "hex")

        side_gap = layout.chrono_radius + int(16 * k)
        lcx = (cb.left + layout.chrono_center[0] - side_gap) // 2
        rcx = (cb.right + layout.chrono_center[0] + side_gap) // 2
        side_w = (cb.width // 2) - side_gap - int(24 * k)
        lbl_font = self._hud_font(LABEL_FONT, 11, True, k)
        val_font = self._hud_font(NUMBER_FONT, 25, True, k)
        for xc, label, value in (
            (lcx, "SCORE:", f"{scorer.display_score:,}"),
            (rcx, "MOVES:", f"{scorer.moves}"),
        ):
            self._blit_text(
                target, lbl_font, label, (xc, cb.top + int(4 * k)),
                color=TEXT_CREAM,
            )
            self._blit_text(
                target, val_font, value, (xc, cb.bottom - int(1 * k)),
                gold=True, anchor="midbottom", max_width=side_w,
            )

        chrono_surf = self._get_3d_chronometer(layout.chrono_radius)
        target.blit(
            chrono_surf, chrono_surf.get_rect(center=layout.chrono_center)
        )
        cx, cy = layout.chrono_center
        dial_w = int((layout.chrono_radius - 9) * 2)
        self._blit_text(
            target,
            self._hud_font(LABEL_FONT, 9, True, k),
            "TIME:",
            (cx, cy - int(4 * k)),
            color=TEXT_MIST,
            anchor="midbottom",
        )
        self._blit_text(
            target,
            self._hud_font(NUMBER_FONT, 17, True, k),
            timer.formatted,
            (cx, cy - int(5 * k)),
            gold=True,
            max_width=dial_w,
        )

    def _get_3d_chronometer(self, radius: int) -> pygame.Surface:
        """Build cached 3D interlocking brass gears & ticked glass dial."""
        cached = self._chrono_cache.get(radius)
        if cached is not None:
            return cached
        s = SS
        gear_r = max(6, int(radius * 0.3))
        pad = gear_r + 8
        sz = (radius + pad) * 2
        big = pygame.Surface((sz * s, sz * s), pygame.SRCALPHA)
        cx = cy = (radius + pad) * s
        r = radius * s
        u = max(1, int(round(radius / 30.0 * s)))

        # Small side gears peeking out from behind the main dial
        side_dx = radius + 1
        side_dy = int(round(radius * 0.5))
        for ox, oy in (
            (-side_dx, -side_dy),
            (side_dx, -side_dy),
            (-side_dx, side_dy),
            (side_dx, side_dy),
        ):
            self._paint_3d_gear(
                big, (cx + ox * s, cy + oy * s), gear_r * s,
                teeth=8, dark=True, unit=u,
            )

        shadow = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        pygame.draw.circle(
            shadow, (0, 0, 0, 160), (cx + s, cy + 3 * s), r + 5 * u
        )
        big.blit(pygame.transform.gaussian_blur(shadow, 3 * s), (0, 0))
        self._paint_3d_gear(big, (cx, cy), r, teeth=18, dark=False, unit=u)

        # Recessed glass dial with soft radial depth and hour ticks
        dial_r = r - 4 * u
        for step in range(dial_r, 0, -s):
            t = step / dial_r
            col = self._lerp((28, 52, 70), (8, 16, 26), t)
            pygame.draw.circle(big, col, (cx, cy - s), step)
        pygame.draw.circle(big, (6, 12, 18), (cx, cy), dial_r, 2 * u)
        pygame.draw.circle(big, GOLD_BASE, (cx, cy), dial_r - 3 * u, u)
        for i in range(12):
            a = 2.0 * math.pi * i / 12
            r_out = dial_r - 4 * u
            r_in = r_out - (3 * u if i % 3 else 5 * u)
            pygame.draw.line(
                big,
                GOLD_LIGHT if i % 3 == 0 else GOLD_SHADOW,
                (cx + r_in * math.cos(a), cy + r_in * math.sin(a)),
                (cx + r_out * math.cos(a), cy + r_out * math.sin(a)),
                u,
            )

        glass = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        pygame.draw.ellipse(
            glass,
            (255, 255, 255, 26),
            pygame.Rect(
                cx - r + 9 * u,
                cy - r + 7 * u,
                (r - 9 * u) * 2,
                r - 6 * u,
            ),
        )
        big.blit(glass, (0, 0))
        surf = self._downsample(big, (sz, sz))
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
        unit: int = 1,
    ) -> None:
        """Render a 3D bevel-lit brass cogwheel onto surf."""
        cx, cy = center
        u = unit
        hi = GOLD_BASE if dark else GOLD_SPECULAR
        mid = GOLD_SHADOW if dark else GOLD_LIGHT
        lo = BRONZE_DARK if dark else GOLD_SHADOW
        for idx in range(teeth):
            ang = (2.0 * math.pi * idx) / teeth
            a1, a2 = ang - 0.09, ang + 0.09
            ri, ro = radius - 2 * u, radius + 4 * u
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
            pygame.draw.polygon(surf, lo, pts, u)

        pygame.draw.circle(surf, lo, center, radius)
        pygame.draw.circle(surf, mid, center, radius - u)
        pygame.draw.circle(surf, hi, (cx, cy - u), radius - 2 * u, 2 * u)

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
        """Render the glossy mahogany dock on the bottom wooden rail."""
        k = layout.scale
        if can_auto and interactive:
            pa = layout.pill_auto
            hov_a = pa.collidepoint(mouse_pos)
            self.draw_glass_plate(target, pa, "hex", gems=False)
            self._blit_text(
                target,
                self._hud_font(LABEL_FONT, 11, True, k),
                "AUTO-COMPLETE READY  (A)",
                pa.center,
                color=GOLD_SPECULAR if hov_a else TEXT_CREAM,
                anchor="center",
            )

        db = layout.dock_box
        target.blit(self._get_wood_dock(db.size, k), db.topleft)

        items = (
            ("undo", "undo", "UNDO", can_undo, "bar_undo"),
            ("redo", "redo", "REDO", can_redo, "bar_redo"),
            ("hint", "hint", "HINT", has_hint, "bar_hint"),
            ("restart", "restart", "RETRY", has_cards, "bar_restart"),
            ("themes", "palette", "THEMES", True, "bar_themes"),
            ("settings", "gear", "SETTINGS", True, "bar_settings"),
            ("statistics", "stats", "STATS", True, "top_session"),
            ("rules", "crown", "RULES", True, "bar_rules"),
        )
        for key, ik, cap, en, pid in items:
            r = layout.dock_btns[key]
            hov = interactive and en and r.collidepoint(mouse_pos)
            prs = hov and pressed_btn == pid
            self._draw_3d_dock_item(target, r, ik, cap, en, hov, prs, k)

        # Raised center crystal-orb New Deal medallion
        med = layout.dock_btns["new_deal"]
        hov = interactive and med.collidepoint(mouse_pos)
        prs = hov and pressed_btn == "bar_deal"
        mc = (med.centerx, med.centery + (1 if prs else 0))
        mr = med.width // 2 - int(4 * k)
        orb = self._get_deal_orb(mr, hov)
        target.blit(orb, orb.get_rect(center=mc))
        self._blit_text(
            target,
            self._hud_font(LABEL_FONT, 12, True, k),
            "DEAL",
            (mc[0], mc[1] + mr + int(4 * k)),
            gold=hov,
            color=TEXT_CREAM,
            anchor="midtop",
        )

        self.draw_3d_ribbon(
            target,
            (db.centerx, db.bottom - int(9 * k)),
            "DESIGNED & DEVELOPED BY 'BOMBA'  •  © BOMBA STUDIOS",
            height=int(15 * k),
            gold_text=False,
            stars=True,
            font=self._hud_font(LABEL_FONT, 10, False, k),
        )

    def _get_icon(
        self,
        kind: str,
        color: tuple[int, int, int],
        scale: float,
    ) -> pygame.Surface:
        """Return a cached anti-aliased icon with a soft dark drop shadow."""
        key = ("icon", kind, color, round(scale, 3))
        cached = self._medal_cache.get(key)
        if cached is not None:
            return cached
        s = SS
        half = int(math.ceil(9 * scale)) + 2
        big = pygame.Surface((half * 2 * s, half * 2 * s), pygame.SRCALPHA)
        c = (half * s, half * s)
        shadow = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        self._draw_icon(
            shadow, (c[0] + s, c[1] + s), kind, (0, 0, 0), scale=scale * s
        )
        big.blit(pygame.transform.gaussian_blur(shadow, s), (0, 0))
        self._draw_icon(big, c, kind, color, scale=scale * s)
        cached = self._downsample(big, (half * 2, half * 2))
        self._medal_cache[key] = cached
        return cached

    def _draw_3d_dock_item(
        self,
        target: pygame.Surface,
        rect: pygame.Rect,
        icon_kind: str,
        label: str,
        enabled: bool,
        hovered: bool,
        pressed: bool,
        k: float = 1.0,
    ) -> None:
        """Render an illustrated dock icon with its caption underneath."""
        dy = 1 if pressed else 0
        if not enabled:
            state = "disabled"
        elif hovered:
            state = "hover"
        else:
            state = "normal"
        size = int(36 * k)
        icon = self._get_dock_icon(icon_kind, state, size)
        lift = -int(2 * k) if hovered and not pressed else 0
        target.blit(
            icon,
            icon.get_rect(
                center=(rect.centerx, rect.top + size // 2 + dy + lift)
            ),
        )
        if not enabled:
            cap_col = (120, 112, 104)
        else:
            cap_col = TEXT_CREAM
        self._blit_text(
            target,
            self._hud_font(LABEL_FONT, 12, True, k),
            label,
            (rect.centerx, rect.bottom + dy),
            color=cap_col,
            gold=hovered,
            anchor="midbottom",
            max_width=rect.width + int(4 * k),
        )

    # --- Glass & Lacquered Wood Materials ---

    @staticmethod
    def _shape_points(
        kind: str,
        rect: tuple[float, float, float, float],
        cut: float,
    ) -> list[tuple[float, float]]:
        """Return outline points for a chamfered, hexagonal, or tab shape."""
        x0, y0, x1, y1 = rect
        ym = (y0 + y1) / 2.0
        if kind == "hex":
            return [
                (x0, ym), (x0 + cut, y0), (x1 - cut, y0),
                (x1, ym), (x1 - cut, y1), (x0 + cut, y1),
            ]
        if kind == "tab":
            return [(x0, y0), (x1, y0), (x1 - cut, y1), (x0 + cut, y1)]
        return [
            (x0 + cut, y0), (x1 - cut, y0), (x1, y0 + cut),
            (x1, y1 - cut), (x1 - cut, y1), (x0 + cut, y1),
            (x0, y1 - cut), (x0, y0 + cut),
        ]

    @staticmethod
    def _scaled_pts(
        pts: list[tuple[float, float]],
        s: int,
        offset: float = 0.0,
    ) -> list[tuple[int, int]]:
        """Scale float points by s and shift them by offset (in 1x px)."""
        return [
            (int(round((x + offset) * s)), int(round((y + offset) * s)))
            for x, y in pts
        ]

    def _metal_strip(self, height: int) -> pygame.Surface:
        """Return a cached 1px-wide shiny gold strip with metallic banding."""
        key = -height
        strip = self._gold_strip_cache.get(key)
        if strip is None:
            stops = (
                (0.00, GOLD_SPECULAR),
                (0.22, GOLD_LIGHT),
                (0.50, GOLD_SHADOW),
                (0.72, GOLD_LIGHT),
                (1.00, GOLD_BASE),
            )
            strip = pygame.Surface((1, max(1, height)), pygame.SRCALPHA)
            for y in range(height):
                t = y / max(1, height - 1)
                for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
                    if t <= t1:
                        col = self._lerp(c0, c1, (t - t0) / (t1 - t0))
                        break
                strip.set_at((0, y), (*col, 255))
            self._gold_strip_cache[key] = strip
        return strip

    def _gold_stroke(
        self,
        big: pygame.Surface,
        pts: list[tuple[int, int]],
        width: int,
        closed: bool = True,
    ) -> None:
        """Stroke a polyline in polished gold over a dark bronze edge."""
        self._thick_polyline(big, BRONZE_DARK, pts, width + 2 * SS, closed)
        mask = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        self._thick_polyline(mask, (255, 255, 255), pts, width, closed)
        metal = pygame.transform.scale(
            self._metal_strip(big.get_height()), big.get_size()
        )
        metal.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        big.blit(metal, (0, 0))

    def _paint(
        self,
        big: pygame.Surface,
        draw_fn: Callable[[pygame.Surface], None],
        top: tuple[int, int, int],
        bottom: tuple[int, int, int],
        y0: float,
        y1: float,
        outline: tuple[int, int, int] | None = (24, 14, 6),
        outline_w: float = 1.0,
    ) -> None:
        """Fill white shapes from draw_fn with a vertical gradient."""
        mask = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        draw_fn(mask)
        if outline is not None:
            edge = mask.copy()
            edge.fill((*outline, 255), special_flags=pygame.BLEND_RGBA_MULT)
            o = max(1, int(round(outline_w * SS)))
            for dx, dy in (
                (-o, 0), (o, 0), (0, -o), (0, o),
                (-o, -o), (o, o), (-o, o), (o, -o),
            ):
                big.blit(edge, (dx, dy))
        h = big.get_height()
        strip = pygame.Surface((1, h), pygame.SRCALPHA)
        span = max(1.0, y1 - y0)
        for y in range(h):
            col = self._lerp(top, bottom, (y - y0) / span)
            strip.set_at((0, y), (*col, 255))
        fill = pygame.transform.scale(strip, big.get_size())
        fill.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        big.blit(fill, (0, 0))

    def _get_glass(
        self,
        kind: str,
        size: tuple[int, int],
        gems: bool,
    ) -> tuple[pygame.Surface, pygame.Surface]:
        """Return cached (frame overlay, 1x shape mask) for a glass plate."""
        key = (kind, size, gems)
        cached = self._glass_cache.get(key)
        if cached is not None:
            return cached
        s = SS
        w, h = size
        pad = 8
        cut = {
            "hex": h * 0.42,
            "tab": h * 0.6,
        }.get(kind, min(14.0, h * 0.2))

        def outline(inset: float) -> list[tuple[float, float]]:
            k_cut = cut if kind != "chamfer" else max(2.0, cut - inset * 0.6)
            return self._shape_points(
                kind,
                (pad + inset, pad + inset, pad + w - inset, pad + h - inset),
                k_cut,
            )

        out_w, out_h = w + 2 * pad, h + 2 * pad
        surf = pygame.Surface((out_w, out_h), pygame.SRCALPHA)
        shadow = pygame.Surface((out_w, out_h), pygame.SRCALPHA)
        pygame.draw.polygon(
            shadow, (0, 0, 0, 165), [(x + 1, y + 3) for x, y in outline(0)]
        )
        surf.blit(pygame.transform.gaussian_blur(shadow, 4), (0, 0))

        big = pygame.Surface((out_w * s, out_h * s), pygame.SRCALPHA)
        body = self._scaled_pts(outline(1.5), s)
        tint = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        for y in range(big.get_height()):
            t = y / max(1, big.get_height() - 1)
            col = self._lerp(GLASS_TOP, GLASS_BOT, t)
            pygame.draw.line(
                tint, (*col, int(70 + 70 * t)), (0, y), (big.get_width(), y)
            )
        body_mask = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        pygame.draw.polygon(body_mask, (255, 255, 255, 255), body)
        tint.blit(body_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        big.blit(tint, (0, 0))

        # Glass gloss on the upper part and a soft diagonal sheen
        gloss = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        g_top, g_bot = pad * s, int((pad + h * 0.48) * s)
        for y in range(g_top, g_bot):
            a = int(42 * (1.0 - (y - g_top) / max(1, g_bot - g_top)))
            pygame.draw.line(
                gloss, (200, 255, 255, a), (0, y), (big.get_width(), y)
            )
        sx = int((pad + w * 0.62) * s)
        pygame.draw.polygon(
            gloss,
            (255, 255, 255, 16),
            [
                (sx, pad * s),
                (sx + int(w * 0.10 * s), pad * s),
                (sx - int(w * 0.06 * s), (pad + h) * s),
                (sx - int(w * 0.16 * s), (pad + h) * s),
            ],
        )
        gloss.blit(body_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        big.blit(gloss, (0, 0))

        # Gold double frame
        self._gold_stroke(big, self._scaled_pts(outline(1.5), s), 3 * s)
        if min(w, h) >= 48:
            inner = self._scaled_pts(outline(6.5), s)
            self._thick_polyline(big, (*GOLD_BASE,), inner, s, closed=True)

        if gems:
            g = max(3, min(5, h // 10))
            if kind == "hex":
                spots = [outline(1.5)[0], outline(1.5)[3]]
            elif kind == "chamfer":
                o = outline(1.5)
                spots = [
                    ((o[i][0] + o[i + 1][0]) / 2, (o[i][1] + o[i + 1][1]) / 2)
                    for i in (1, 3, 5)
                ] + [((o[7][0] + o[0][0]) / 2, (o[7][1] + o[0][1]) / 2)]
            else:
                spots = []
            for gx, gy in spots:
                self._draw_3d_gem(
                    big,
                    (int(gx * s), int(gy * s)),
                    g * s,
                    outline=s + s // 2,
                    palette=GEM_VIOLET,
                )

        surf.blit(self._downsample(big, (out_w, out_h)), (0, 0))
        mask = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.polygon(
            mask,
            (255, 255, 255, 255),
            [(x - pad, y - pad) for x, y in outline(1.5)],
        )
        cached = (surf, mask)
        self._glass_cache[key] = cached
        return cached

    def draw_glass_plate(
        self,
        target: pygame.Surface,
        rect: pygame.Rect,
        kind: str = "chamfer",
        gems: bool = True,
    ) -> None:
        """Draw a see-through frosted glass plate with a gold frame."""
        overlay, mask = self._get_glass(kind, rect.size, gems)
        clip = rect.clip(target.get_rect())
        if clip.width > 4 and clip.height > 4:
            region = target.subsurface(clip).copy()
            small = pygame.transform.smoothscale(
                region, (max(2, clip.width // 5), max(2, clip.height // 5))
            )
            frost = pygame.Surface(clip.size, pygame.SRCALPHA)
            frost.blit(pygame.transform.smoothscale(small, clip.size), (0, 0))
            frost.blit(
                mask,
                (rect.x - clip.x, rect.y - clip.y),
                special_flags=pygame.BLEND_RGBA_MULT,
            )
            target.blit(frost, clip.topleft)
        target.blit(overlay, (rect.x - 8, rect.y - 8))

    def _wood_texture(self, size: tuple[int, int]) -> pygame.Surface:
        """Return a cached procedural polished mahogany texture."""
        cached = self._wood_cache.get(size)
        if cached is not None:
            return cached
        w, h = max(2, size[0]), max(2, size[1])
        rng = np.random.default_rng(1985)

        def smooth_noise(nx: int, ny: int) -> np.ndarray:
            raw = (rng.random((max(2, nx), max(2, ny))) * 255).astype(np.uint8)
            small = pygame.surfarray.make_surface(np.dstack([raw] * 3))
            up = pygame.transform.smoothscale(small, (w, h))
            return pygame.surfarray.array3d(up)[..., 0] / 255.0

        long_n = smooth_noise(w // 90, h // 5)
        mid_n = smooth_noise(w // 20, h // 3)
        fine = rng.random((w, h))
        yy = np.arange(h, dtype=float)[None, :]
        xx = np.arange(w, dtype=float)[:, None]
        rings = np.sin(yy * 0.42 + long_n * 16.0 + mid_n * 3.0 + xx * 0.004)
        t = (0.5 + 0.5 * rings) ** 1.8
        t = t * 0.62 + mid_n * 0.22 + fine * 0.08 + long_n * 0.08
        streak = (np.sin(yy * 2.1 + long_n * 30.0) > 0.92) * 0.10
        t = np.clip(t - streak, 0.0, 1.0)
        dark = np.array(WOOD_DARK, dtype=float)
        light = np.array(WOOD_LIGHT, dtype=float)
        col = dark + (light - dark) * t[..., None]
        surf = pygame.surfarray.make_surface(col.astype(np.uint8))
        self._wood_cache[size] = surf
        return surf

    def _dock_outline(
        self,
        w: int,
        h: int,
        top: float,
        hump_w: float,
        hump_h: float,
        corner: float,
        inset: float = 0.0,
    ) -> list[tuple[float, float]]:
        """Return the curved top edge of the dock, from left to right."""
        pts: list[tuple[float, float]] = []
        y_top = top + inset
        cx = w / 2.0
        rx = corner
        for i in range(13):
            a = math.pi + (math.pi / 2) * i / 12
            pts.append(
                (
                    rx + (rx - inset) * math.cos(a),
                    h + (h - y_top) * math.sin(a),
                )
            )
        steps = 28
        for i in range(steps + 1):
            x = (cx - hump_w) + 2 * hump_w * i / steps
            bump = 0.5 + 0.5 * math.cos(math.pi * (x - cx) / hump_w)
            pts.append((x, y_top - (hump_h - inset * 0.3) * bump))
        for i in range(13):
            a = 1.5 * math.pi + (math.pi / 2) * i / 12
            pts.append(
                (
                    w - rx + (rx - inset) * math.cos(a),
                    h + (h - y_top) * math.sin(a),
                )
            )
        return pts

    def _get_wood_dock(
        self,
        size: tuple[int, int],
        k: float,
    ) -> pygame.Surface:
        """Return a cached glossy mahogany dock with gold trim and gems."""
        key = (size, round(k, 3))
        cached = self._dock_cache.get(key)
        if cached is not None:
            return cached
        s = SS
        w, h = size
        top = 14 * k
        hump_w, hump_h = 78 * k, 14 * k
        corner = 54 * k
        edge = self._dock_outline(w, h, top, hump_w, hump_h, corner)
        shape = edge + [(w, h + 2), (0, h + 2)]

        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        shadow = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.polygon(
            shadow, (0, 0, 0, 190), [(x, y - 3) for x, y in shape]
        )
        surf.blit(pygame.transform.gaussian_blur(shadow, 5), (0, 0))

        big = pygame.Surface((w * s, h * s), pygame.SRCALPHA)
        wood = pygame.transform.smoothscale(
            self._wood_texture((w, h)), big.get_size()
        )
        wood_a = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        wood_a.blit(wood, (0, 0))

        # Lacquer: bright reflection band near the top, darker toward bottom
        lac = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        bh = big.get_height()
        for y in range(bh):
            t = y / max(1, bh - 1)
            if t < 0.42:
                a = int(70 * (1.0 - abs(t - 0.24) / 0.24)) if t > 0.0 else 0
                a = max(0, a)
                pygame.draw.line(lac, (255, 226, 190, a), (0, y), (w * s, y))
            else:
                a = int(120 * (t - 0.42) / 0.58)
                pygame.draw.line(lac, (0, 0, 0, a), (0, y), (w * s, y))
        wood_a.blit(lac, (0, 0))
        # Darken the curved ends for a rounded 3D feel
        ends = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        for x in range(0, w * s, s):
            d = min(x, w * s - x) / max(1.0, corner * 1.6 * s)
            if d < 1.0:
                a = int(110 * (1.0 - d) ** 2)
                pygame.draw.line(ends, (0, 0, 0, a), (x, 0), (x, bh))
                pygame.draw.line(
                    ends, (0, 0, 0, a), (x + s - 1, 0), (x + s - 1, bh)
                )
        wood_a.blit(ends, (0, 0))

        mask = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        pygame.draw.polygon(
            mask, (255, 255, 255, 255), self._scaled_pts(shape, s)
        )
        wood_a.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        big.blit(wood_a, (0, 0))

        # Gold trim along the top edge plus a fine inner inlay line
        self._gold_stroke(
            big, self._scaled_pts(edge, s), int(3.2 * k * s), closed=False
        )
        inlay = self._dock_outline(
            w, h, top, hump_w, hump_h, corner, inset=7 * k
        )
        self._thick_polyline(
            big,
            GOLD_SHADOW,
            self._scaled_pts(inlay, s),
            max(s, int(k * s)),
            closed=False,
        )

        # Sapphire gems where the trim starts to curve down at both ends
        g = max(4, int(6 * k))
        for idx in (5, len(edge) - 6):
            gx, gy = edge[idx]
            self._draw_3d_gem(
                big, (int(gx * s), int(gy * s)), g * s, outline=s + s // 2
            )

        surf.blit(self._downsample(big, (w, h)), (0, 0))
        self._dock_cache[key] = surf
        return surf

    # --- Illustrated Dock Icons ---

    def _paint_icon_art(
        self,
        big: pygame.Surface,
        kind: str,
        u: float,
    ) -> None:
        """Paint a colorful illustrated icon on a 32x32-unit canvas."""

        def p(x: float, y: float) -> tuple[int, int]:
            return (int(round(x * u)), int(round(y * u)))

        def r(v: float) -> int:
            return max(1, int(round(v * u)))

        if kind in ("undo", "redo"):
            flip = kind == "redo"

            def fx(x: float) -> float:
                return 32 - x if flip else x

            cx, cy, ro, ri = 17.5, 19.0, 11.0, 6.0
            outer = [
                (fx(cx + ro * math.cos(a)), cy + ro * math.sin(a))
                for a in [-(math.pi * i / 20) for i in range(21)]
            ]
            inner = [
                (fx(cx + ri * math.cos(a)), cy + ri * math.sin(a))
                for a in [-(math.pi * i / 20) for i in range(20, -1, -1)]
            ]
            head = [
                (fx(cx - ro - 3.5), cy - 0.5),
                (fx(cx - ri + 3.5), cy - 0.5),
                (fx(cx - (ro + ri) / 2), cy + 8.0),
            ]

            def arrow(m: pygame.Surface) -> None:
                pygame.draw.polygon(
                    m, (255, 255, 255), [p(*q) for q in outer + inner]
                )
                pygame.draw.polygon(m, (255, 255, 255), [p(*q) for q in head])

            self._paint(
                big,
                arrow,
                (176, 226, 255),
                (22, 82, 196),
                7 * u,
                27 * u,
                outline=(8, 26, 70),
                outline_w=1.1,
            )
            hl = [p(*q) for q in outer[3:17]]
            self._thick_polyline(big, (236, 250, 255), hl, r(1.0))
        elif kind == "hint":
            def stick(m: pygame.Surface) -> None:
                self._thick_polyline(
                    m, (255, 255, 255), [p(6, 27), p(19, 13)], r(3.2)
                )

            self._paint(
                big,
                stick,
                (90, 70, 130),
                (30, 20, 50),
                12 * u,
                28 * u,
                outline=(12, 8, 20),
                outline_w=0.9,
            )
            self._thick_polyline(
                big, (250, 250, 255), [p(17, 15), p(19, 13)], r(3.2)
            )

            def star(m: pygame.Surface) -> None:
                self._draw_star(
                    m, p(21.5, 10.5), r(8.5), r(3.4), 5, (255, 255, 255)
                )

            self._paint(
                big,
                star,
                (255, 250, 210),
                (230, 150, 30),
                2 * u,
                19 * u,
                outline=(110, 60, 10),
                outline_w=0.9,
            )
            for sx, sy, sr in (
                (28.5, 18.5, 2.6),
                (13.0, 4.5, 2.2),
                (29.0, 4.0, 1.8),
            ):
                self._draw_star4(big, p(sx, sy), r(sr), (255, 246, 200))
        elif kind == "restart":
            cx, cy, ro, ri = 16.0, 17.0, 11.0, 6.6
            a0, a1 = math.radians(-40), math.radians(250)
            n = 26
            outer = [
                (
                    cx + ro * math.cos(a0 + (a1 - a0) * i / n),
                    cy + ro * math.sin(a0 + (a1 - a0) * i / n),
                )
                for i in range(n + 1)
            ]
            inner = [
                (
                    cx + ri * math.cos(a0 + (a1 - a0) * i / n),
                    cy + ri * math.sin(a0 + (a1 - a0) * i / n),
                )
                for i in range(n, -1, -1)
            ]
            mid_r = (ro + ri) / 2
            ex = cx + mid_r * math.cos(a0)
            ey = cy + mid_r * math.sin(a0)
            tx, ty = -math.sin(a0), math.cos(a0)
            nx, ny = math.cos(a0), math.sin(a0)
            head = [
                (ex + nx * 6.5, ey + ny * 6.5),
                (ex - nx * 6.5, ey - ny * 6.5),
                (ex - tx * 7.5, ey - ty * 7.5),
            ]

            def ring(m: pygame.Surface) -> None:
                pygame.draw.polygon(
                    m, (255, 255, 255), [p(*q) for q in outer + inner]
                )
                pygame.draw.polygon(m, (255, 255, 255), [p(*q) for q in head])

            self._paint(
                big,
                ring,
                (255, 244, 190),
                (176, 112, 30),
                5 * u,
                29 * u,
                outline=(70, 40, 8),
                outline_w=1.0,
            )
        elif kind == "palette":
            def board(m: pygame.Surface) -> None:
                pygame.draw.ellipse(
                    m, (255, 255, 255), pygame.Rect(p(2, 6), p(26, 21))
                )
                pygame.draw.circle(m, (0, 0, 0, 0), p(9.5, 21.0), r(2.8))
                pygame.draw.circle(m, (0, 0, 0, 0), p(4.0, 25.5), r(4.0))

            self._paint(
                big,
                board,
                (252, 236, 200),
                (186, 140, 84),
                6 * u,
                27 * u,
                outline=(80, 50, 20),
                outline_w=1.0,
            )
            for (dx, dy), col in (
                ((9.0, 12.0), (226, 48, 52)),
                ((15.5, 10.0), (252, 200, 40)),
                ((21.5, 12.0), (52, 176, 88)),
                ((23.0, 18.5), (52, 112, 230)),
                ((16.5, 19.5), (156, 80, 210)),
            ):
                pygame.draw.circle(big, (40, 20, 10), p(dx, dy + 0.4), r(2.9))
                pygame.draw.circle(big, col, p(dx, dy), r(2.6))
                pygame.draw.circle(
                    big, (255, 255, 255), p(dx - 0.8, dy - 0.9), r(0.8)
                )

            def brush(m: pygame.Surface) -> None:
                self._thick_polyline(
                    m, (255, 255, 255), [p(30, 3), p(22.5, 17)], r(2.6)
                )

            self._paint(
                big,
                brush,
                (210, 140, 70),
                (120, 60, 20),
                3 * u,
                18 * u,
                outline=(50, 24, 6),
                outline_w=0.8,
            )
            pygame.draw.polygon(
                big,
                (40, 30, 30),
                [p(21.0, 16.0), p(24.2, 17.8), p(20.0, 23.5)],
            )
        elif kind == "stats":
            bars = (
                (5.0, 9.0, (255, 140, 120), (190, 36, 40)),
                (12.5, 14.0, (255, 230, 120), (226, 140, 20)),
                (20.0, 20.0, (150, 210, 255), (30, 90, 206)),
            )
            for bx, bh, top, bot in bars:
                def bar(
                    m: pygame.Surface,
                    bx: float = bx,
                    bh: float = bh,
                ) -> None:
                    pygame.draw.rect(
                        m,
                        (255, 255, 255),
                        pygame.Rect(p(bx, 28 - bh), p(6, bh)),
                        border_radius=r(1.0),
                    )

                self._paint(
                    big,
                    bar,
                    top,
                    bot,
                    (28 - bh) * u,
                    28 * u,
                    outline=(20, 16, 20),
                    outline_w=0.9,
                )
            line = [p(3, 20), p(10, 14), p(16, 16.5), p(25.5, 6.5)]
            self._thick_polyline(big, (40, 26, 6), line, r(3.4))
            self._thick_polyline(big, GOLD_LIGHT, line, r(2.0))
            pygame.draw.polygon(
                big, GOLD_LIGHT, [p(29.5, 2.5), p(21.5, 4.8), p(27.2, 10.5)]
            )
            self._thick_polyline(
                big, GOLD_BASE, [p(2, 28.5), p(29, 28.5)], r(1.4)
            )
        elif kind == "crown":
            shield = [
                (6.5, 11.0),
                (16.0, 8.0),
                (25.5, 11.0),
                (25.0, 19.0),
                (21.0, 25.5),
                (16.0, 29.0),
                (11.0, 25.5),
                (7.0, 19.0),
            ]

            def shield_fn(m: pygame.Surface) -> None:
                pygame.draw.polygon(
                    m, (255, 255, 255), [p(*q) for q in shield]
                )

            self._paint(
                big,
                shield_fn,
                (180, 140, 250),
                (64, 34, 140),
                8 * u,
                29 * u,
                outline=(40, 24, 8),
                outline_w=0.8,
            )
            self._thick_polyline(
                big, GOLD_LIGHT, [p(*q) for q in shield], r(1.5), closed=True
            )

            def lily(m: pygame.Surface) -> None:
                pygame.draw.polygon(
                    m,
                    (255, 255, 255),
                    [p(16, 12), p(18.4, 17), p(16, 24), p(13.6, 17)],
                )
                pygame.draw.circle(m, (255, 255, 255), p(12.0, 17.5), r(2.2))
                pygame.draw.circle(m, (255, 255, 255), p(20.0, 17.5), r(2.2))
                pygame.draw.rect(
                    m, (255, 255, 255), pygame.Rect(p(12, 19.5), p(8, 1.8))
                )

            self._paint(
                big,
                lily,
                (255, 244, 190),
                (190, 130, 40),
                12 * u,
                24 * u,
                outline=None,
            )
            crown = [
                (9.0, 9.0),
                (8.0, 2.5),
                (12.5, 5.5),
                (16.0, 1.0),
                (19.5, 5.5),
                (24.0, 2.5),
                (23.0, 9.0),
            ]

            def crown_fn(m: pygame.Surface) -> None:
                pygame.draw.polygon(
                    m, (255, 255, 255), [p(*q) for q in crown]
                )

            self._paint(
                big,
                crown_fn,
                (255, 246, 196),
                (200, 140, 40),
                1 * u,
                9 * u,
                outline=(70, 40, 8),
                outline_w=0.8,
            )
            for gx in (8.0, 16.0, 24.0):
                gy = 2.2 if gx != 16 else 1.2
                pygame.draw.circle(
                    big, (120, 200, 255), p(gx, gy), r(1.1)
                )
        elif kind == "gear":
            cx, cy = 16.0, 16.0
            teeth = 8
            gear_pts: list[tuple[float, float]] = []
            for idx in range(teeth):
                base = (2.0 * math.pi * idx) / teeth
                for da, rad_v in (
                    (-0.22, 10.2),
                    (-0.12, 13.6),
                    (0.12, 13.6),
                    (0.22, 10.2),
                ):
                    ang = base + da
                    gear_pts.append(
                        (
                            cx + rad_v * math.cos(ang),
                            cy + rad_v * math.sin(ang),
                        )
                    )

            def gear_fn(m: pygame.Surface) -> None:
                pygame.draw.polygon(
                    m, (255, 255, 255), [p(*q) for q in gear_pts]
                )
                pygame.draw.circle(m, (0, 0, 0, 0), p(cx, cy), r(4.8))

            self._paint(
                big,
                gear_fn,
                GOLD_SPECULAR,
                (168, 108, 30),
                2 * u,
                30 * u,
                outline=(58, 34, 8),
                outline_w=1.0,
            )
            pygame.draw.circle(big, GOLD_LIGHT, p(cx, cy), r(6.2), r(1.3))
            self._draw_3d_gem(big, p(cx, cy), r(4.2), outline=r(0.9))

    @staticmethod
    def _draw_star(
        target: pygame.Surface,
        center: tuple[int, int],
        outer: int,
        inner: int,
        points: int,
        color: tuple[int, int, int],
    ) -> None:
        """Draw a filled star polygon with the given number of points."""
        cx, cy = center
        pts = []
        for i in range(points * 2):
            a = -math.pi / 2 + math.pi * i / points
            rad = outer if i % 2 == 0 else inner
            pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
        pygame.draw.polygon(target, color, pts)

    def _get_dock_icon(
        self,
        kind: str,
        state: str,
        size: int,
    ) -> pygame.Surface:
        """Return a cached illustrated icon (normal, hover, or disabled)."""
        key = ("art", kind, state, size)
        cached = self._medal_cache.get(key)
        if cached is not None:
            return cached
        s = SS
        pad = max(4, size // 5)
        full = size + 2 * pad
        art = pygame.Surface((size * s, size * s), pygame.SRCALPHA)
        self._paint_icon_art(art, kind, size * s / 32.0)
        art = self._downsample(art, (size, size))

        if state == "disabled":
            art = pygame.transform.grayscale(art)
            art.fill(
                (200, 196, 190, 175), special_flags=pygame.BLEND_RGBA_MULT
            )

        surf = pygame.Surface((full, full), pygame.SRCALPHA)
        sil = art.copy()
        sil.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MULT)
        shadow = pygame.Surface((full, full), pygame.SRCALPHA)
        shadow.blit(sil, (pad + 1, pad + 2))
        surf.blit(pygame.transform.gaussian_blur(shadow, 2), (0, 0))
        if state == "hover":
            glow_src = art.copy()
            glow_src.fill(
                (255, 214, 120, 255), special_flags=pygame.BLEND_RGBA_MULT
            )
            glow = pygame.Surface((full, full), pygame.SRCALPHA)
            glow.blit(glow_src, (pad, pad))
            glow = pygame.transform.gaussian_blur(glow, max(2, pad // 2))
            surf.blit(glow, (0, 0))
            surf.blit(glow, (0, 0))
            art.fill((28, 28, 28, 0), special_flags=pygame.BLEND_RGBA_ADD)
        surf.blit(art, (pad, pad))
        self._medal_cache[key] = surf
        return surf

    def _get_deal_orb(self, mr: int, hovered: bool) -> pygame.Surface:
        """Return a cached crystal-orb New Deal medallion in a gold ring."""
        key = ("orb", mr, hovered)
        cached = self._medal_cache.get(key)
        if cached is not None:
            return cached
        s = SS
        half = mr + 12
        big = pygame.Surface((half * 2 * s, half * 2 * s), pygame.SRCALPHA)
        c = (half * s, half * s)
        R = mr * s
        u = max(1, int(round(mr / 30.0 * s)))

        shadow = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        pygame.draw.circle(
            shadow, (0, 0, 0, 210), (c[0] + s, c[1] + 4 * s), R + 5 * u
        )
        big.blit(pygame.transform.gaussian_blur(shadow, 3 * s), (0, 0))
        if hovered:
            glow = pygame.Surface(big.get_size(), pygame.SRCALPHA)
            pygame.draw.circle(glow, (255, 210, 120, 150), c, R + 8 * u)
            big.blit(pygame.transform.gaussian_blur(glow, 5 * s), (0, 0))

        def ring(m: pygame.Surface) -> None:
            pygame.draw.circle(m, (255, 255, 255), c, R + 2 * u)

        self._paint(
            big,
            ring,
            GOLD_SPECULAR,
            GOLD_SHADOW,
            c[1] - R,
            c[1] + R,
            outline=BRONZE_DARK,
            outline_w=1.2,
        )
        pygame.draw.circle(big, BRONZE_DARK, c, R - 3 * u)
        orb_r = R - 4 * u
        for step in range(orb_r, 0, -s):
            t = step / orb_r
            col = self._lerp((126, 186, 236), (14, 34, 76), t**0.8)
            off = int((1.0 - t) * 5 * u)
            pygame.draw.circle(big, col, (c[0] - off, c[1] - off), step)
        rim = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        pygame.draw.circle(rim, (170, 220, 255, 90), c, orb_r, 2 * u)
        big.blit(rim, (0, 0))

        cw, ch = int(orb_r * 0.62), int(orb_r * 0.9)
        for ang, ox in ((16, -0.2), (-12, 0.22)):
            card = pygame.Surface((cw, ch), pygame.SRCALPHA)

            def cface(m: pygame.Surface) -> None:
                pygame.draw.rect(
                    m, (255, 255, 255), m.get_rect(), border_radius=3 * u
                )

            self._paint(
                card,
                cface,
                (255, 252, 240),
                (222, 206, 170),
                0,
                ch,
                outline=None,
            )
            pygame.draw.rect(
                card, GOLD_BASE, card.get_rect(), u, border_radius=3 * u
            )
            mx, my = cw // 2, ch // 2
            dw, dh = cw * 0.26, ch * 0.26
            pygame.draw.polygon(
                card,
                (40, 90, 190),
                [(mx, my - dh), (mx + dw, my), (mx, my + dh), (mx - dw, my)],
            )
            rot = pygame.transform.rotate(card, ang)
            rot_center = (c[0] + int(ox * orb_r), c[1] + s)
            big.blit(rot, rot.get_rect(center=rot_center))

        gloss = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        gloss_rect = pygame.Rect(
            c[0] - orb_r * 0.7,
            c[1] - orb_r * 0.92,
            orb_r * 1.3,
            orb_r * 0.75,
        )
        pygame.draw.ellipse(gloss, (255, 255, 255, 70), gloss_rect)
        big.blit(pygame.transform.gaussian_blur(gloss, 2 * s), (0, 0))

        for ang in (math.pi, 0.0, -math.pi / 2):
            gx = c[0] + int((R + u) * math.cos(ang))
            gy = c[1] + int((R + u) * math.sin(ang))
            self._draw_3d_gem(big, (gx, gy), 5 * u, outline=u)

        cached = self._downsample(big, (half * 2, half * 2))
        self._medal_cache[key] = cached
        return cached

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
        """Draw crisp pure-vector icons; scale multiplies every dimension."""
        cx, cy = center

        def p(dx: float, dy: float) -> tuple[int, int]:
            return (int(round(cx + dx * scale)), int(round(cy + dy * scale)))

        stroke = max(1, int(round(1.8 * scale)))
        if kind in ("undo", "redo"):
            d = -1 if kind == "undo" else 1
            r = 4.5
            pts = [p(d * 2, r)]
            for step in range(13):
                a = math.pi * step / 12
                pts.append(
                    p(-d * 2 - d * r * math.sin(a), 1 + r * math.cos(a))
                )
            pts.append(p(d * 2, -r + 1))
            self._thick_polyline(target, color, pts, stroke)
            pygame.draw.polygon(
                target,
                color,
                [p(d * 6, -r + 1), p(d * 2, -r - 3), p(d * 2, -r + 5)],
            )
        elif kind == "restart":
            r = 5.0
            pts = []
            for i in range(16):
                ang = -0.3 + 1.55 * math.pi * i / 15
                pts.append(p(r * math.cos(ang), r * math.sin(ang)))
            self._thick_polyline(target, color, pts, stroke)
            hx = (pts[-1][0] - cx) / scale
            hy = (pts[-1][1] - cy) / scale
            pygame.draw.polygon(
                target,
                color,
                [p(hx + 4, hy), p(hx - 2, hy - 4), p(hx - 2, hy + 3)],
            )
        elif kind == "hint":
            self._thick_polyline(target, color, [p(-5, 5), p(2, -2)], stroke)
            self._draw_star4(
                target, p(3, -3), max(1, int(round(4 * scale))), color
            )
        elif kind == "palette":
            pygame.draw.circle(
                target, color, p(0, 0), int(round(5.5 * scale)),
                max(1, int(round(1.2 * scale))),
            )
            for ox, oy in ((-2, -2), (2, -2), (2, 2)):
                pygame.draw.circle(
                    target, color, p(ox, oy), max(1, int(round(1.1 * scale)))
                )
        elif kind == "stats":
            for ox, bh in ((-4, 4), (0, 7), (4, 10)):
                left, top = p(ox - 1.2, 5 - bh)
                pygame.draw.rect(
                    target,
                    color,
                    pygame.Rect(
                        left,
                        top,
                        max(1, int(round(2.6 * scale))),
                        max(1, int(round(bh * scale))),
                    ),
                )
        elif kind == "fullscreen":
            for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                corner = p(sx * 6, sy * 4.5)
                self._thick_polyline(
                    target,
                    color,
                    [p(sx * 6, sy * 1.5), corner, p(sx * 3, sy * 4.5)],
                    stroke,
                )
        elif kind == "crown":
            pts = [
                p(-5, 4),
                p(-6, -2),
                p(-2, 1),
                p(0, -4),
                p(2, 1),
                p(6, -2),
                p(5, 4),
            ]
            self._thick_polyline(target, color, pts, stroke, closed=True)
