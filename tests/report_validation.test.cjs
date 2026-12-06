const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync("index.html", "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const context = vm.createContext({
  document: { getElementById: () => ({ addEventListener() {} }) },
  window: { location: { origin: "http://localhost" } },
  fetch: () => new Promise(() => {}),
});
vm.runInContext(script, context);

function sample() {
  return {
    decision: "HOLD",
    market_regime: "MIXED",
    market_score: 0.5,
    average_confidence: 0.7,
    consensus_strength: 80,
    agents: [{ agent: "macro", signal: "neutral", score: 0.5, confidence: 0.7 }],
  };
}

test("accepts wrapped and legacy report objects", () => {
  const report = sample();
  assert.equal(context.validateReport({ report }), report);
  assert.equal(context.validateReport(report), report);
});

test("rejects a missing agent field with its path", () => {
  const report = sample();
  delete report.agents[0].confidence;
  assert.throws(() => context.validateReport({ report }), /report\.agents\[0\]\.confidence/);
});

test("rejects null scores, invalid signals and empty agent lists", () => {
  const report = sample();
  assert.throws(() => context.validateReport({ ...report, market_score: null }), /market_score/);
  assert.throws(() => context.validateReport({ ...report, agents: [] }), /agents/);
  report.agents[0].signal = "invalid";
  assert.throws(() => context.validateReport(report), /signal/);
});
