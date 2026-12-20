"""Supersampled 3D-lit card renderer, Gaussian shadows, and theme previews."""

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import pygame

from card import Card, Rank, Suit
from theme import (
    CARD_HEIGHT,
    CARD_RADIUS,
    CARD_WIDTH,
    CardPalette,
    ThemeManager,
)

HIGHLIGHT_COLORS: dict[str, tuple[int, int, int]] = {
    "hover": (156, 228, 255),
    "movable": (255, 232, 134),
    "selected": (255, 208, 72),
    "target": (114, 244, 170),
    "hint": (255, 218, 86),
}

_PIP_COORDS: dict[int, list[tuple[float, float, bool]]] = {
    2: [(0.50, 0.17, False), (0.50, 0.83, True)],
    3: [(0.50, 0.16, False), (0.50, 0.50, False), (0.50, 0.84, True)],
    4: [
        (0.24, 0.17, False),
        (0.76, 0.17, False),
        (0.24, 0.83, True),
        (0.76, 0.83, True),
    ],
    5: [
        (0.24, 0.17, False),
        (0.76, 0.17, False),
        (0.50, 0.50, False),
        (0.24, 0.83, True),
        (0.76, 0.83, True),
    ],
    6: [
        (0.24, 0.16, False),
        (0.76, 0.16, False),
        (0.24, 0.50, False),
        (0.76, 0.50, False),
        (0.24, 0.84, True),
        (0.76, 0.84, True),
    ],
    7: [
        (0.24, 0.16, False),
        (0.76, 0.16, False),
        (0.50, 0.33, False),
        (0.24, 0.50, False),
        (0.76, 0.50, False),
        (0.24, 0.84, True),
        (0.76, 0.84, True),
    ],
    8: [
        (0.24, 0.16, False),
        (0.76, 0.16, False),
        (0.50, 0.33, False),
        (0.24, 0.50, False),
        (0.76, 0.50, False),
        (0.50, 0.67, True),
        (0.24, 0.84, True),
        (0.76, 0.84, True),
    ],
    9: [
        (0.24, 0.14, False),
        (0.76, 0.14, False),
        (0.24, 0.38, False),
        (0.76, 0.38, False),
        (0.50, 0.50, False),
        (0.24, 0.62, True),
        (0.76, 0.62, True),
        (0.24, 0.86, True),
        (0.76, 0.86, True),
    ],
    10: [
        (0.24, 0.14, False),
        (0.76, 0.14, False),
        (0.50, 0.26, False),
        (0.24, 0.38, False),
        (0.76, 0.38, False),
        (0.24, 0.62, True),
        (0.76, 0.62, True),
        (0.50, 0.74, True),
        (0.24, 0.86, True),
        (0.76, 0.86, True),
    ],
}

_SUPERSAMPLE = 3
_REST_PAD = 8
_LIFT_PAD = 18


def _pil_to_pygame(img: Image.Image) -> pygame.Surface:
    """Convert an RGBA Pillow Image into a per-pixel-alpha Pygame Surface."""
    rgba = img.convert("RGBA")
    return pygame.image.frombytes(rgba.tobytes(), rgba.size, "RGBA")


