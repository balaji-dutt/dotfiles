import assert from "node:assert/strict";
import { test } from "node:test";
import { sessionCreatePayload } from "./requests.mjs";

test("session creation inherits the configured model in both host generations", () => {
  const directory = "/sandbox/project";
  assert.deepEqual(sessionCreatePayload(1, directory), { title: "Synthetic DCP qualification" });
  assert.deepEqual(sessionCreatePayload(2, directory), {
    title: "Synthetic DCP qualification", agent: "build", location: { directory },
  });
  for (const generation of [1, 2]) assert.equal(Object.hasOwn(sessionCreatePayload(generation, directory), "model"), false);
  assert.throws(() => sessionCreatePayload(3, directory));
});
