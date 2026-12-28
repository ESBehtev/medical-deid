import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const script = readFileSync("frontend/clipboard.js").toString("base64");
const bind = (await import("data:text/javascript;base64," + script)).default;

test("the latest paste wins and a rejection clears the last document", () => {
  let onpaste, pending;
  const events = [];
  const field = {
    addEventListener(_, fn) { onpaste = fn; },
    removeEventListener() {},
  };
  const dispose = bind({
    parentElement: {querySelector: s => s === "textarea" ? field : {}},
    setTriggerValue: (_, value) => events.push(value),
    data: {maxBytes: 512}
  });
  const paste = (text, files = []) => onpaste({
    clipboardData: {files, items: [], getData: () => text},
    preventDefault() {}
  });
  global.FileReader = class { readAsDataURL() { pending = this; } };
  paste("Рост 170\u00a0см");
  assert.equal(events.at(-1).content, "Рост 170\u00a0см");
  paste("", [{type: "image/png", size: 513}]);
  assert.deepEqual(events.at(-1), {error: true});
  paste("", [{type: "image/png", size: 123}]);
  paste("Текст");
  pending.result = "data:image/png;base64,QQ==";
  pending.onload();
  pending.onerror();
  assert.equal(events.length, 3);
  assert.equal(events.at(-1).content, "Текст");
  paste("", [{type: "image/jpeg", size: 124}]);
  pending.onerror();
  assert.deepEqual(events.at(-1), {error: true});
  dispose();
  delete global.FileReader;
});
