import { available } from "./gate.mjs";

export default {
  id: "review-loop-v2",
  async setup(ctx) {
    if (!available(ctx)) return;
    const { setup } = await import("./coordinator.mjs");
    return setup(ctx);
  },
};
