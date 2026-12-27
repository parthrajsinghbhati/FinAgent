import assert from "node:assert/strict";
import test from "node:test";
import { calculateRisk, calculateScenario } from "../lib/research-calculators.ts";

const baseline = { cashFlow: 100, growth: 0, terminalGrowth: 0, discount: 10 };

test("calculates firm and equity scenarios and rejects invalid assumptions", () => {
  const firm = calculateScenario({ ...baseline, cash: 50, debt: 100, shares: 10 });
  assert.ok(Math.abs(firm.presentValue - 1_000) < 1e-8);
  assert.ok(Math.abs(firm.perShare - 95) < 1e-8);
  assert.equal(calculateScenario({ ...baseline, equityCashFlow: true }).equity, firm.presentValue);
  assert.throws(() => calculateScenario({ ...baseline, terminalGrowth: 10 }), /above terminal/);
  assert.throws(() => calculateScenario({ ...baseline, cashFlow: -100 }), /positive annual/);
});

test("beta uses matching return intervals and a varying benchmark", () => {
  const points = Array.from({ length: 25 }, (_, index) => ({
    date: `2025-01-${String(index + 1).padStart(2, "0")}`, price: 90 + index + (index % 2),
  }));
  const result = calculateRisk(points, points);
  assert.equal(result.beta, 1);
  assert.equal(result.paired, 24);
  assert.ok(result.volatility > 0);
  assert.equal(calculateRisk(points, points.map((point) => ({ ...point, price: 100 }))).beta, null);
  const sparse = calculateRisk(points, points.filter((_, index) => index % 2 === 0));
  assert.equal(sparse.paired, 0);
  assert.equal(sparse.beta, null);
});
