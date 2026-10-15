import assert from "node:assert/strict";
import { test } from "node:test";
import { Screen, mouse } from "./terminal.mjs";

test("visible screen applies cursor movement, erase and replacement", () => {
  const screen = new Screen(40, 10);
  screen.feed(Buffer.from("\x1b[3;4HContext\x1b[4;4HStats"));
  assert.equal(screen.locate("Context").x, 4); assert.equal(screen.locate("Stats").y, 4);
  screen.feed(Buffer.from("\x1b[2J\x1b[1;1HManual mode"));
  assert.throws(() => screen.locate("Context")); assert.equal(screen.locate("Manual mode").y, 1);
  screen.feed(Buffer.from("\r\x1b[2KViews")); assert.throws(() => screen.locate("Manual mode"));
  assert.equal(screen.locate("Views").x, 1);
});

test("fragmented UTF8 and terminal controls preserve visible switch coordinates", () => {
  const screen = new Screen(40, 10);
  const bytes = Buffer.from("\x1b[2;2HManual mode    ■\x1b]11;?\x1b\\");
  let replies = ""; for (const byte of bytes) replies += screen.feed(Buffer.from([byte]));
  assert.equal(screen.locate("Manual mode").x, 2); assert.ok(screen.text().includes("■"));
  assert.equal(replies, "\x1b]11;rgb:0000/0000/0000\x1b\\");
  assert.equal(screen.feed(Buffer.from("\x1b[?u")), "");
  assert.equal(screen.feed(Buffer.from("\x1b]10;?\x07")), "\x1b]10;rgb:ffff/ffff/ffff\x1b\\");
  assert.equal(screen.feed(Buffer.from("\x1b[6n")), "\x1b[2;18R");
  assert.equal(mouse(18, 2), "\x1b[<0;18;2M\x1b[<0;18;2m");
  assert.throws(() => mouse(0, 2));
});

test("panel descriptions distinguish actions from matching sidebar headings", () => {
  const screen = new Screen(160, 60);
  screen.feed(Buffer.from("\x1b[4;121HContext\x1b[24;58HContext       Token usage                open"));
  assert.equal(screen.locate("Context").y, 4);
  assert.equal(screen.locate("Token usage").y, 24);
  assert.ok(screen.locate("Token usage").x > 58);
});
