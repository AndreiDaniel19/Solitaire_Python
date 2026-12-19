"""Display constants, organized 3D asset discovery, and 12 card face styles."""

from dataclasses import dataclass
from pathlib import Path

WINDOW_WIDTH = 1360
WINDOW_HEIGHT = 696
MIN_WINDOW_WIDTH = 1000
MIN_WINDOW_HEIGHT = 540
FPS = 60

CARD_WIDTH = 78
CARD_HEIGHT = 110
CARD_RADIUS = 8

MIN_COL_GAP = 10
MAX_COL_GAP = 42
COL_GAP = 24
GRID_WIDTH = 7 * CARD_WIDTH + 6 * COL_GAP
LEFT_MARGIN = (WINDOW_WIDTH - GRID_WIDTH) // 2
TOP_MARGIN = 142
ROW_GAP = 14
TABLEAU_TOP = TOP_MARGIN + CARD_HEIGHT + ROW_GAP

FACE_DOWN_OFFSET = 12
MIN_FACE_DOWN_OFFSET = 6
FACE_UP_OFFSET = 23

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
TABLES_DIR = ASSETS_DIR / "tables"
CARD_BACKS_DIR = ASSETS_DIR / "card_backs"

RGBColor = tuple[int, int, int]


@dataclass(frozen=True)
class CardPalette:
    """3D-shaded playing card face palette, suit inks, and frame ornament."""

    name: str
    face_top: RGBColor
    face_bottom: RGBColor
    border: RGBColor
    inner_frame: RGBColor
    red_suit: RGBColor
    black_suit: RGBColor
    accent: RGBColor = (196, 156, 76)
    diamond_suit: RGBColor | None = None
    club_suit: RGBColor | None = None
    ornament: str = "classic"
    large_print: bool = False


CARD_PALETTES: list[CardPalette] = [
    CardPalette(
        name="Classic Ivory",
        face_top=(254, 251, 244),
        face_bottom=(236, 228, 210),
        border=(188, 162, 108),
        inner_frame=(218, 204, 172),
        red_suit=(192, 32, 44),
        black_suit=(24, 28, 36),
        accent=(196, 156, 76),
        ornament="classic",
    ),
    CardPalette(
        name="Vintage Gold",
        face_top=(246, 234, 202),
        face_bottom=(214, 190, 142),
        border=(168, 130, 68),
        inner_frame=(190, 162, 106),
        red_suit=(164, 28, 36),
        black_suit=(38, 28, 20),
        accent=(176, 132, 58),
        ornament="royal",
    ),
    CardPalette(
        name="Crisp Porcelain",
        face_top=(255, 255, 255),
        face_bottom=(232, 238, 246),
        border=(158, 172, 192),
        inner_frame=(210, 220, 232),
        red_suit=(214, 34, 62),
        black_suit=(18, 34, 66),
        accent=(138, 156, 182),
        ornament="clean",
    ),
    CardPalette(
        name="Obsidian Midnight",
        face_top=(32, 38, 48),
        face_bottom=(16, 20, 28),
        border=(208, 172, 94),
        inner_frame=(96, 82, 52),
        red_suit=(255, 98, 104),
        black_suit=(242, 236, 220),
        accent=(224, 184, 98),
        ornament="royal",
    ),
    CardPalette(
        name="Royal Emerald",
        face_top=(22, 58, 50),
        face_bottom=(11, 32, 28),
        border=(214, 178, 96),
        inner_frame=(78, 112, 96),
        red_suit=(255, 114, 114),
        black_suit=(246, 234, 192),
        accent=(226, 188, 102),
        ornament="royal",
    ),
    CardPalette(
        name="Large Print",
        face_top=(255, 254, 248),
        face_bottom=(238, 232, 218),
        border=(192, 160, 96),
        inner_frame=(216, 206, 184),
        red_suit=(208, 24, 40),
        black_suit=(14, 20, 30),
        accent=(192, 154, 78),
        ornament="clean",
        large_print=True,
    ),
    CardPalette(
        name="Imperial Crimson",
        face_top=(68, 20, 30),
        face_bottom=(38, 10, 17),
        border=(222, 180, 98),
        inner_frame=(128, 72, 68),
        red_suit=(255, 156, 138),
        black_suit=(248, 238, 214),
        accent=(232, 190, 104),
        ornament="royal",
    ),
    CardPalette(
        name="Sapphire Astral",
        face_top=(22, 42, 78),
        face_bottom=(12, 24, 48),
        border=(198, 212, 236),
        inner_frame=(78, 106, 152),
        red_suit=(255, 112, 126),
        black_suit=(236, 244, 255),
        accent=(188, 208, 242),
        ornament="deco",
    ),
    CardPalette(
        name="Rose Quartz",
        face_top=(254, 242, 245),
        face_bottom=(236, 214, 222),
        border=(188, 132, 140),
        inner_frame=(216, 182, 190),
        red_suit=(176, 24, 68),
        black_suit=(46, 24, 40),
        accent=(188, 126, 136),
        ornament="royal",
    ),
    CardPalette(
        name="Steampunk Bronze",
        face_top=(238, 218, 186),
        face_bottom=(198, 168, 126),
        border=(128, 86, 44),
        inner_frame=(164, 124, 76),
        red_suit=(168, 36, 22),
        black_suit=(36, 24, 16),
        accent=(142, 96, 46),
        ornament="deco",
    ),
    CardPalette(
        name="Four-Color Pro",
        face_top=(254, 253, 249),
        face_bottom=(236, 236, 228),
        border=(172, 164, 142),
        inner_frame=(212, 208, 194),
        red_suit=(206, 28, 44),
        black_suit=(20, 24, 32),
        accent=(184, 152, 82),
        diamond_suit=(18, 102, 214),
        club_suit=(20, 138, 66),
        ornament="classic",
    ),
    CardPalette(
        name="Four-Color Dark",
        face_top=(28, 32, 40),
        face_bottom=(16, 18, 24),
        border=(210, 174, 96),
        inner_frame=(84, 88, 98),
        red_suit=(255, 96, 106),
        black_suit=(244, 242, 234),
        accent=(218, 180, 98),
        diamond_suit=(86, 182, 255),
        club_suit=(82, 222, 136),
        ornament="deco",
    ),
]


