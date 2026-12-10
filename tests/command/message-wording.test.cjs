// REQ-OPS-002: Tower's data messages read as plain sentences.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const vm = require("node:vm");

const page = fs.readFileSync("src/command/dashboard.html", "utf8");
const code = page.slice(page.indexOf("const CONFLICT_WORDS"), page.indexOf("let lastMessages"));
const describeMessage = vm.runInNewContext(code + "; describeMessage;");
const say = (data) => describeMessage(JSON.stringify(data));

test("a conflict is urgent and readable", () => {
  const message = say({ type: "CONFLICT", aircraft_id: "JB404", reason: "Low on Gas", timestamp: "2026-12-10T15:01:22" });
  assert.equal(message.title, "JB404 is low on fuel");
  assert.equal(message.tone, "urgent");
  assert.equal(message.time, "15:01");
});

test("no free runway shows as waiting", () => {
  assert.equal(say({ type: "NO_RUNWAY", aircraft_id: "UA303" }).tone, "warn");
});

test("a cleared runway assignment is all good", () => {
  const message = say({ type: "RUNWAY_STATUS", runway_id: 1, aircraft_id: "AA101", phase: "LANDING_ASSIGNED" });
  assert.equal(message.title, "RWY 01: AA101 cleared to land");
  assert.equal(message.tone, "good");
});

test("position updates are routine", () => {
  assert.equal(say({ type: "AIRCRAFT_POSITION", aircraft_id: "AA101" }).routine, true);
});

test("typed notes and unknown messages are shown as sent", () => {
  assert.equal(describeMessage("Hold AA101 please").title, "Hold AA101 please");
  assert.equal(say({ type: "SOMETHING_NEW" }).title, '{"type":"SOMETHING_NEW"}');
});
