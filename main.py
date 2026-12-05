"""Entry point for launching the Solitaire GUI application."""

from gui import SolitaireGUI


def main() -> None:
    """Create and run the interactive Solitaire window."""
    app = SolitaireGUI()
    app.run()


main()
