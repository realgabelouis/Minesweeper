#!/usr/bin/env python3
"""
Minesweeper — a terminal-based classic.

Features
--------
* 10x10 board with 10 mines.
* Mines are placed *after* the first click, so the opening move (and its
  immediate neighbourhood) can never be a mine.
* Flagging with right-click style input, an auto-flag sweep on zero cells,
  and a flood reveal.
* A live score counter (timer, flags remaining, win streak, total wins).
* A persistent JSON leaderboard that ranks finished games by score
  (faster wins score higher).

Controls
--------
Type a command and press Enter:
    r c        reveal the cell in row r, column c   (1-indexed)
    f r c      toggle a flag on cell r,c
    n          new game
    l          show the leaderboard
    q          quit

Examples: ``5 5`` opens the centre, ``f 1 1`` flags the top-left cell.
"""

import json
import os
import sys
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
GRID = 10            # board is GRID x GRID
MINES = 10           # number of mines on the board

DATA_DIR = os.path.dirname(os.path.abspath(__file__))
LEADERBOARD_PATH = os.path.join(DATA_DIR, "leaderboard.json")

TOP_SCORES = 10      # how many entries the leaderboard keeps
TIME_BONUS_START = 1000.0   # base points for a win
TIME_PENALTY = 8.0          # points deducted per second elapsed
SCORE_FLOOR = 100           # minimum score you can earn for a win

# ANSI colour helpers (classic Minesweeper digit colours).
_NO_COLOR = not sys.stdout.isatty() or os.environ.get("NO_COLOR")


