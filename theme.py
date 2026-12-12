"""Visual layout constants, card face palettes, and asset theme management."""

from dataclasses import dataclass
from pathlib import Path

WINDOW_WIDTH = 1380
WINDOW_HEIGHT = 780
MIN_WINDOW_WIDTH = 1100
MIN_WINDOW_HEIGHT = 660
FPS = 60

CARD_WIDTH = 106
CARD_HEIGHT = 148
CARD_RADIUS = 10

MIN_COL_GAP = 20
MAX_COL_GAP = 128
COL_GAP = 58
GRID_WIDTH = 7 * CARD_WIDTH + 6 * COL_GAP
LEFT_MARGIN = (WINDOW_WIDTH - GRID_WIDTH) // 2
TOP_MARGIN = 95
ROW_GAP = 33
TABLEAU_TOP = TOP_MARGIN + CARD_HEIGHT + ROW_GAP

FACE_DOWN_OFFSET = 16
MIN_FACE_DOWN_OFFSET = 9
FACE_UP_OFFSET = 32

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
CARD_BACKS_DIR = ASSETS_DIR / "card_backs"
BACKGROUNDS_DIR = ASSETS_DIR / "backgrounds"

RGBColor = tuple[int, int, int]


@dataclass(frozen=True)
class CardPalette:
    """Color palette defining a light or dark playing card face style."""

    name: str
    face_bg: RGBColor
    border: RGBColor
    inner_frame: RGBColor
    red_suit: RGBColor
    black_suit: RGBColor


CARD_PALETTES: list[CardPalette] = [
    CardPalette(
        name="Classic Ivory",
        face_bg=(252, 249, 242),
        border=(185, 178, 166),
        inner_frame=(228, 222, 210),
        red_suit=(204, 34, 48),
        black_suit=(28, 30, 36),
    ),
    CardPalette(
        name="Obsidian Dark",
        face_bg=(28, 30, 36),
        border=(86, 92, 108),
        inner_frame=(52, 56, 68),
        red_suit=(255, 86, 96),
        black_suit=(242, 245, 250),
    ),
    CardPalette(
        name="Crisp Porcelain",
        face_bg=(255, 255, 255),
        border=(172, 182, 198),
        inner_frame=(222, 228, 238),
        red_suit=(218, 42, 68),
        black_suit=(20, 38, 72),
    ),
    CardPalette(
        name="Midnight Gold",
        face_bg=(22, 24, 29),
        border=(136, 114, 68),
        inner_frame=(68, 58, 38),
        red_suit=(244, 194, 78),
        black_suit=(242, 240, 234),
    ),
]


class ThemeManager:
    """Discovers bundled PNG assets and tracks active visual selections."""

    def __init__(self) -> None:
        self.palettes: list[CardPalette] = list(CARD_PALETTES)
        self.card_backs: list[Path] = self._discover_pngs(CARD_BACKS_DIR)
        self.backgrounds: list[Path] = self._discover_pngs(BACKGROUNDS_DIR)

        self.palette_index: int = 0
        self.back_index: int = self._find_stem_index(
            self.card_backs, "classic_blue"
        )
        self.background_index: int = self._find_stem_index(
            self.backgrounds, "casino_emerald_felt"
        )

    @staticmethod
    def _find_stem_index(paths: list[Path], preferred_stem: str) -> int:
        """Return index of preferred_stem in paths, or 0 if not found."""
        for index, path in enumerate(paths):
            if path.stem == preferred_stem:
                return index
        return 0

    @staticmethod
    def _discover_pngs(directory: Path) -> list[Path]:
        """Return sorted PNG file paths inside directory if it exists."""
        if not directory.is_dir():
            return []
        return sorted(directory.glob("*.png"))

    @property
    def palette(self) -> CardPalette:
        """Return the currently selected card face palette."""
        return self.palettes[self.palette_index]

    @property
    def card_back_path(self) -> Path | None:
        """Return the currently selected card back PNG path, if available."""
        if not self.card_backs:
            return None
        return self.card_backs[self.back_index]

    @property
    def background_path(self) -> Path | None:
        """Return the currently selected table background PNG path."""
        if not self.backgrounds:
            return None
        return self.backgrounds[self.background_index]

    @property
    def card_back_label(self) -> str:
        """Return a human-readable name for the active card back."""
        path = self.card_back_path
        if path is None:
            return "Default"
        return path.stem.replace("_", " ").title()

    @property
    def background_label(self) -> str:
        """Return a human-readable name for the active table background."""
        path = self.background_path
        if path is None:
            return "Classic Green"
        return path.stem.replace("_", " ").title()

    def next_palette(self) -> None:
        """Cycle to the next card face color palette."""
        self.palette_index = (self.palette_index + 1) % len(self.palettes)

    def next_card_back(self) -> None:
        """Cycle to the next bundled card back image."""
        if self.card_backs:
            self.back_index = (self.back_index + 1) % len(self.card_backs)

    def next_background(self) -> None:
        """Cycle to the next bundled table background image."""
        if self.backgrounds:
            count = len(self.backgrounds)
            self.background_index = (self.background_index + 1) % count