def format_asset_name(path: Path | None, fallback: str = "Default") -> str:
    """Convert numbered stem like '01_royal_teal' into 'Royal Teal'."""
    if path is None:
        return fallback
    parts = path.stem.split("_")
    if parts and parts[0].isdigit():
        parts = parts[1:]
    return " ".join(parts).title() if parts else fallback


class ThemeManager:
    """Discovers organized 3D tables, embossed card backs, and 6 card faces."""

    def __init__(self) -> None:
        self.palettes: list[CardPalette] = list(CARD_PALETTES)
        self.backgrounds: list[Path] = self._discover_pngs(TABLES_DIR)
        self.card_backs: list[Path] = self._discover_pngs(CARD_BACKS_DIR)

        self.palette_index: int = 0
        self.background_index: int = 0
        self.back_index: int = 0

    @staticmethod
    def _discover_pngs(directory: Path) -> list[Path]:
        """Return sorted PNG file paths inside directory if it exists."""
        if not directory.is_dir():
            return []
        return sorted(directory.glob("*.png"))

    def reload_assets(self) -> None:
        """Refresh discovered table and card-back PNG lists from disk."""
        self.backgrounds = self._discover_pngs(TABLES_DIR)
        self.card_backs = self._discover_pngs(CARD_BACKS_DIR)
        if self.backgrounds:
            self.background_index %= len(self.backgrounds)
        else:
            self.background_index = 0
        if self.card_backs:
            self.back_index %= len(self.card_backs)
        else:
            self.back_index = 0

    @property
    def palette(self) -> CardPalette:
        """Return the active 3D-shaded card face palette."""
        return self.palettes[self.palette_index]

    @property
    def card_back_path(self) -> Path | None:
        """Return the currently selected 3D Royal card back PNG path."""
        if not self.card_backs:
            return None
        return self.card_backs[self.back_index]

    @property
    def background_path(self) -> Path | None:
        """Return the currently selected 3D Royal table PNG path."""
        if not self.backgrounds:
            return None
        return self.backgrounds[self.background_index]

    @property
    def card_back_label(self) -> str:
        """Return human-readable label for the active card back."""
        return format_asset_name(self.card_back_path, "Royal Filigree")

    @property
    def background_label(self) -> str:
        """Return human-readable label for the active 3D gaming table."""
        return format_asset_name(self.background_path, "Royal Teal")

    def table_label_at(self, index: int) -> str:
        """Return human-readable label for 3D table at index."""
        if 0 <= index < len(self.backgrounds):
            return format_asset_name(self.backgrounds[index])
        return "Table"

    def back_label_at(self, index: int) -> str:
        """Return human-readable label for card back at index."""
        if 0 <= index < len(self.card_backs):
            return format_asset_name(self.card_backs[index])
        return "Card Back"

    def next_palette(self) -> None:
        """Cycle to the next card face style."""
        self.palette_index = (self.palette_index + 1) % len(self.palettes)

    def next_card_back(self) -> None:
        """Cycle to the next 3D embossed card back."""
        if self.card_backs:
            self.back_index = (self.back_index + 1) % len(self.card_backs)

    def next_background(self) -> None:
        """Cycle to the next 3D perspective gaming table."""
        if self.backgrounds:
            self.background_index = (self.background_index + 1) % len(
                self.backgrounds
            )

    def select_palette_index(self, index: int) -> bool:
        """Select card face style by index; return True if changed."""
        if 0 <= index < len(self.palettes) and index != self.palette_index:
            self.palette_index = index
            return True
        return False

    def select_card_back_index(self, index: int) -> bool:
        """Select card back by index; return True if changed."""
        if 0 <= index < len(self.card_backs) and index != self.back_index:
            self.back_index = index
            return True
        return False

    def select_background_index(self, index: int) -> bool:
        """Select 3D table background by index; return True if changed."""
        if (
            0 <= index < len(self.backgrounds)
            and index != self.background_index
        ):
            self.background_index = index
            return True
        return False
