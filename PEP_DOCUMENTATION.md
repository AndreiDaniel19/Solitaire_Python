# PEP Documentation — Klondike Solitaire Architecture & Standards

```text
PEP: 0001
Title: Klondike Solitaire — Modular Architecture, Persistence, and PEP Standards
Author: Project Team
Status: Final
Type: Standards Track & Architectural Specification
Created: 2026-12-05
Updated: 2026-12-20
Python-Version: >=3.10
```

---

## Abstract

This document specifies the software architecture, module boundaries, JSON persistence format, and Python Enhancement Proposal (PEP) coding standards enforced across the **Klondike Solitaire** application. The system is designed around strict separation of concerns—keeping card models, rule validation, board state, scoring, and persistence completely decoupled from the `pygame-ce` rendering and animation layers—while maintaining 100% compliance with **PEP 8**, **PEP 257**, **PEP 484**, **PEP 585**, and **PEP 604**.

---

## Motivation

Desktop card games frequently suffer from tightly coupled GUI and rule logic, making move validation, undo/redo history, deadlock detection, and persistence brittle and difficult to test. By structuring development across six progressive phases with pure data models and headless-testable controllers, the codebase remains concise, readable, deterministic under seeded testing, and resilient against corrupted user data.

---

## Architectural Specification (Phases 1–6)

### 1. Domain Model & Deck Ordering (`card.py`, `deck.py`, `rules.py`)

- **Card Primitives (`card.py`)**:
  - `Color(Enum)` (`RED`, `BLACK`), `Suit(Enum)` (`HEARTS`, `DIAMONDS`, `CLUBS`, `SPADES`), and `Rank(IntEnum)` (`ACE = 1` through `KING = 13`).
  - `@dataclass class Card`: stores `suit`, `rank`, and `face_up`, exposing `.color`, `.flip()`, and compact string formatting (`[A♠]` vs `[##]`).
- **Deck & Deal Orders (`deck.py`)**:
  - `Deck` initializes all 52 unique cards and shuffles using an isolated `random.Random(seed)` instance so global RNG state is never mutated.
  - `DeckOrder(Enum)` provides three configurable deal modes:
    1. `RANDOM`: Standard pseudo-random shuffle (reproducible when a seed is supplied).
    2. `WINNABLE`: Selects from `WINNABLE_SEEDS`—24 natural shuffle seeds verified solvable across `Draw 1`, `Draw 2`, and `Draw 3`.
    3. `ORDERED`: Deterministic unshuffled deck ordered by rank and alternating suit color (`HEARTS`, `CLUBS`, `DIAMONDS`, `SPADES`).
- **Stateless Rules (`rules.py`)**:
  - Pure boolean predicates (`is_valid_tableau_sequence`, `can_move_to_foundation`, `can_move_to_tableau`, `can_draw_from_stock`) with zero side effects.

### 2. Logical Board, Move History & Endgame Engine (`board.py`)

- **State Representation**: `Board` maintains `stock`, `waste`, `foundations` (`dict[Suit, list[Card]]`), `tableau` (7 columns), `draw_count` (`1 | 2 | 3`), `deck_order`, and `recycle_count`.
- **Command History (`Undo` / `Redo`)**:
  - Every state-mutating action records an immutable `@dataclass(frozen=True) class MoveRecord` (`MoveKind`, `cards`, `source_col`, `target_col`, `source_suit`, `target_suit`, `flipped_source_top`) onto `undo_stack` and clears `redo_stack`.
  - `Board.undo()` and `Board.redo()` invert and reapply all seven atomic move categories in $O(k)$ time where $k$ is the moved sub-stack size.
- **Endgame & Productive Move Analysis**:
  - `is_won()`: returns `True` when all four foundations hold 13 cards.
  - `can_auto_complete()`: verifies all tableau cards are face-up and simulates completion to confirm no draw-parity blockage exists.
  - `find_productive_hint()` / `is_lost()`: detects true deadlocks while rejecting non-progressive move loops (e.g., king bouncing between empty columns or zero-gain foundation-to-tableau oscillations) and accounting for multi-draw stock/waste reachability parity.

### 3. Timer, Scoring & Session Engine (`scoring.py`)

- **`GameTimer`**: Lazy start on first committed move, automatic modal pause/resume, and a linear 10-minute victory multiplier decaying smoothly from `x11.00` to `x1.00`.
- **`ScoreTracker`**:
  - Awards standard Klondike points: Waste → Tableau (`+5`), → Foundation (`+10`), Reveal Hidden Tableau Card (`+5`), Foundation → Tableau (`-15`), Undo (`-5` plus exact delta reversal), and Stock Recycle (`-100` after `0` free in Draw 1; `-20` after `2`/`3` free recycles in Draw 2/3).
  - Prevents point-farming near zero via per-card `_reentry_caps` when pulling cards back from foundations.
- **`GameSession`**: Tracks `rounds_played`, `rounds_won`, `win_rate`, `current_streak`, `best_streak`, `best_score`, `best_time`, `total_score`, and `RoundSummary` history, supporting exact deal replay via `restart_round()`.

### 4. Rendering, Visual Feedback & 3D HUD (`theme.py`, `card_renderer.py`, `animation.py`, `bomba_ui.py`, `gui.py`)

