// Minesweeper game engine — DOM-free, so it can run in a browser or be unit
// tested in isolation. Mirrors the rules of the terminal version:
//   * mines are placed after the first click, so the opening cell and its
//     neighbours can never be a mine;
//   * left-click / open floods through zero-neighbour cells;
//   * chording opens the neighbours of a satisfied number.
//
// The board mutates its own `cells`; the UI layer re-reads state after each
// action. Every mutating method returns a short action string the UI can act
// on ("open", "flagged", "won", "lost", "noop", "done").

(function (global) {
  "use strict";

  function Board(rows, cols, mines, options) {
    options = options || {};
    this.rows = rows;
    this.cols = cols;
    // Never leave fewer than a 3x3 safe zone, and cap at the cell count.
    this.mines = Math.max(0, Math.min(mines, rows * cols - 9));
    this.rng = options.rng || Math.random;

    this.cells = [];
    for (var r = 0; r < rows; r++) {
      var row = [];
      for (var c = 0; c < cols; c++) {
        row.push({
          mine: false,
          revealed: false,
          flagged: false,
          wrong: false,
          adjacent: 0,
        });
      }
      this.cells.push(row);
    }

    this.minesPlaced = false;
    this.won = false;
    this.lost = false;
    this.flags = 0;
    this.revealed = 0;
    this.clicked = null; // the [r, c] of the mine that ended the game, if any
  }

  Board.prototype.neighbours = function (r, c) {
    var out = [];
    for (var dr = -1; dr <= 1; dr++) {
      for (var dc = -1; dc <= 1; dc++) {
        if (dr === 0 && dc === 0) continue;
        var nr = r + dr;
        var nc = c + dc;
        if (nr >= 0 && nr < this.rows && nc >= 0 && nc < this.cols) {
          out.push([nr, nc]);
        }
      }
    }
    return out;
  };

  // Lay mines everywhere except the 3x3 around the first click.
  Board.prototype.placeMines = function (safeR, safeC) {
    if (this.minesPlaced) return;
    var forbidden = {};
    forbidden[safeR * this.cols + safeC] = true;
    for (var i = 0; i < this.neighbours(safeR, safeC).length; i++) {
      var n = this.neighbours(safeR, safeC)[i];
      forbidden[n[0] * this.cols + n[1]] = true;
    }
    var candidates = [];
    for (var idx = 0; idx < this.rows * this.cols; idx++) {
      if (!forbidden[idx]) candidates.push(idx);
    }
    // Partial Fisher-Yates shuffle to choose `mines` distinct cells.
    var count = Math.min(this.mines, candidates.length);
    for (var k = 0; k < count; k++) {
      var j = k + Math.floor(this.rng() * (candidates.length - k));
      var tmp = candidates[k];
      candidates[k] = candidates[j];
      candidates[j] = tmp;
      var pick = candidates[k];
      this.cells[Math.floor(pick / this.cols)][pick % this.cols].mine = true;
    }
    this._computeAdjacency();
    this.minesPlaced = true;
  };

  Board.prototype._computeAdjacency = function () {
    for (var r = 0; r < this.rows; r++) {
      for (var c = 0; c < this.cols; c++) {
        var cell = this.cells[r][c];
        if (cell.mine) continue;
        var count = 0;
        var neigh = this.neighbours(r, c);
        for (var i = 0; i < neigh.length; i++) {
          if (this.cells[neigh[i][0]][neigh[i][1]].mine) count++;
        }
        cell.adjacent = count;
      }
    }
  };

  Board.prototype._flood = function (r, c) {
    var stack = [[r, c]];
    while (stack.length) {
      var top = stack.pop();
      var cr = top[0];
      var cc = top[1];
      var cur = this.cells[cr][cc];
      if (cur.revealed || cur.flagged) continue;
      cur.revealed = true;
      this.revealed++;
      if (cur.adjacent === 0) {
        var neigh = this.neighbours(cr, cc);
        for (var i = 0; i < neigh.length; i++) {
          var n = this.cells[neigh[i][0]][neigh[i][1]];
          if (!n.revealed && !n.flagged) stack.push([neigh[i][0], neigh[i][1]]);
        }
      }
    }
  };

  Board.prototype.open = function (r, c) {
    if (this.won || this.lost) return "done";
    var cell = this.cells[r][c];
    if (cell.flagged || cell.revealed) return "noop";
    if (!this.minesPlaced) this.placeMines(r, c);
    if (cell.mine) {
      cell.revealed = true;
      this.clicked = [r, c];
      this._revealAllMines();
      this.lost = true;
      return "lost";
    }
    this._flood(r, c);
    this._checkWin();
    return this.won ? "won" : "open";
  };

  Board.prototype.toggleFlag = function (r, c) {
    if (this.won || this.lost) return "done";
    var cell = this.cells[r][c];
    if (cell.revealed) return "noop";
    cell.flagged = !cell.flagged;
    this.flags += cell.flagged ? 1 : -1;
    return cell.flagged ? "flagged" : "unflagged";
  };

  // Open the unflagged neighbours of a revealed, satisfied number.
  Board.prototype.chord = function (r, c) {
    if (this.won || this.lost) return "done";
    var cell = this.cells[r][c];
    if (!cell.revealed || cell.adjacent === 0) return "noop";
    var neigh = this.neighbours(r, c);
    var flagged = 0;
    var clickedMine = null;
    for (var i = 0; i < neigh.length; i++) {
      var n = this.cells[neigh[i][0]][neigh[i][1]];
      if (n.flagged) flagged++;
      else if (!n.revealed && n.mine && !clickedMine) clickedMine = [neigh[i][0], neigh[i][1]];
    }
    if (flagged !== cell.adjacent) return "noop";
    for (var k = 0; k < neigh.length; k++) {
      var target = this.cells[neigh[k][0]][neigh[k][1]];
      if (!target.revealed && !target.flagged) this._flood(neigh[k][0], neigh[k][1]);
    }
    if (clickedMine) {
      this.clicked = clickedMine;
      this._revealAllMines();
      this.lost = true;
      return "lost";
    }
    this._checkWin();
    return this.won ? "won" : "open";
  };

  Board.prototype._revealAllMines = function () {
    for (var r = 0; r < this.rows; r++) {
      for (var c = 0; c < this.cols; c++) {
        var cell = this.cells[r][c];
        if (cell.mine) cell.revealed = true;
        else if (cell.flagged) cell.wrong = true;
      }
    }
  };

  Board.prototype._checkWin = function () {
    if (this.revealed === this.rows * this.cols - this.mines) {
      this.won = true;
      for (var r = 0; r < this.rows; r++) {
        for (var c = 0; c < this.cols; c++) {
          if (this.cells[r][c].mine) this.cells[r][c].flagged = true;
        }
      }
      this.flags = this.mines;
    }
  };

  Board.prototype.minesLeft = function () {
    return this.mines - this.flags;
  };

  // Expose for browser (<script src="game.js">) and Node-style testing.
  if (typeof module !== "undefined" && module.exports) {
    module.exports = { Board: Board };
  } else {
    global.MS = { Board: Board };
  }
})(typeof window !== "undefined" ? window : this);
