# Klondike Solitaire — Royal Archives Edition

A production-grade Klondike Solitaire desktop game written in Python with `pygame-ce`, `Pillow`, and `numpy`. Designed with a clean, modular architecture that strictly separates game rules and board state from rendering, animations, and JSON session persistence.

---

## Features

- **Complete Klondike Rule Engine**: Full move legality validation across stock, waste, four foundations, and seven tableau columns, including smart deadlock detection and reachability analysis for multi-card draws.
- **Configurable Gameplay & Deck Orders**:
  - **Draw Count**: Choose `Draw 1`, `Draw 2`, or `Draw 3` with fanned waste display.
  - **Deck Deal Order**: Choose `Random` (standard shuffle), `Winnable` (curated deals mathematically verified solvable across Draw 1/2/3), or `Ordered` (deterministic unshuffled alternating-suit deck).
  - **Visual & Speed Controls**: Configurable `Animation Speed` (`Normal`, `Fast`, `Off`), `Auto-Complete Prompt` (`On`/`Off`), and `Drag Target Highlights` (`On`/`Off`).
- **Undo / Redo & Smart Hints**: Unlimited move rollback and reapply (including recovering from deadlocked states) plus a non-spoiler curved golden hint guide arrow.
- **Scoring, Chronometer & Multi-Round Sessions**: Microsoft Klondike point values, anti-farming caps, fast-victory multiplier (`x1.00` to `x11.00` within 10 minutes), and multi-round session tracking (`Win Rate`, `Win Streak`, `Best Score`, `Best Time`).
- **Persistent Multi-Session Manager & All-Time High Scores**: Automatic atomic JSON save on exit and win (`solitaire_save.json`), seamless mid-game resume on launch, an interactive **Saved Sessions Manager** (`[L]` or via `Settings` / `Stats`) to save multiple named sessions, choose any session to **Load**, **Update**, or **Delete**, plus a persistent Top-10 High Scores leaderboard.
- **3D Royal Archives Visuals & Animations**: Supersampled anti-aliased card faces (12 palettes including Large Print and Four-Color), 16 gaming tables, 16 embossed card backs, 60 FPS cubic ease-out card flights, 3D horizontal card flips, floating score popups (`+10`, `-15`), valid drop-target glow, and victory particles.

---

## Requirements & Installation

- **Python**: `3.10+`
- **Dependencies**: `pygame-ce>=2.5.8`, `Pillow>=10.0.0`, `numpy>=1.26.0`

```bash
pip install -r requirements.txt
python main.py
```

---

## Controls & Keyboard Shortcuts

| Input | Action |
| :--- | :--- |
| **Left Click** | Draw/recycle stock, or auto-move clicked card/stack to its highest-priority destination |
| **Drag & Drop** | Drag single cards or valid alternating tableau sub-stacks onto legal target piles |
| `N` | Open **New Deal** modal (select Draw Count & Deck Order) |
| `R` | **Restart** the current deal from move zero with the exact same card order |
| `H` | Trigger a visual **Hint** for the highest-priority productive move |
| `A` | Trigger **Auto-Complete** once all tableau cards are revealed |
| `O` | Open **Settings & Persistence** modal (gameplay options, Save New, Sessions) |
| `L` | Open **Saved Sessions Manager** (create named saves, Load, Update, or Delete sessions) |
| `T` | Open 2-step **Themes & Customization** gallery (Tables, Card Backs, Card Faces) |
| `S` | Open **Session & High Scores** summary modal |
| `F` / `B` / `G` | Quick-cycle Card **F**ace palette / Card **B**ack / Table Back**g**round |
| `F11` | Toggle **Fullscreen** / windowed mode |
| `Esc` | Close active modal, exit fullscreen, or quit (auto-saving current session) |

---

## Project Architecture

| Module | Responsibility |
| :--- | :--- |
| `main.py` | Application entry point wiring `SolitaireGUI` with `DEFAULT_SAVE_PATH` |
| `card.py` | Core `Color`, `Suit`, `Rank`, and `Card` data models (Phase 1) |
| `deck.py` | 52-card `Deck`, `DeckOrder` (`RANDOM`, `WINNABLE`, `ORDERED`), and verified `WINNABLE_SEEDS` (Phases 1 & 6) |
| `rules.py` | Pure, stateless Klondike move-validation functions (Phase 1) |
| `board.py` | `Board` piles, move execution, `MoveRecord` undo/redo stacks, productive hint search, auto-complete, and win/loss checks (Phases 1, 3, 4 & 6) |
| `scoring.py` | `GameTimer`, `ScoreTracker` (with anti-exploit foundation caps), and `GameSession` statistics (Phase 5) |
| `persistence.py` | `GameSettings`, `HighScoreEntry`, atomic JSON `PersistenceManager`, and live board/session serialization (Phase 6) |
| `animation.py` | 60 FPS `CardAnimation` flights, 3D `CardFlipAnimation`, `ScorePopup` deltas, and `VictoryParticle` effects (Phases 2 & 6) |
| `theme.py` | Display constants, 12 `CardPalette` definitions, and `ThemeManager` asset discovery (Phases 2 & 6) |
| `card_renderer.py` | 3x supersampled card face/back rendering, Gaussian drop shadows, 3D flip foreshortening, and highlights (Phases 2 & 6) |
| `bomba_ui.py` | Responsive 3D Royal Archives HUD chrome, chronometer, mahogany dock, and theme gallery (Phase 6) |
| `gui.py` | Main `SolitaireGUI` event loop, hit-testing, drag-and-drop, modals, and persistence hooks (Phases 2–6) |
| `test_solitaire.py` | 45 automated `unittest` cases covering Phases 1 through 6 (logic + headless GUI) |

---

## Running Tests & Documentation

Run the full automated unit test suite (executes GUI tests headlessly via SDL's `dummy` video driver):

```bash
python -m unittest test_solitaire.py -v
```

For full Python Enhancement Proposal (PEP) architecture and coding standards documentation (PEP 8, PEP 257, PEP 484), see [`PEP_DOCUMENTATION.md`](PEP_DOCUMENTATION.md).