def _wrap(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if not _NO_COLOR else text


def color_number(n: int) -> str:
    """Return the digit n wrapped in its classic Minesweeper colour."""
    palette = {
        1: "34",  # blue
        2: "32",  # green
        3: "31",  # red
        4: "35",  # magenta
        5: "31",  # maroon-ish (red)
        6: "36",  # cyan
        7: "37",  # white
        8: "33",  # yellow
    }
    code = palette.get(n)
    return _wrap(str(n), code) if code else str(n)


# --------------------------------------------------------------------------- #
# Board model
# --------------------------------------------------------------------------- #
@dataclass
class Cell:
    mine: bool = False
    revealed: bool = False
    flagged: bool = False
    adjacent: int = 0


class Board:
    """A square Minesweeper board whose mines are placed lazily."""

    def __init__(self, size: int = GRID, mines: int = MINES) -> None:
        self.size = size
        self.mines = mines
        self.cells: List[List[Cell]] = [
            [Cell() for _ in range(size)] for _ in range(size)
        ]
        self.mines_placed = False
        self.won = False
        self.lost = False

    # -- mine placement ---------------------------------------------------- #
    def place_mines(self, safe_r: int, safe_c: int) -> None:
        """Place mines, keeping the clicked cell and its neighbours clear."""
        if self.mines_placed:
            return
        forbidden = set()
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                nr, nc = safe_r + dr, safe_c + dc
                if 0 <= nr < self.size and 0 <= nc < self.size:
                    forbidden.add((nr, nc))

        available = [
            (r, c)
            for r in range(self.size)
            for c in range(self.size)
            if (r, c) not in forbidden
        ]
        if self.mines > len(available):
            raise ValueError(
                f"cannot place {self.mines} mines: only {len(available)} "
                f"safe cells remain"
            )

        import random
        for r, c in random.sample(available, self.mines):
            self.cells[r][c].mine = True
        self._compute_adjacent()
        self.mines_placed = True

    def _compute_adjacent(self) -> None:
        for r in range(self.size):
            for c in range(self.size):
                if self.cells[r][c].mine:
                    continue
                count = 0
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        nr, nc = r + dr, c + dc
                        if (
                            0 <= nr < self.size
                            and 0 <= nc < self.size
                            and self.cells[nr][nc].mine
                        ):
                            count += 1
                self.cells[r][c].adjacent = count

    # -- neighbours -------------------------------------------------------- #
    def _neighbours(self, r: int, c: int) -> List[Tuple[int, int]]:
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                nr, nc = r + dr, c + dc
                if 0 <= nr < self.size and 0 <= nc < self.size:
                    yield nr, nc  # type: ignore[misc]

    # -- actions ----------------------------------------------------------- #
    def reveal(self, r: int, c: int) -> bool:
        """Reveal (r, c). Returns True if a mine was hit (game lost)."""
        cell = self.cells[r][c]
        if cell.revealed or cell.flagged:
            return False

        if cell.mine:
            self.lost = True
            for rr in range(self.size):
                for cc in range(self.size):
                    self.cells[rr][cc].revealed = True
            return True

        # Flood fill through zero-neighbour cells iteratively.
        stack = [(r, c)]
        while stack:
            cr, cc = stack.pop()
            cur = self.cells[cr][cc]
            if cur.revealed or cur.flagged:
                continue
            cur.revealed = True
            if cur.adjacent == 0:
                for nr, nc in self._neighbours(cr, cc):
                    ncell = self.cells[nr][nc]
                    if not ncell.revealed and not ncell.flagged:
                        stack.append((nr, nc))

        self._check_win()
        return False

    def toggle_flag(self, r: int, c: int) -> Optional[str]:
        """Toggle a flag. Returns a short status message."""
        cell = self.cells[r][c]
        if cell.revealed:
            return "Can't flag an open cell."
        cell.flagged = not cell.flagged
        state = "flagged" if cell.flagged else "unflagged"
        return f"Cell ({r + 1},{c + 1}) {state}."

    def _check_win(self) -> None:
        revealed = sum(
            1
            for row in self.cells
            for cell in row
            if cell.revealed and not cell.mine
        )
        if revealed == self.size * self.size - self.mines:
            self.won = True
            # Auto-flag the remaining mines so the board looks complete.
            for row in self.cells:
                for cell in row:
                    if cell.mine:
                        cell.flagged = True

    @property
    def flags_used(self) -> int:
        return sum(1 for row in self.cells for cell in row if cell.flagged)

    @property
    def mines_remaining(self) -> int:
        return self.mines - self.flags_used

    # -- rendering --------------------------------------------------------- #
    def render(self) -> str:
        pad = len(str(self.size))
        header = "    " + "  ".join(
            _wrap(str(i), "33") for i in range(1, self.size + 1)
        )
        lines = [header]
        for r in range(self.size):
            row_label = _wrap(str(r + 1).rjust(pad), "33")
            cells = []
            for c in range(self.size):
                cell = self.cells[r][c]
                if cell.flagged and not cell.revealed:
                    cells.append("⚑")
                elif not cell.revealed:
                    cells.append("▪")
                elif cell.mine:
                    symbol = "✹" if not self.lost else "✹"
                    cells.append(_wrap(symbol, "31" if self.lost else "37"))
                elif cell.adjacent == 0:
                    cells.append("·")
                else:
                    cells.append(color_number(cell.adjacent))
            lines.append(row_label + "  " + "  ".join(cells))
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Leaderboard persistence
# --------------------------------------------------------------------------- #
def load_data() -> Dict:
    default = {"entries": [], "total_games": 0, "total_wins": 0, "streak": 0}
    try:
        with open(LEADERBOARD_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        # Be forgiving about partially-migrated files.
        data.setdefault("entries", [])
        data.setdefault("total_games", 0)
        data.setdefault("total_wins", 0)
        data.setdefault("streak", 0)
        return data
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_data(data: Dict) -> None:
    with open(LEADERBOARD_PATH, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)


def record_result(data: Dict, won: bool, score: float, seconds: float,
                  name: str) -> Dict:
    data["total_games"] += 1
    if won:
        data["total_wins"] += 1
        data["streak"] += 1
        data["entries"].append(
            {
                "name": name,
                "score": round(score, 1),
                "seconds": round(seconds, 1),
                "date": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
        data["entries"].sort(key=lambda e: e["score"], reverse=True)
        data["entries"] = data["entries"][:TOP_SCORES]
    else:
        data["streak"] = 0
    save_data(data)
    return data


def render_leaderboard(data: Dict) -> str:
    lines = [_wrap("🏆  LEADERBOARD  (best scores)", "33")]
    if not data["entries"]:
        lines.append("  No games recorded yet — be the first!")
    else:
        lines.append(f"  {'#':>3}  {'Name':<12} {'Score':>8}  "
                     f"{'Time':>7}")
        for i, entry in enumerate(data["entries"], 1):
            marker = "  ◀ you" if entry.get("_you") else ""
            lines.append(
                f"  {i:>3}  {entry['name']:<12} "
                f"{entry['score']:>8.1f}  {entry['seconds']:>6.1f}s{marker}"
            )
    wins = data.get("total_wins", 0)
    games = data.get("total_games", 0)
    streak = data.get("streak", 0)
    lines.append("")
    lines.append(
        f"  Wins: {wins}   Games: {games}   "
        f"Win streak: {streak}"
    )
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Game loop
# --------------------------------------------------------------------------- #
class Game:
    """Runs a single interactive round on one terminal."""

    def __init__(self) -> None:
        self.board = Board()
        self.started = False
        self.start_time = 0.0
        self.moves = 0

    def _elapsed(self) -> float:
        if not self.started:
            return 0.0
        return time.time() - self.start_time

    def _open_cell(self, r: int, c: int) -> None:
        """Open a cell, handling first-move mine placement and timing."""
        if not self.started:
            self.board.place_mines(r, c)
            self.started = True
            self.start_time = time.time()
        self.moves += 1
        hit = self.board.reveal(r, c)
        if hit:
            self._elapsed_seconds = self._elapsed()

    def _show(self, message: str = "") -> None:
        board = self.board
        print()
        print(board.render())
        print()
        print(
            f"  ⏱ {self._elapsed():5.1f}s   ⚑ {board.mines_remaining:>2} left   "
            f"◔ moves {self.moves}"
        )
        if message:
            print("  " + message)
        print()

    def play(self) -> Tuple[bool, float, float]:
        """Play a round. Returns (won, score, seconds)."""
        self._show("New game! Open a cell (e.g. `5 5`). "
                   "Flag with `f 5 5`, quit with `q`.")
        while True:
            try:
                raw = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return False, 0.0, 0.0

            if not raw:
                continue

            parts = raw.split()
            cmd = parts[0].lower()

            if cmd in ("q", "quit", "exit"):
                return False, 0.0, 0.0
            if cmd in ("n", "new"):
                return self._restart()
            if cmd in ("l", "leaderboard"):
                print(render_leaderboard(load_data()))
                continue
            if cmd in ("h", "help", "?"):
                print(_HELP)
                continue

            coords = parts[1:] if cmd in ("f", "r", "reveal", "flag") else parts
            if len(coords) != 2:
                print("  Need two coordinates, e.g. `5 5` or `f 5 5`.")
                continue
            try:
                r = int(coords[0]) - 1
                c = int(coords[1]) - 1
            except ValueError:
                print("  Coordinates must be numbers between 1 and 10.")
                continue
            if not (0 <= r < self.board.size and 0 <= c < self.board.size):
                print(f"  Out of range (rows/cols 1–{self.board.size}).")
                continue

            if cmd in ("f", "flag"):
                msg = self.board.toggle_flag(r, c)
                self._show(msg or "")
                continue

            # Default: reveal.
            self._open_cell(r, c)
            if self.board.lost:
                return self._finish_loss()
            if self.board.won:
                return self._finish_win()
            self._show()

    def _restart(self) -> Tuple[bool, float, float]:
        # Signal "start a fresh board" back to the caller.
        return None, None, None  # type: ignore[return-value]

    def _finish_win(self) -> Tuple[bool, float, float]:
        seconds = self._elapsed()
        score = max(
            SCORE_FLOOR,
            TIME_BONUS_START - TIME_PENALTY * seconds,
        )
        self.board._check_win()  # ensure mines are flagged
        self._show(_wrap("🎉 You cleared the board!", "32"))
        return True, score, seconds

    def _finish_loss(self) -> Tuple[bool, float, float]:
        seconds = self._elapsed()
        self._show(_wrap("💥 Boom! You hit a mine.", "31"))
        return False, 0.0, seconds


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
_HELP = """
Commands
  r c   /  c c      open cell (row, column), 1-indexed
  f r c              toggle a flag on a cell
  n                 new game
  l                 show the leaderboard
  h / ?             this help
  q                 quit
"""

_BANNER = r"""
╔══════════════════════════════════════════╗
║            M I N E S W E E P E R          ║
║          10 × 10  ·  10 mines            ║
╚══════════════════════════════════════════╝
  The first cell you open is always safe."""


def main() -> int:
    # Optional reproducibility hook: MS_SEED=42 mineswep.py makes every run
    # use the same random sequence (handy for debugging a tricky layout).
    seed = os.environ.get("MS_SEED")
    if seed is not None:
        import random
        random.seed(int(seed))

    data = load_data()
    name = os.environ.get("USER", "Anonymous")
    print(_BANNER)
    print(render_leaderboard(data))

    while True:
        result = Game().play()
        # The play() loop returns None for "restart", handled inside via the
        # 'n' command; here we only land for terminal states.
        if result[0] is None:
            continue
        won, score, seconds = result
        if won:
            try:
                entered = input(
                    f"\n  Score {score:.1f} in {seconds:.1f}s. "
                    f"Save to leaderboard as "
                    f"[{name}]? (enter name or blank to skip) "
                ).strip()
            except (EOFError, KeyboardInterrupt):
                entered = ""
            saved_name = entered or name
            data = record_result(data, True, score, seconds, saved_name)
            # Mark this entry for the "◀ you" annotation on the next listing.
            for entry in data["entries"]:
                entry["_you"] = (
                    entry["name"] == saved_name
                    and abs(entry["score"] - round(score, 1)) < 1e-9
                )
            print(render_leaderboard(data))
        else:
            # A real loss (not a quit/restart) updates the streak.
            if result[0] is False and seconds > 0:
                data = record_result(data, False, 0.0, seconds, name)
                print(render_leaderboard(data))

        print()
        try:
            again = input(
                "  Play again? (enter=yes, n=no, l=leaderboard) "
            ).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n  Thanks for playing!")
            break
        if again in ("n", "no", "q", "quit"):
            print("  Thanks for playing!")
            break
        if again in ("l", "leaderboard"):
            print(render_leaderboard(data))
            continue
        # otherwise fall through to a new game

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n\n  Interrupted — thanks for playing!")
        raise SystemExit(0)
