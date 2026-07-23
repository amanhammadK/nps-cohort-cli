import { describe, it, expect } from "vitest";
import { processItem } from "../src/core.js";

describe("csat-predictor-workflow", () => {
  it("processItem returns result", async () => {
    const r = await processItem();
    expect(r).toBeDefined();
  });
});