- **Supersampled Card & HUD Pipeline**: Cards and 3D HUD plaques are rendered at `3x` supersampling and downsampled via smooth bilinear scaling with optical Gaussian drop shadows.
- **60 FPS Animation & Feedback System (`AnimationManager`)**:
  - `CardAnimation`: Cubic ease-out flights $e(t) = 1 - (1 - t)^3$ with optional parabolic arc lift $4 h t (1 - t)$.
  - `CardFlipAnimation`: 3D horizontal cosine foreshortening $|\cos(\pi t)|$ switching seamlessly from card back to card face at $t = 0.5$.
  - `ScorePopup` & `VictoryParticle`: Non-blocking floating point indicators (`+10`, `-15`) and celebratory victory particles that never block user input.
  - Drag drop-target highlights (`"target"` emerald outline and `"selected"` gold outline on best overlapping destination).
  - `speed_scale`: Dynamically scales flight and flip durations (`1.0` Normal, `0.48` Fast, `0.0` Instant/Off).

### 5. Settings & Atomic JSON Persistence (`persistence.py`)

- **Schema (`SAVE_FORMAT_VERSION = 1`)**:
  - `settings`: `GameSettings` (`draw_count`, `deck_order`, `animation_speed`, `auto_complete_prompt`, `drop_highlights`, `palette_index`, `background_index`, `back_index`).
  - `high_scores`: Top-10 `HighScoreEntry` records sorted by `(-score, elapsed, moves)`, persisted across session resets.
  - `saved_sessions` & `active_slot_id`: Multi-slot list of `SavedSessionSlot` snapshots allowing players to create multiple named session saves, load any chosen session, update an existing slot, or delete slots directly from the GUI.
  - `session`: Full multi-round `GameSession` statistics and round summaries for automatic resume.
  - `active_game`: Live piles (`stock`, `waste`, `foundations`, `tableau`), `undo_stack`, `redo_stack`, seen stock card pairs, `GameTimer`, and `ScoreTracker` state. On load, `MoveRecord.cards` and `_seen_stock_ids` are resolved against a unified `(Suit, Rank) -> Card` object pool so Python object identity (`id(card)`) remains consistent for animations and stock-cycle detection.
- **Crash-Safe Atomic Writes & Sanitization**:
  - Writes serialize to `solitaire_save.json.tmp` followed by atomic `os.replace()`, preventing half-written save corruption.
  - Deserialization clamps and validates every field, falling back gracefully to defaults if the file is missing or malformed.
  - Storage path injection (`SolitaireGUI(save_path=...)`) keeps unit tests 100% isolated from the player's personal save file.

---

## PEP Compliance Matrix

Every `.py` module in the repository is audited against the following Python Enhancement Proposals:

| PEP | Standard | Enforcement in Repository |
| :--- | :--- | :--- |
| **PEP 8** | Style Guide for Python Code | Strict **79-character maximum line length** (`0` violations across all 13 modules), 4-space indentation, no tabs or trailing whitespace, grouped imports (`stdlib` → `third-party` → `local`), `snake_case` functions/variables, `PascalCase` classes, `UPPER_SNAKE_CASE` constants. |
| **PEP 20** | The Zen of Python | Flat, explicit, single-responsibility modules; pure rule functions decoupled from UI state; standard-library JSON persistence without heavy ORM or framework dependencies. |
| **PEP 257** | Docstring Conventions | Imperative triple-quoted docstrings on **100% of modules, classes, and public/private methods**, keeping one-line summaries concise and clear. |
| **PEP 484** | Type Hints | Full parameter and return type annotations across **100% of functions and methods** in all 13 modules. |
| **PEP 585** | Built-in Generic Types | Modern built-in collection generics (`list[Card]`, `dict[Suit, list[Card]]`, `tuple[int, int]`, `set[int]`) used instead of legacy `typing.List` / `typing.Dict`. |
| **PEP 604** | Union Operator (`X \| Y`) | Clean `Card \| None` and `Suit \| int` union syntax used consistently across all modules. |

---

## Testing & Verification

The automated test suite (`test_solitaire.py`) contains **45 unit and integration tests** organized by development phase:

- `TestCard`, `TestDeck`, `TestRules`, `TestBoard` (Phase 1)
- `TestPhase2GUI` (Phase 2 — headless SDL rendering, hit-testing, theme discovery, animation easing)
- `TestPhase3MovesAndEndgame` (Phase 3 — move execution, auto-move priority, deadlock & loop rejection, auto-complete)
- `TestPhase4UndoRedo` (Phase 4 — undo/redo across all 7 move kinds, multi-draw parity reachability, fanned waste)
- `TestPhase5TimerAndScoring` (Phase 5 — timer lifecycle, Microsoft scoring & anti-exploit caps, multi-round sessions, 2-step themes & hint engine)
- `TestPhase6SettingsPersistenceAndPolish` (Phase 6 — `Random`/`Winnable`/`Ordered` deck modes, settings sanitization, corrupt save recovery, full mid-game save/load round-trip with undo, persistent high scores, 3D flips, floating score popups, and drag target highlights)