def _load_pil_font(
    bold: bool,
    size: int,
    sans: bool = False,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a crisp TrueType font for supersampled card typography."""
    px = max(10, size)
    candidates = (
        ("segoeuib.ttf", "arialbd.ttf", "georgiab.ttf")
        if sans
        else (
            ("georgiab.ttf", "timesbd.ttf", "segoeuib.ttf")
            if bold
            else ("georgia.ttf", "times.ttf", "segoeui.ttf")
        )
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default()


class CardRenderer:
    """Renders supersampled anti-aliased cards, Gaussian shadows, and wells."""

    def __init__(self, theme: ThemeManager) -> None:
        self.theme = theme
        self.card_w: int = CARD_WIDTH
        self.card_h: int = CARD_HEIGHT
        self.card_radius: int = CARD_RADIUS

        self._face_cache: dict[tuple[Suit, Rank], pygame.Surface] = {}
        self._back_surface: pygame.Surface | None = None
        self._table_thumbs: dict[
            tuple[int, tuple[int, int]], pygame.Surface
        ] = {}
        self._back_thumbs: dict[
            tuple[int, tuple[int, int]], pygame.Surface
        ] = {}
        self._face_thumbs: dict[
            tuple[int, tuple[int, int]], pygame.Surface
        ] = {}
        self._bg_surface: pygame.Surface | None = None
        self._bg_size: tuple[int, int] = (0, 0)
        self._slot_cache: dict[tuple[Suit | None, bool], pygame.Surface] = {}

        self._rebuild_scaled_resources()

    @staticmethod
    def _font(
        family: str,
        size: int,
        bold: bool = False,
    ) -> pygame.font.Font:
        """Load a Pygame system font for empty foundation/stock glyphs."""
        clamped = max(8, size)
        loaded = pygame.font.SysFont(family, clamped, bold=bold)
        if loaded is not None:
            return loaded
        return pygame.font.Font(None, clamped)

    def set_card_size(self, card_w: int, card_h: int) -> None:
        """Update card dimensions on resize and rebuild cached card art."""
        if card_w == self.card_w and card_h == self.card_h:
            return
        self.card_w = card_w
        self.card_h = card_h
        self.card_radius = max(5, int(round(card_w * 0.095)))
        self._face_cache.clear()
        self._back_surface = None
        self._slot_cache.clear()
        self._rebuild_scaled_resources()

    def _rebuild_scaled_resources(self) -> None:
        """Rebuild slot fonts and true Gaussian-blurred drop shadows."""
        s = self.card_h / 110.0
        self._f_slot = self._font("segoeuisymbol", int(round(30 * s)))
        self._f_slot_halo = self._font("segoeuisymbol", int(round(34 * s)))

        self._resting_shadow = self._build_gaussian_shadow(
            pad=_REST_PAD,
            offset=(1, 2),
            blur_radius=2.6,
            alpha=84,
        )
        self._lifted_shadow = self._build_gaussian_shadow(
            pad=_LIFT_PAD,
            offset=(5, 9),
            blur_radius=6.2,
            alpha=120,
        )

    def _build_gaussian_shadow(
        self,
        pad: int,
        offset: tuple[int, int],
        blur_radius: float,
        alpha: int,
    ) -> pygame.Surface:
        """Build a silky optical Gaussian-blurred shadow with zero ring."""
        w = self.card_w + pad * 2
        h = self.card_h + pad * 2
        ox, oy = offset
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        box = (
            pad + ox,
            pad + oy,
            pad + ox + self.card_w - 1,
            pad + oy + self.card_h - 1,
        )
        draw.rounded_rectangle(
            box,
            radius=self.card_radius,
            fill=(0, 0, 0, alpha),
        )
        blurred = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
        return _pil_to_pygame(blurred)

    def invalidate_faces(self) -> None:
        """Clear cached card face surfaces after a face style change."""
        self._face_cache.clear()

    def invalidate_back(self) -> None:
        """Clear cached card back surface after a back selection change."""
        self._back_surface = None

    def invalidate_background(self) -> None:
        """Clear cached 3D table background surface."""
        self._bg_surface = None

    def clear_thumbnails(self) -> None:
        """Clear cached menu thumbnails when asset lists reload."""
        self._table_thumbs.clear()
        self._back_thumbs.clear()
        self._face_thumbs.clear()

    def draw_background(self, target: pygame.Surface) -> None:
        """Draw the full 3D perspective Royal Archives gaming table."""
        size = target.get_size()
        if self._bg_surface is None or self._bg_size != size:
            self._bg_size = size
            bg_path = self.theme.background_path
            if bg_path is not None and bg_path.is_file():
                raw = pygame.image.load(str(bg_path)).convert()
                scaled = pygame.transform.smoothscale(raw, size)
            else:
                scaled = self._procedural_3d_table(size)
            self._bg_surface = scaled
        target.blit(self._bg_surface, (0, 0))

    @staticmethod
    def _procedural_3d_table(size: tuple[int, int]) -> pygame.Surface:
        """Render a fallback 3D perspective mahogany & teal velvet table."""
        w, h = size
        surf = pygame.Surface(size)
        for y in range(h):
            t = y / max(1, h - 1)
            r = int(12 + 10 * (1.0 - abs(t - 0.45)))
            g = int(46 + 38 * (1.0 - abs(t - 0.48)))
            b = int(52 + 36 * (1.0 - abs(t - 0.48)))
            pygame.draw.line(surf, (r, g, b), (0, y), (w, y))
        return surf

    def get_back_surface(self) -> pygame.Surface:
        """Return the active anti-aliased 3D-beveled card back surface."""
        if self._back_surface is not None:
            return self._back_surface
        self._back_surface = self._render_masked_image(
            self.theme.card_back_path,
            (self.card_w, self.card_h),
            self.card_radius,
        )
        return self._back_surface

    def get_table_thumbnail(
        self,
        index: int,
        size: tuple[int, int],
    ) -> pygame.Surface:
        """Return a cached rounded widescreen thumbnail of 3D table index."""
        key = (index, size)
        cached = self._table_thumbs.get(key)
        if cached is not None:
            return cached
        path = (
            self.theme.backgrounds[index]
            if 0 <= index < len(self.theme.backgrounds)
            else None
        )
        surf = self._render_masked_image(path, size, radius=7)
        self._table_thumbs[key] = surf
        return surf

    def get_back_thumbnail(
        self,
        index: int,
        size: tuple[int, int],
    ) -> pygame.Surface:
        """Return a cached rounded portrait thumbnail of card back index."""
        key = (index, size)
        cached = self._back_thumbs.get(key)
        if cached is not None:
            return cached
        path = (
            self.theme.card_backs[index]
            if 0 <= index < len(self.theme.card_backs)
            else None
        )
        surf = self._render_masked_image(path, size, radius=6)
        self._back_thumbs[key] = surf
        return surf

    @staticmethod
    def _suit_ink(pal: CardPalette, suit: Suit) -> tuple[int, int, int]:
        """Resolve per-suit ink color (including 4-color deck overrides)."""
        if suit == Suit.DIAMONDS and pal.diamond_suit is not None:
            return pal.diamond_suit
        if suit == Suit.CLUBS and pal.club_suit is not None:
            return pal.club_suit
        if suit in (Suit.HEARTS, Suit.DIAMONDS):
            return pal.red_suit
        return pal.black_suit

    @staticmethod
    def _render_masked_image(
        img_path: Path | None,
        size: tuple[int, int],
        radius: int,
    ) -> pygame.Surface:
        """Supersample-mask and gold-rim an image asset via Pillow LANCZOS."""
        w, h = size
        ss = 2
        sw, sh, sr = w * ss, h * ss, radius * ss
        if img_path is not None and img_path.is_file():
            src = Image.open(img_path).convert("RGBA").resize(
                (sw, sh), Image.Resampling.LANCZOS
            )
        else:
            src = Image.new("RGBA", (sw, sh), (18, 36, 68, 255))

        mask = Image.new("L", (sw, sh), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, sw - 1, sh - 1), radius=sr, fill=255
        )
        out = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        out.paste(src, (0, 0), mask)

        draw = ImageDraw.Draw(out)
        draw.rounded_rectangle(
            (1, 1, sw - 2, sh - 2),
            radius=sr,
            outline=(236, 202, 124, 232),
            width=max(2, ss * 2 - 1),
        )
        final = out.resize((w, h), Image.Resampling.LANCZOS)
        return _pil_to_pygame(final)

    # --- Supersampled Luxury Vector Card Face Generator ---

    def get_face_surface(self, card: Card) -> pygame.Surface:
        """Return a cached 3x-supersampled anti-aliased card face surface."""
        key = (card.suit, card.rank)
        cached = self._face_cache.get(key)
        if cached is not None:
            return cached

        pil_card = self._render_pil_card(
            card,
            self.theme.palette,
            (self.card_w, self.card_h),
            self.card_radius,
        )
        surf = _pil_to_pygame(pil_card)
        self._face_cache[key] = surf
        return surf

    def get_face_preview(
        self,
        palette_index: int,
        size: tuple[int, int],
    ) -> pygame.Surface:
        """Return a fanned 3-card showcase (Court + Pip + Ace) for menus."""
        key = (palette_index, size)
        cached = self._face_thumbs.get(key)
        if cached is not None:
            return cached

        pal = self.theme.palettes[palette_index % len(self.theme.palettes)]
        tw, th = size
        canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))

        ch = max(46, int(round(th * 0.88)))
        cw = max(32, int(round(ch * 0.71)))
        if cw * 1.65 > tw:
            cw = max(30, int(round(tw / 1.68)))
            ch = int(round(cw / 0.71))
        rad = max(4, int(round(cw * 0.095)))

        is_four_col = pal.diamond_suit is not None or pal.club_suit is not None
        showcase = (
            [
                (Card(Suit.HEARTS, Rank.KING, True), -11, -0.32, 0.03),
                (Card(Suit.DIAMONDS, Rank.EIGHT, True), 0, 0.0, -0.02),
                (Card(Suit.CLUBS, Rank.ACE, True), 11, 0.32, 0.03),
            ]
            if is_four_col
            else [
                (Card(Suit.HEARTS, Rank.KING, True), -9, -0.26, 0.02),
                (Card(Suit.SPADES, Rank.ACE, True), 8, 0.24, 0.01),
            ]
        )

        for card_obj, angle, x_shift, y_shift in showcase:
            c_img = self._render_pil_card(card_obj, pal, (cw, ch), rad)
            pad = 10
            padded = Image.new("RGBA", (cw + pad * 2, ch + pad * 2), 0)
            sh = Image.new("RGBA", padded.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle(
                (pad + 1, pad + 2, pad + cw, pad + ch + 1),
                radius=rad,
                fill=(0, 0, 0, 110),
            )
            sh = sh.filter(ImageFilter.GaussianBlur(radius=2.8))
            padded.alpha_composite(sh)
            padded.alpha_composite(c_img, (pad, pad))

            rot = padded.rotate(
                -angle, resample=Image.Resampling.BICUBIC, expand=True
            )
            px = int(round(tw * 0.5 + x_shift * cw - rot.width / 2))
            py = int(round(th * 0.5 + y_shift * ch - rot.height / 2))
            canvas.alpha_composite(rot, (px, py))

        surf = _pil_to_pygame(canvas)
        self._face_thumbs[key] = surf
        return surf

    def _render_pil_card(
        self,
        card: Card,
        pal: CardPalette,
        size: tuple[int, int],
        radius: int,
    ) -> Image.Image:
        """Render one complete card face at 3x resolution and downsample."""
        w, h = size
        ss = _SUPERSAMPLE
        sw, sh, sr = w * ss, h * ss, radius * ss

        img = self._build_pil_blank(pal, (sw, sh), sr)
        draw = ImageDraw.Draw(img)
        ink = self._suit_ink(pal, card.suit)

        self._draw_pil_corners(img, card, ink, pal)
        self._draw_pil_center(img, draw, card, ink, pal)

        return img.resize((w, h), Image.Resampling.LANCZOS)

    @staticmethod
    def _build_pil_blank(
        pal: CardPalette,
        size: tuple[int, int],
        radius: int,
    ) -> Image.Image:
        """Create a 3D paper-beveled rounded card stock with clean margins."""
        sw, sh = size
        t = np.linspace(0.0, 1.0, sh, dtype=np.float32)[:, None]
        top = np.array(pal.face_top, dtype=np.float32)
        bot = np.array(pal.face_bottom, dtype=np.float32)
        rgb = np.clip(top + (bot - top) * t, 0, 255).astype(np.uint8)
        rgb_grid = np.broadcast_to(rgb[:, None, :], (sh, sw, 3)).copy()
        grad = Image.fromarray(rgb_grid, mode="RGB").convert("RGBA")

        mask = Image.new("L", (sw, sh), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, sw - 1, sh - 1), radius=radius, fill=255
        )
        card_img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        card_img.paste(grad, (0, 0), mask)

        draw = ImageDraw.Draw(card_img)
        is_dark = sum(pal.face_top) < 360
        spec_col = (
            (255, 246, 214, 48) if is_dark else (255, 255, 255, 165)
        )
        draw.rounded_rectangle(
            (3, 3, sw - 4, sh - 4),
            radius=max(2, radius - 3),
            outline=spec_col,
            width=2,
        )
        draw.rounded_rectangle(
            (1, 1, sw - 2, sh - 2),
            radius=radius,
            outline=(*pal.border, 255),
            width=3,
        )
        return card_img

    def _draw_pil_corners(
        self,
        img: Image.Image,
        card: Card,
        ink: tuple[int, int, int],
        pal: CardPalette,
    ) -> None:
        """Draw crisp corner indices plus top-right cascade-visible suit."""
        sw, sh = img.size
        lg = pal.large_print
        font_px = int(round(sh * (0.145 if lg else 0.116)))
        if card.rank == Rank.TEN:
            font_px = int(round(font_px * 0.88))
        font = _load_pil_font(bold=True, size=font_px, sans=lg)

        band_h = int(round(sh * 0.30))
        band = Image.new("RGBA", (sw, band_h), (0, 0, 0, 0))
        p_draw = ImageDraw.Draw(band)

        cx = int(round(sw * (0.125 if lg else 0.114)))
        top_y = int(round(sh * 0.028))

        label = card.rank.label
        if label == "10":
            b1 = p_draw.textbbox((0, 0), "1", font=font)
            b0 = p_draw.textbbox((0, 0), "0", font=font)
            w1 = b1[2] - b1[0]
            w0 = b0[2] - b0[0]
            kern = -max(2, int(round(font_px * 0.11)))
            tot_w = w1 + kern + w0
            sx = cx - tot_w // 2
            p_draw.text(
                (sx - b1[0], top_y - b1[1]), "1", font=font, fill=(*ink, 255)
            )
            p_draw.text(
                (sx + w1 + kern - b0[0], top_y - b0[1]),
                "0",
                font=font,
                fill=(*ink, 255),
            )
            text_h = max(b1[3] - b1[1], b0[3] - b0[1])
        else:
            bb = p_draw.textbbox((0, 0), label, font=font)
            tw = bb[2] - bb[0]
            text_h = bb[3] - bb[1]
            p_draw.text(
                (cx - tw // 2 - bb[0], top_y - bb[1]),
                label,
                font=font,
                fill=(*ink, 255),
            )

        pip_r = sw * (0.058 if lg else 0.047)
        pip_cy = top_y + text_h + int(round(pip_r * 1.06))
        self._draw_vector_suit(
            p_draw, card.suit, (float(cx), float(pip_cy)), pip_r, (*ink, 255)
        )

        # Auxiliary top-right suit pip so tall 12-card cascades stay legible
        tr_r = sw * (0.046 if lg else 0.040)
        tr_cy = top_y + text_h * 0.54
        self._draw_vector_suit(
            p_draw,
            card.suit,
            (float(sw - cx), float(tr_cy)),
            tr_r,
            (*ink, 255),
        )

        img.alpha_composite(band, (0, 0))
        rot_band = band.rotate(180)
        img.alpha_composite(rot_band, (0, sh - band_h))

    def _draw_pil_center(
        self,
        img: Image.Image,
        draw: ImageDraw.ImageDraw,
        card: Card,
        ink: tuple[int, int, int],
        pal: CardPalette,
    ) -> None:
        """Render ornate Ace emblem, double-headed Court art, or clean pips."""
        sw, sh = img.size
        cx, cy = sw / 2.0, sh / 2.0

        if card.rank in (Rank.JACK, Rank.QUEEN, Rank.KING):
            self._draw_court_portrait(img, draw, card, ink, pal)
            return

        if card.rank == Rank.ACE:
            self._draw_ace_medallion(draw, card.suit, (cx, cy), sw, ink, pal)
            return

        if pal.large_print:
            self._draw_vector_suit(
                draw,
                card.suit,
                (cx, cy + sh * 0.04),
                sw * 0.21,
                (*ink, 255),
            )
            return

        pips = _PIP_COORDS.get(int(card.rank), [])
        lx = sw * 0.245
        ty = sh * 0.165
        span_w = sw - 2.0 * lx
        span_h = sh - 2.0 * ty
        pip_r = sw * (0.072 if int(card.rank) <= 6 else 0.066)

        for nx, ny, inverted in pips:
            px = lx + nx * span_w
            py = ty + ny * span_h
            self._draw_vector_suit(
                draw,
                card.suit,
                (px, py),
                pip_r,
                (*ink, 255),
                inverted=inverted,
            )

    def _draw_ace_medallion(
        self,
        draw: ImageDraw.ImageDraw,
        suit: Suit,
        center: tuple[float, float],
        sw: int,
        ink: tuple[int, int, int],
        pal: CardPalette,
    ) -> None:
        """Render a royal filigree medallion behind the central Ace emblem."""
        cx, cy = center
        acc = pal.accent
        is_spade = suit == Suit.SPADES
        outer_r = sw * (0.285 if is_spade else 0.245)

        if pal.ornament != "clean":
            for i in range(12):
                ang = (2.0 * math.pi * i) / 12.0
                r_tip = outer_r * (1.08 if i % 3 == 0 else 0.96)
                a_l, a_r = ang - 0.12, ang + 0.12
                pts = [
                    (
                        cx + outer_r * 0.72 * math.cos(a_l),
                        cy + outer_r * 0.72 * math.sin(a_l),
                    ),
                    (cx + r_tip * math.cos(ang), cy + r_tip * math.sin(ang)),
                    (
                        cx + outer_r * 0.72 * math.cos(a_r),
                        cy + outer_r * 0.72 * math.sin(a_r),
                    ),
                ]
                draw.polygon(pts, fill=(*acc, 68 if i % 3 else 128))

            for mult, alpha, width in (
                (0.88, 165, 2),
                (0.76, 95, 2),
            ):
                rr = outer_r * mult
                draw.ellipse(
                    (cx - rr, cy - rr, cx + rr, cy + rr),
                    outline=(*acc, alpha),
                    width=width,
                )

        suit_r = sw * (0.215 if is_spade else 0.185)
        self._draw_vector_suit(draw, suit, (cx, cy), suit_r, (*ink, 255))
        if is_spade and pal.ornament != "clean":
            self._draw_vector_suit(
                draw, suit, (cx, cy), suit_r * 0.56, (*acc, 210)
            )
            self._draw_vector_suit(
                draw, suit, (cx, cy), suit_r * 0.36, (*ink, 255)
            )

    def _draw_court_portrait(
        self,
        img: Image.Image,
        draw: ImageDraw.ImageDraw,
        card: Card,
        ink: tuple[int, int, int],
        pal: CardPalette,
    ) -> None:
        """Render a double-headed reversible Royal Court illustration."""
        sw, sh = img.size
        left = int(round(sw * 0.235))
        right = sw - left
        top = int(round(sh * 0.135))
        bottom = sh - top
        fw = right - left
        fh = bottom - top
        acc = pal.accent
        is_dark = sum(pal.face_top) < 360

        bg_tint = (
            tuple(min(255, c + 12) for c in pal.face_bottom)
            if is_dark
            else tuple(max(0, c - 10) for c in pal.face_bottom)
        )
        draw.rounded_rectangle(
            (left, top, right, bottom),
            radius=max(6, int(sw * 0.03)),
            fill=(*bg_tint, 255),
            outline=(*acc, 235),
            width=3,
        )
        draw.rounded_rectangle(
            (left + 6, top + 6, right - 6, bottom - 6),
            radius=max(4, int(sw * 0.02)),
            outline=(*ink, 95),
            width=1,
        )

        half_h = fh // 2
        half = Image.new("RGBA", (fw, half_h), (0, 0, 0, 0))
        hd = ImageDraw.Draw(half)
        self._paint_court_half(hd, (fw, half_h), card, ink, pal)

        img.alpha_composite(half, (left, top))
        bot_half = half.rotate(180)
        img.alpha_composite(bot_half, (left, bottom - half_h))

        mid_y = (top + bottom) // 2
        band_h = max(4, int(round(sh * 0.016)))
        draw.rectangle(
            (left + 4, mid_y - band_h, right - 4, mid_y + band_h),
            fill=(*acc, 240),
            outline=(*ink, 160),
            width=1,
        )
        for step in (-0.28, 0.0, 0.28):
            dx = int(round((left + right) * 0.5 + step * fw))
            draw.polygon(
                [
                    (dx, mid_y - band_h + 1),
                    (dx + band_h, mid_y),
                    (dx, mid_y + band_h - 1),
                    (dx - band_h, mid_y),
                ],
                fill=(*ink, 225),
            )

    def _paint_court_half(
        self,
        hd: ImageDraw.ImageDraw,
        size: tuple[int, int],
        card: Card,
        ink: tuple[int, int, int],
        pal: CardPalette,
    ) -> None:
        """Paint one upright half of a symmetric King, Queen, or Jack card."""
        fw, hh = size
        cx = fw / 2.0
        acc = pal.accent
        is_red = card.suit in (Suit.HEARTS, Suit.DIAMONDS)
        velvet = (168, 32, 48, 245) if is_red else (28, 56, 92, 245)
        trim = (*acc, 255)
        ivory = (250, 240, 222, 255)
        hair = (212, 184, 134, 255)
        line_c = (42, 32, 26, 235)

        # Subtle background heraldic weapon / scepter behind sovereign
        if card.rank == Rank.KING:
            hd.line(
                [(fw * 0.80, hh * 0.16), (fw * 0.68, hh * 0.96)],
                fill=trim,
                width=4,
            )
            hd.ellipse(
                (
                    fw * 0.76,
                    hh * 0.10,
                    fw * 0.85,
                    hh * 0.21,
                ),
                fill=(*ink, 235),
                outline=trim,
                width=2,
            )
        elif card.rank == Rank.QUEEN:
            sx, sy = fw * 0.79, hh * 0.24
            hd.line([(sx, sy), (fw * 0.71, hh * 0.95)], fill=trim, width=3)
            for k in range(5):
                a = 2.0 * math.pi * k / 5.0
                px = sx + fw * 0.045 * math.cos(a)
                py = sy + fw * 0.045 * math.sin(a)
                rr = fw * 0.032
                hd.ellipse((px - rr, py - rr, px + rr, py + rr), fill=velvet)
            hd.ellipse(
                (
                    sx - fw * 0.025,
                    sy - fw * 0.025,
                    sx + fw * 0.025,
                    sy + fw * 0.025,
                ),
                fill=trim,
            )
        else:
            bx = fw * 0.80
            hd.line([(bx, hh * 0.14), (bx, hh * 0.96)], fill=trim, width=3)
            hd.polygon(
                [
                    (bx, hh * 0.06),
                    (bx + fw * 0.06, hh * 0.22),
                    (bx, hh * 0.27),
                    (bx - fw * 0.05, hh * 0.22),
                ],
                fill=(210, 218, 228, 255),
                outline=line_c,
            )

        # Mini suit crest in upper-left court field
        self._draw_vector_suit(
            hd, card.suit, (fw * 0.19, hh * 0.24), fw * 0.095, (*ink, 235)
        )

        # Royal Robe & Brocade Shoulders
        sh_top = hh * 0.58
        hd.pieslice(
            (cx - fw * 0.46, sh_top, cx + fw * 0.46, hh * 1.48),
            start=180,
            end=360,
            fill=velvet,
            outline=trim,
            width=3,
        )
        # Golden V-collar / Ermine stole & central jewel
        hd.polygon(
            [
                (cx - fw * 0.23, sh_top + hh * 0.04),
                (cx + fw * 0.23, sh_top + hh * 0.04),
                (cx + fw * 0.10, hh),
                (cx - fw * 0.10, hh),
            ],
            fill=(*ink, 230),
            outline=trim,
        )
        hd.line(
            [(cx - fw * 0.22, sh_top + 3), (cx, hh * 0.88)],
            fill=trim,
            width=3,
        )
        hd.line(
            [(cx + fw * 0.22, sh_top + 3), (cx, hh * 0.88)],
            fill=trim,
            width=3,
        )
        self._draw_vector_suit(
            hd, card.suit, (cx, hh * 0.80), fw * 0.075, trim
        )

        # Hair / Locks behind head
        head_r = fw * 0.165
        head_cy = hh * 0.43
        hd.ellipse(
            (
                cx - head_r * 1.42,
                head_cy - head_r * 0.85,
                cx + head_r * 1.42,
                head_cy + head_r * 1.25,
            ),
            fill=hair,
            outline=line_c,
            width=2,
        )

        # Face oval & woodcut features
        hd.ellipse(
            (
                cx - head_r,
                head_cy - head_r * 1.05,
                cx + head_r,
                head_cy + head_r * 1.08,
            ),
            fill=ivory,
            outline=line_c,
            width=2,
        )
        ey = head_cy - head_r * 0.14
        for sgn in (-1, 1):
            ex = cx + sgn * head_r * 0.40
            hd.ellipse(
                (ex - 2.5, ey - 1.8, ex + 2.5, ey + 1.8), fill=line_c
            )
            hd.arc(
                (ex - 5, ey - 5, ex + 5, ey + 1),
                start=200,
                end=340,
                fill=line_c,
                width=2,
            )
        hd.line(
            [(cx, ey + 1), (cx - 1.5, head_cy + head_r * 0.28)],
            fill=line_c,
            width=2,
        )

        if card.rank == Rank.KING:
            # Sculpted sovereign beard & curved mustache (no flat face line)
            beard = [
                (cx - head_r * 0.92, head_cy + head_r * 0.10),
                (cx - head_r * 0.42, head_cy + head_r * 0.56),
                (cx, head_cy + head_r * 0.46),
                (cx + head_r * 0.42, head_cy + head_r * 0.56),
                (cx + head_r * 0.92, head_cy + head_r * 0.10),
                (cx + head_r * 0.76, head_cy + head_r * 0.96),
                (cx, head_cy + head_r * 1.30),
                (cx - head_r * 0.76, head_cy + head_r * 0.96),
            ]
            hd.polygon(beard, fill=hair, outline=line_c)
            my = head_cy + head_r * 0.36
            hd.line(
                [
                    (cx - head_r * 0.46, my + 2),
                    (cx, my - 1.5),
                    (cx + head_r * 0.46, my + 2),
                ],
                fill=line_c,
                width=2,
            )
        else:
            my = head_cy + head_r * 0.50
            hd.arc(
                (cx - 5, my - 3, cx + 5, my + 3),
                start=15,
                end=165,
                fill=(164, 44, 52, 235),
                width=2,
            )

        # Rank-specific Crown / Tiara / Cavalier Cap
        cr_bot = head_cy - head_r * 0.78
        if card.rank == Rank.KING:
            cw = head_r * 1.28
            ch = hh * 0.20
            pts = [
                (cx - cw * 0.92, cr_bot),
                (cx - cw * 1.06, cr_bot - ch),
                (cx - cw * 0.50, cr_bot - ch * 0.45),
                (cx, cr_bot - ch * 1.18),
                (cx + cw * 0.50, cr_bot - ch * 0.45),
                (cx + cw * 1.06, cr_bot - ch),
                (cx + cw * 0.92, cr_bot),
            ]
            hd.polygon(pts, fill=trim, outline=line_c)
            hd.rectangle(
                (cx - cw * 0.95, cr_bot - 4, cx + cw * 0.95, cr_bot + 3),
                fill=velvet,
                outline=line_c,
                width=1,
            )
        elif card.rank == Rank.QUEEN:
            cw = head_r * 1.18
            ch = hh * 0.18
            pts = [
                (cx - cw * 0.88, cr_bot),
                (cx - cw * 0.78, cr_bot - ch * 0.78),
                (cx - cw * 0.36, cr_bot - ch * 0.38),
                (cx, cr_bot - ch * 1.12),
                (cx + cw * 0.36, cr_bot - ch * 0.38),
                (cx + cw * 0.78, cr_bot - ch * 0.78),
                (cx + cw * 0.88, cr_bot),
            ]
            hd.polygon(pts, fill=trim, outline=line_c)
            for px_f, py_f in (
                (cx, cr_bot - ch * 1.16),
                (cx - cw * 0.78, cr_bot - ch * 0.82),
                (cx + cw * 0.78, cr_bot - ch * 0.82),
            ):
                hd.ellipse(
                    (px_f - 3, py_f - 3, px_f + 3, py_f + 3),
                    fill=ivory,
                    outline=line_c,
                )
        else:
            cw = head_r * 1.24
            ch = hh * 0.16
            cap_box = (
                cx - cw,
                cr_bot - ch * 1.1,
                cx + cw * 1.05,
                cr_bot + ch * 0.7,
            )
            hd.pieslice(
                cap_box,
                start=175,
                end=360,
                fill=velvet,
                outline=trim,
                width=2,
            )
            hd.polygon(
                [
                    (cx - cw * 0.75, cr_bot - ch * 0.5),
                    (cx - cw * 1.32, cr_bot - ch * 1.25),
                    (cx - cw * 0.35, cr_bot - ch * 0.95),
                ],
                fill=trim,
                outline=line_c,
            )
            hd.rectangle(
                (cx - cw * 0.95, cr_bot - 3, cx + cw * 0.95, cr_bot + 3),
                fill=trim,
                outline=line_c,
                width=1,
            )

    @staticmethod
    def _draw_vector_suit(
        draw: ImageDraw.ImageDraw,
        suit: Suit,
        center: tuple[float, float],
        rad: float,
        rgba: tuple[int, int, int, int],
        *,
        inverted: bool = False,
    ) -> None:
        """Render a smooth high-precision vector suit emblem at center."""
        cx, cy = center
        sgn = -1.0 if inverted else 1.0

        if suit == Suit.DIAMONDS:
            pts: list[tuple[float, float]] = []
            steps = 40
            for i in range(steps):
                a = 2.0 * math.pi * i / steps
                ca, sa = math.cos(a), math.sin(a)
                px = cx + (1.0 if ca >= 0 else -1.0) * (
                    abs(ca) ** 1.24
                ) * (rad * 0.82)
                py = cy + (1.0 if sa >= 0 else -1.0) * (
                    abs(sa) ** 1.24
                ) * (rad * 1.04)
                pts.append((px, py))
            draw.polygon(pts, fill=rgba)
            return

        if suit == Suit.HEARTS:
            pts = []
            steps = 56
            for i in range(steps):
                t = 2.0 * math.pi * i / steps
                hx = 16.0 * (math.sin(t) ** 3)
                hy = -(
                    13.0 * math.cos(t)
                    - 5.0 * math.cos(2.0 * t)
                    - 2.0 * math.cos(3.0 * t)
                    - math.cos(4.0 * t)
                )
                px = cx + (hx / 17.2) * rad * 0.96
                py = cy + sgn * ((hy - 1.2) / 17.2) * rad * 1.02
                pts.append((px, py))
            draw.polygon(pts, fill=rgba)
            return

        if suit == Suit.SPADES:
            pts = []
            steps = 56
            for i in range(steps):
                t = 2.0 * math.pi * i / steps
                hx = 16.0 * (math.sin(t) ** 3)
                hy = (
                    13.0 * math.cos(t)
                    - 5.0 * math.cos(2.0 * t)
                    - 2.0 * math.cos(3.0 * t)
                    - math.cos(4.0 * t)
                )
                px = cx + (hx / 17.5) * rad * 0.94
                py = cy + sgn * ((hy - 2.6) / 17.5) * rad * 0.92
                pts.append((px, py))
            draw.polygon(pts, fill=rgba)
            stem = [
                (cx - rad * 0.11, cy + sgn * rad * 0.22),
                (cx + rad * 0.11, cy + sgn * rad * 0.22),
                (cx + rad * 0.22, cy + sgn * rad * 0.72),
                (cx + rad * 0.38, cy + sgn * rad * 0.98),
                (cx - rad * 0.38, cy + sgn * rad * 0.98),
                (cx - rad * 0.22, cy + sgn * rad * 0.72),
            ]
            draw.polygon(stem, fill=rgba)
            return

        # Suit.CLUBS: three lush circular clover lobes + flared stem
        lr = rad * 0.43
        for ox, oy in (
            (0.0, -0.46),
            (-0.45, 0.10),
            (0.45, 0.10),
        ):
            lx = cx + ox * rad
            ly = cy + sgn * oy * rad
            draw.ellipse((lx - lr, ly - lr, lx + lr, ly + lr), fill=rgba)
        cr = rad * 0.24
        cy_hub = cy - sgn * rad * 0.04
        draw.ellipse(
            (cx - cr, cy_hub - cr, cx + cr, cy_hub + cr), fill=rgba
        )
        stem = [
            (cx - rad * 0.11, cy + sgn * rad * 0.10),
            (cx + rad * 0.11, cy + sgn * rad * 0.10),
            (cx + rad * 0.20, cy + sgn * rad * 0.68),
            (cx + rad * 0.37, cy + sgn * rad * 0.98),
            (cx - rad * 0.37, cy + sgn * rad * 0.98),
            (cx - rad * 0.20, cy + sgn * rad * 0.68),
        ]
        draw.polygon(stem, fill=rgba)

    # --- Drawing onto Pygame Target ---

    def draw_card(
        self,
        target: pygame.Surface,
        card: Card,
        pos: tuple[int, int],
        elevated: bool = False,
    ) -> None:
        """Draw a card with a smooth Gaussian shadow and lift offset."""
        x, y = pos
        if elevated:
            target.blit(self._lifted_shadow, (x - _LIFT_PAD, y - _LIFT_PAD))
            draw_pos = (x - 1, y - 3)
        else:
            target.blit(self._resting_shadow, (x - _REST_PAD, y - _REST_PAD))
            draw_pos = (x, y)

        face = (
            self.get_face_surface(card)
            if card.face_up
            else self.get_back_surface()
        )
        target.blit(face, draw_pos)

    def draw_card_flip(
        self,
        target: pygame.Surface,
        card: Card,
        pos: tuple[int, int],
        progress: float,
    ) -> None:
        """Draw a card turning face-up with 3D horizontal foreshortening."""
        clamped = min(max(progress, 0.0), 1.0)
        scale_x = abs(math.cos(math.pi * clamped))
        width = max(2, int(round(self.card_w * scale_x)))
        lift = int(round(4.0 * math.sin(math.pi * clamped)))
        source = (
            self.get_back_surface()
            if clamped < 0.5
            else self.get_face_surface(card)
        )
        scaled = pygame.transform.smoothscale(source, (width, self.card_h))
        draw_x = pos[0] + (self.card_w - width) // 2
        draw_y = pos[1] - lift
        target.blit(
            self._resting_shadow,
            (pos[0] - _REST_PAD, pos[1] - _REST_PAD),
        )
        target.blit(scaled, (draw_x, draw_y))

    def draw_empty_slot(
        self,
        target: pygame.Surface,
        pos: tuple[int, int],
        suit: Suit | None = None,
        is_stock: bool = False,
    ) -> None:
        """Render a soft sunken well or glowing golden foundation slot."""
        key = (suit, is_stock)
        cached = self._slot_cache.get(key)
        pad = 7
        if cached is None:
            cached = pygame.Surface(
                (self.card_w + pad * 2, self.card_h + pad * 2),
                pygame.SRCALPHA,
            )
            inner = pygame.Rect(pad, pad, self.card_w, self.card_h)
            if suit is not None:
                self._build_3d_foundation_well(cached, inner, suit)
            else:
                pygame.draw.rect(
                    cached,
                    (6, 14, 18, 46),
                    inner,
                    border_radius=self.card_radius,
                )
                pygame.draw.rect(
                    cached,
                    (224, 186, 102, 112 if is_stock else 54),
                    inner,
                    width=2 if is_stock else 1,
                    border_radius=self.card_radius,
                )
                if is_stock:
                    g = self._f_slot.render("↻", True, (244, 206, 116))
                    g.set_alpha(180)
                    cached.blit(
                        g,
                        (
                            inner.centerx - g.get_width() // 2,
                            inner.centery - g.get_height() // 2,
                        ),
                    )
            self._slot_cache[key] = cached
        target.blit(cached, (pos[0] - pad, pos[1] - pad))

    def _build_3d_foundation_well(
        self,
        surf: pygame.Surface,
        rect: pygame.Rect,
        suit: Suit,
    ) -> None:
        """Build a 3D sunken golden filigree foundation plaque."""
        for gw, alpha in ((5, 22), (3, 44)):
            pygame.draw.rect(
                surf,
                (250, 204, 98, alpha),
                rect.inflate(gw * 2, gw * 2),
                width=gw,
                border_radius=self.card_radius + gw,
            )
        pygame.draw.rect(
            surf, (8, 22, 28, 128), rect, border_radius=self.card_radius
        )
        pygame.draw.line(
            surf,
            (0, 0, 0, 130),
            (rect.left + 5, rect.top + 2),
            (rect.right - 5, rect.top + 2),
            2,
        )
        gold_hi = (250, 214, 126, 235)
        gold_mid = (198, 158, 76, 185)
        pygame.draw.rect(
            surf, gold_hi, rect, width=2, border_radius=self.card_radius
        )
        inset = rect.inflate(-8, -8)
        pygame.draw.rect(
            surf,
            gold_mid,
            inset,
            width=1,
            border_radius=max(2, self.card_radius - 2),
        )
        for cx, cy, dx, dy in (
            (inset.left + 3, inset.top + 3, 1, 1),
            (inset.right - 3, inset.top + 3, -1, 1),
            (inset.left + 3, inset.bottom - 3, 1, -1),
            (inset.right - 3, inset.bottom - 3, -1, -1),
        ):
            pygame.draw.circle(surf, gold_hi, (cx, cy), 2)
            pygame.draw.line(surf, gold_mid, (cx, cy), (cx + dx * 7, cy), 1)
            pygame.draw.line(surf, gold_mid, (cx, cy), (cx, cy + dy * 7), 1)

        for ox, oy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            halo = self._f_slot_halo.render(
                suit.symbol, True, (255, 214, 106)
            )
            halo.set_alpha(44)
            surf.blit(
                halo,
                (
                    rect.centerx - halo.get_width() // 2 + ox,
                    rect.centery - halo.get_height() // 2 + oy,
                ),
            )
        glyph = self._f_slot.render(suit.symbol, True, (254, 222, 140))
        glyph.set_alpha(238)
        surf.blit(
            glyph,
            (
                rect.centerx - glyph.get_width() // 2,
                rect.centery - glyph.get_height() // 2,
            ),
        )

    def draw_highlight(
        self,
        target: pygame.Surface,
        rect: pygame.Rect,
        style: str = "hover",
    ) -> None:
        """Draw a glowing 3D rounded highlight border around a card/stack."""
        color = HIGHLIGHT_COLORS.get(style, HIGHLIGHT_COLORS["hover"])
        glow = pygame.Surface(
            (rect.width + 10, rect.height + 10), pygame.SRCALPHA
        )
        pygame.draw.rect(
            glow,
            (*color, 96),
            glow.get_rect(),
            width=4,
            border_radius=self.card_radius + 4,
        )
        target.blit(glow, (rect.x - 5, rect.y - 5))
        pygame.draw.rect(
            target,
            color,
            rect,
            width=2,
            border_radius=self.card_radius,
        )
