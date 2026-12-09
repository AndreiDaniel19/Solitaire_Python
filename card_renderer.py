"""Cached rendering of playing cards, empty pile slots, shadows, and glows."""

import pygame

from card import Card, Color, Rank, Suit
from theme import (
    CARD_HEIGHT,
    CARD_RADIUS,
    CARD_WIDTH,
    ThemeManager,
)

HIGHLIGHT_COLORS: dict[str, tuple[int, int, int]] = {
    "hover": (130, 220, 255),
    "movable": (255, 232, 128),
    "selected": (255, 198, 46),
    "target": (82, 242, 148),
}


class CardRenderer:
    """Renders and caches Pygame surfaces for cards, slots, and backgrounds."""

    def __init__(self, theme: ThemeManager) -> None:
        self.theme = theme
        self._face_cache: dict[tuple[Suit, Rank], pygame.Surface] = {}
        self._back_surface: pygame.Surface | None = None
        self._bg_surface: pygame.Surface | None = None
        self._bg_size: tuple[int, int] = (0, 0)
        self._slot_cache: dict[Suit | None, pygame.Surface] = {}

        self._rank_font = self._load_font("georgia", 20, bold=True)
        self._corner_suit_font = self._load_font("segoeuisymbol", 16)
        self._center_suit_font = self._load_font("segoeuisymbol", 46)
        self._court_font = self._load_font("georgia", 28, bold=True)
        self._slot_font = self._load_font("segoeuisymbol", 34)

        self._shadow = self._build_shadow(spread=4, alpha=85)
        self._elevated_shadow = self._build_shadow(spread=10, alpha=125)

    @staticmethod
    def _load_font(
        family: str,
        size: int,
        bold: bool = False,
    ) -> pygame.font.Font:
        """Load a system font with graceful fallback to Pygame's default."""
        font = pygame.font.SysFont(family, size, bold=bold)
        if font is not None:
            return font
        return pygame.font.Font(None, size)

    @staticmethod
    def _build_shadow(spread: int, alpha: int) -> pygame.Surface:
        """Create a soft translucent drop-shadow surface for a card."""
        surf = pygame.Surface(
            (CARD_WIDTH + spread, CARD_HEIGHT + spread),
            pygame.SRCALPHA,
        )
        rect = pygame.Rect(0, 0, CARD_WIDTH, CARD_HEIGHT)
        pygame.draw.rect(
            surf,
            (0, 0, 0, alpha),
            rect.move(spread // 2, spread // 2),
            border_radius=CARD_RADIUS + 2,
        )
        return surf

    def invalidate_faces(self) -> None:
        """Clear cached card face surfaces after a palette change."""
        self._face_cache.clear()

    def invalidate_back(self) -> None:
        """Clear cached card back surface after a back design change."""
        self._back_surface = None

    def invalidate_background(self) -> None:
        """Clear cached table background surface after a table change."""
        self._bg_surface = None

    def draw_background(self, target: pygame.Surface) -> None:
        """Draw the active table background scaled to fit target."""
        size = target.get_size()
        if self._bg_surface is None or self._bg_size != size:
            self._bg_size = size
            bg_path = self.theme.background_path
            if bg_path is not None and bg_path.is_file():
                raw = pygame.image.load(str(bg_path)).convert()
                self._bg_surface = pygame.transform.smoothscale(raw, size)
            else:
                fallback = pygame.Surface(size)
                fallback.fill((22, 92, 52))
                self._bg_surface = fallback
        target.blit(self._bg_surface, (0, 0))

    def get_back_surface(self) -> pygame.Surface:
        """Return the rounded-corner card back surface."""
        if self._back_surface is not None:
            return self._back_surface

        card_size = (CARD_WIDTH, CARD_HEIGHT)
        back = pygame.Surface(card_size, pygame.SRCALPHA)
        back_path = self.theme.card_back_path

        if back_path is not None and back_path.is_file():
            raw = pygame.image.load(str(back_path)).convert_alpha()
            scaled = pygame.transform.smoothscale(raw, card_size)
            mask = pygame.Surface(card_size, pygame.SRCALPHA)
            pygame.draw.rect(
                mask,
                (255, 255, 255, 255),
                mask.get_rect(),
                border_radius=CARD_RADIUS,
            )
            scaled.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            back.blit(scaled, (0, 0))
        else:
            pygame.draw.rect(
                back,
                (28, 66, 138),
                back.get_rect(),
                border_radius=CARD_RADIUS,
            )

        pygame.draw.rect(
            back,
            (235, 235, 240, 175),
            back.get_rect(),
            width=2,
            border_radius=CARD_RADIUS,
        )
        self._back_surface = back
        return back

    def get_face_surface(self, card: Card) -> pygame.Surface:
        """Return the cached face-up surface for a specific suit and rank."""
        key = (card.suit, card.rank)
        cached = self._face_cache.get(key)
        if cached is not None:
            return cached

        palette = self.theme.palette
        surf = pygame.Surface((CARD_WIDTH, CARD_HEIGHT), pygame.SRCALPHA)
        rect = surf.get_rect()

        pygame.draw.rect(
            surf, palette.face_bg, rect, border_radius=CARD_RADIUS
        )
        pygame.draw.rect(
            surf, palette.border, rect, width=2, border_radius=CARD_RADIUS
        )
        pygame.draw.rect(
            surf,
            palette.inner_frame,
            rect.inflate(-10, -10),
            width=1,
            border_radius=max(CARD_RADIUS - 3, 2),
        )

        ink = (
            palette.red_suit
            if card.color == Color.RED
            else palette.black_suit
        )

        # Build top-left corner badge (rank + small suit) and mirror it 180 deg
        badge = self._build_corner_badge(card, ink)
        surf.blit(badge, (7, 4))
        flipped_badge = pygame.transform.rotate(badge, 180)
        surf.blit(
            flipped_badge,
            (
                CARD_WIDTH - flipped_badge.get_width() - 7,
                CARD_HEIGHT - flipped_badge.get_height() - 4,
            ),
        )

        # Center emblem
        self._draw_center_emblem(surf, card, ink)

        self._face_cache[key] = surf
        return surf

    def _build_corner_badge(
        self,
        card: Card,
        ink: tuple[int, int, int],
    ) -> pygame.Surface:
        """Render a compact horizontal rank + suit header index."""
        rank_surf = self._rank_font.render(card.rank.label, True, ink)
        suit_surf = self._corner_suit_font.render(card.suit.symbol, True, ink)
        gap = 3
        width = rank_surf.get_width() + gap + suit_surf.get_width()
        height = max(rank_surf.get_height(), suit_surf.get_height())
        badge = pygame.Surface((width, height), pygame.SRCALPHA)
        badge.blit(rank_surf, (0, (height - rank_surf.get_height()) // 2))
        badge.blit(
            suit_surf,
            (
                rank_surf.get_width() + gap,
                (height - suit_surf.get_height()) // 2 + 1,
            ),
        )
        return badge

    def _draw_center_emblem(
        self,
        surf: pygame.Surface,
        card: Card,
        ink: tuple[int, int, int],
    ) -> None:
        """Draw the central suit emblem or royal court medallion."""
        cx, cy = CARD_WIDTH // 2, CARD_HEIGHT // 2
        if card.rank in (Rank.JACK, Rank.QUEEN, Rank.KING):
            box = pygame.Rect(0, 0, 52, 68)
            box.center = (cx, cy)
            pygame.draw.rect(surf, ink, box, width=1, border_radius=6)
            letter = self._court_font.render(card.rank.label, True, ink)
            suit_sm = self._corner_suit_font.render(
                card.suit.symbol, True, ink
            )
            surf.blit(
                letter,
                (cx - letter.get_width() // 2, cy - letter.get_height() + 4),
            )
            surf.blit(suit_sm, (cx - suit_sm.get_width() // 2, cy + 4))
        else:
            emblem = self._center_suit_font.render(card.suit.symbol, True, ink)
            surf.blit(
                emblem,
                (
                    cx - emblem.get_width() // 2,
                    cy - emblem.get_height() // 2,
                ),
            )

    def draw_card(
        self,
        target: pygame.Surface,
        card: Card,
        pos: tuple[int, int],
        elevated: bool = False,
    ) -> None:
        """Draw a card (face-up or face-down) with drop shadow at pos."""
        x, y = pos
        if elevated:
            target.blit(self._elevated_shadow, (x + 4, y + 8))
        else:
            target.blit(self._shadow, (x + 2, y + 3))

        card_surf = (
            self.get_face_surface(card)
            if card.face_up
            else self.get_back_surface()
        )
        target.blit(card_surf, (x, y))

    def draw_empty_slot(
        self,
        target: pygame.Surface,
        pos: tuple[int, int],
        suit: Suit | None = None,
        is_stock: bool = False,
    ) -> None:
        """Draw a translucent empty pile outline with optional suit symbol."""
        key = suit if not is_stock else None
        slot = self._slot_cache.get(key) if not is_stock else None
        if slot is None:
            slot = pygame.Surface((CARD_WIDTH, CARD_HEIGHT), pygame.SRCALPHA)
            rect = slot.get_rect()
            pygame.draw.rect(
                slot,
                (0, 0, 0, 58),
                rect,
                border_radius=CARD_RADIUS,
            )
            pygame.draw.rect(
                slot,
                (255, 255, 255, 68),
                rect,
                width=2,
                border_radius=CARD_RADIUS,
            )
            symbol = "↻" if is_stock else (suit.symbol if suit else "")
            if symbol:
                glyph = self._slot_font.render(
                    symbol, True, (255, 255, 255, 95)
                )
                glyph.set_alpha(95)
                slot.blit(
                    glyph,
                    (
                        (CARD_WIDTH - glyph.get_width()) // 2,
                        (CARD_HEIGHT - glyph.get_height()) // 2,
                    ),
                )
            if not is_stock:
                self._slot_cache[key] = slot

        target.blit(slot, pos)

    @staticmethod
    def draw_highlight(
        target: pygame.Surface,
        rect: pygame.Rect,
        style: str = "hover",
    ) -> None:
        """Draw a glowing rounded highlight border around a card or stack."""
        color = HIGHLIGHT_COLORS.get(style, HIGHLIGHT_COLORS["hover"])
        glow = pygame.Surface(
            (rect.width + 8, rect.height + 8), pygame.SRCALPHA
        )
        pygame.draw.rect(
            glow,
            (*color, 90),
            glow.get_rect(),
            width=5,
            border_radius=CARD_RADIUS + 3,
        )
        target.blit(glow, (rect.x - 4, rect.y - 4))
        pygame.draw.rect(
            target,
            color,
            rect,
            width=2,
            border_radius=CARD_RADIUS,
        )
