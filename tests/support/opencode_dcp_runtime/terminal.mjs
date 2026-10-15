import { StringDecoder } from "node:string_decoder";

export class Screen {
  constructor(width = 160, height = 60) {
    this.width = width; this.height = height; this.x = 0; this.y = 0;
    this.rows = Array.from({ length: height }, () => Array(width).fill(" "));
    this.decoder = new StringDecoder("utf8"); this.pending = ""; this.saved = [0, 0];
  }
  feed(bytes) {
    this.pending += this.decoder.write(Buffer.from(bytes));
    let replies = "";
    while (this.pending) {
      const text = this.pending;
      if (text.startsWith("\x1b[")) {
        const match = /^\x1b\[([\x20-\x3f]*)([\x40-\x7e])/.exec(text);
        if (!match) break;
        this.pending = text.slice(match[0].length);
        const [raw, final] = [match[1], match[2]];
        const parameters = raw.replace(/^[?>!]/, "").split(";").map((value) => Number(value) || 0);
        const amount = parameters[0] || 1;
        if (final === "H" || final === "f") { this.y = Math.max(0, Math.min(this.height - 1, amount - 1)); this.x = Math.max(0, Math.min(this.width - 1, (parameters[1] || 1) - 1)); }
        else if (final === "A") this.y = Math.max(0, this.y - amount);
        else if (final === "B") this.y = Math.min(this.height - 1, this.y + amount);
        else if (final === "C") this.x = Math.min(this.width - 1, this.x + amount);
        else if (final === "D") this.x = Math.max(0, this.x - amount);
        else if (final === "G") this.x = Math.min(this.width - 1, amount - 1);
        else if (final === "d") this.y = Math.min(this.height - 1, amount - 1);
        else if (final === "J") {
          if ([2, 3].includes(parameters[0])) for (const row of this.rows) row.fill(" ");
          else if (parameters[0] === 0) { this.rows[this.y].fill(" ", this.x); for (let row = this.y + 1; row < this.height; row++) this.rows[row].fill(" "); }
          else throw new Error("unsupported terminal erase mode");
        } else if (final === "K") {
          if (parameters[0] === 2) this.rows[this.y].fill(" ");
          else if (parameters[0] === 1) this.rows[this.y].fill(" ", 0, this.x + 1);
          else this.rows[this.y].fill(" ", this.x);
        } else if (final === "X") this.rows[this.y].fill(" ", this.x, Math.min(this.width, this.x + amount));
        else if (final === "s") this.saved = [this.x, this.y];
        else if (final === "u" && !raw.startsWith("?")) [this.x, this.y] = this.saved;
        else if (final === "n" && parameters[0] === 6) replies += `\x1b[${this.y + 1};${this.x + 1}R`;
        else if (final === "c") replies += raw.startsWith(">") ? "\x1b[>0;10;1c" : "\x1b[?1;2c";
        else if (final === "t" && parameters[0] === 18) replies += `\x1b[8;${this.height};${this.width}t`;
        else if (final === "t" && parameters[0] === 14) replies += `\x1b[4;${this.height * 16};${this.width * 8}t`;
        continue;
      }
      if (text.startsWith("\x1b]")) {
        const end = /\x07|\x1b\\/.exec(text.slice(2));
        if (!end) break;
        const control = text.slice(2, end.index + 2);
        if (control === "10;?" || control === "11;?") replies += `\x1b]${control.slice(0, 2)};rgb:${control === "10;?" ? "ffff/ffff/ffff" : "0000/0000/0000"}\x1b\\`;
        this.pending = text.slice(end.index + 2 + end[0].length); continue;
      }
      if (text.startsWith("\x1bP") || text.startsWith("\x1b_")) {
        const end = text.indexOf("\x1b\\", 2); if (end < 0) break;
        this.pending = text.slice(end + 2); continue;
      }
      if (text[0] === "\x1b") {
        if (text.length < 2) break;
        if (text[1] === "7") this.saved = [this.x, this.y];
        if (text[1] === "8") [this.x, this.y] = this.saved;
        this.pending = text.slice(2); continue;
      }
      const char = String.fromCodePoint(text.codePointAt(0)); this.pending = text.slice(char.length);
      if (char === "\r") this.x = 0;
      else if (char === "\n") { if (++this.y >= this.height) { this.rows.shift(); this.rows.push(Array(this.width).fill(" ")); this.y = this.height - 1; } }
      else if (char === "\b") this.x = Math.max(0, this.x - 1);
      else if (char === "\t") this.x = Math.min(this.width - 1, (Math.floor(this.x / 8) + 1) * 8);
      else if (char >= " " && char !== "\x7f") {
        if (/\p{Mark}/u.test(char)) continue;
        const wide = /\p{Extended_Pictographic}/u.test(char) || /[\u2e80-\u9fff\uff01-\uff60]/u.test(char);
        if (this.x >= this.width) { this.x = 0; this.y = Math.min(this.height - 1, this.y + 1); }
        this.rows[this.y][this.x++] = char;
        if (wide && this.x < this.width) this.rows[this.y][this.x++] = " ";
      }
    }
    if (this.pending.length > 65536) throw new Error("terminal control sequence exceeds limit");
    return replies;
  }
  text() { return this.rows.map((row) => row.join("")).join("\n"); }
  locate(label) {
    for (let row = 0; row < this.rows.length; row++) {
      const column = this.rows[row].join("").indexOf(label);
      if (column >= 0) return { x: column + 1, y: row + 1, line: this.rows[row].join("") };
    }
    throw new Error(`visible terminal label missing: ${label}`);
  }
}

export function mouse(x, y) {
  if (!Number.isInteger(x) || !Number.isInteger(y) || x < 1 || y < 1) throw new Error("invalid terminal coordinates");
  return `\x1b[<0;${x};${y}M\x1b[<0;${x};${y}m`;
}
