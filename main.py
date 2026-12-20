"""Entry point for launching the Solitaire GUI application."""

from gui import SolitaireGUI
from persistence import DEFAULT_SAVE_PATH


def main() -> None:
    """Create and run the interactive Solitaire window with persistence."""
    app = SolitaireGUI(save_path=DEFAULT_SAVE_PATH)
    app.run()


if __name__ == "__main__":
    main()
