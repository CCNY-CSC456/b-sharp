// REQ-OPS-007: advance the dashboard's timers without a browser or speakers.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = readFileSync(path.join(__dirname, "../../src/command/alert-controls.js"), "utf8");

function dashboard(t) {
  t.mock.timers.enable({apis: ["setInterval"]});
  const nodes = new Map();
  function element(id) {
    if (!nodes.has(id)) nodes.set(id, Object.assign(new EventTarget(), {setAttribute() {}}));
    return nodes.get(id);
  }
  const document = Object.assign(new EventTarget(), {getElementById: element});
  element("alert-reminder").value = "5000";
  element("dashboard-refresh").value = "1000";
  const counts = {tones: 0, polls: 0};
  class AudioContext {
    state = "suspended";
    async resume() { this.state = "running"; }
    createOscillator() {
      return {frequency: {setValueAtTime() {}}, connect() {}, start() { counts.tones++; }, stop() {}};
    }
    createGain() {
      return {gain: {setValueAtTime() {}, linearRampToValueAtTime() {}}, connect() {}};
    }
  }
  const window = {AudioContext, setInterval, clearInterval};
  const setup = vm.runInNewContext(source + "\nsetupAlertControls", {document, window});
  const receive = setup(() => counts.polls++);
  return {
    counts, element, receive, tick: ms => t.mock.timers.tick(ms),
    async click(id) {
      element(id).dispatchEvent(new Event("click"));
      await new Promise(setImmediate);
    },
    select(id, ms) {
      element(id).value = String(ms);
      element(id).dispatchEvent(new Event("change"));
    },
  };
}

function conflict(id) {
  return {type: "conflict", aircraft_ids: ["A" + id], opened_message_id: id};
}
function snapshot(latest, active, recent = []) {
  return {latest_message_id: latest, active: active.map(conflict), recent: recent.map(conflict)};
}

test("one immediate tone per batch, one reminder for overlapping alerts, silence after the last clears", async t => {
  const ui = dashboard(t);
  await ui.click("sound-test");
  assert.equal(ui.counts.tones, 1);
  ui.receive(snapshot(0, []));
  ui.receive(snapshot(2, [1, 2]));
  assert.equal(ui.counts.tones, 2);
  ui.tick(4000);
  ui.receive(snapshot(3, [1, 2])); // A duplicate report changes the inbox cursor only.
  ui.receive(snapshot(4, [2], [1]));
  ui.tick(999);
  assert.equal(ui.counts.tones, 2);
  ui.tick(1);
  assert.equal(ui.counts.tones, 3);
  ui.receive(snapshot(5, [2, 5], [1]));
  assert.equal(ui.counts.tones, 4);
  ui.receive(snapshot(7, [], [5, 2, 1]));
  ui.tick(15000);
  assert.equal(ui.counts.tones, 4);
});

test("a conflict opened and cleared between paints is visible and sounds once, history stays silent", async t => {
  const ui = dashboard(t);
  await ui.click("sound-test");
  ui.receive(snapshot(4, [], [1]));
  assert.equal(ui.counts.tones, 1);
  ui.receive(snapshot(6, [], [5, 1]));
  assert.equal(ui.element("brief-alert").hidden, false);
  assert.match(ui.element("brief-alert").textContent, /reported and cleared.*A5/);
  assert.doesNotMatch(ui.element("brief-alert").textContent, /A1/);
  assert.equal(ui.counts.tones, 2);
  ui.receive(snapshot(6, [], [5, 1]));
  ui.tick(10000);
  assert.equal(ui.counts.tones, 2);
});

test("mute and outages silence reminders; recovery resumes only current alerts", async t => {
  const ui = dashboard(t);
  ui.receive(snapshot(1, [1]));
  ui.tick(5000);
  assert.equal(ui.counts.tones, 0); // Browser audio still locked.
  await ui.click("sound-test");
  assert.equal(ui.counts.tones, 1);
  await ui.click("sound-toggle");
  ui.receive(snapshot(2, [1, 2]));
  ui.tick(10000);
  assert.equal(ui.counts.tones, 1);
  await ui.click("sound-toggle");
  assert.equal(ui.counts.tones, 2);
  ui.receive(null);
  ui.tick(10000);
  assert.equal(ui.counts.tones, 2);
  ui.receive(snapshot(3, [2], [1]));
  assert.equal(ui.counts.tones, 3);
  ui.receive(null);
  ui.receive(snapshot(4, [], [2, 1]));
  ui.tick(10000);
  assert.equal(ui.counts.tones, 3);
});

test("refresh and reminder controls apply independently to a running dashboard", async t => {
  const ui = dashboard(t);
  await ui.click("sound-test");
  ui.receive(snapshot(1, [1]));
  ui.select("dashboard-refresh", 500);
  ui.select("alert-reminder", 2000);
  ui.tick(2000);
  assert.deepEqual(ui.counts, {tones: 3, polls: 4});
  ui.select("dashboard-refresh", 2000);
  ui.select("alert-reminder", 10000);
  ui.tick(10000);
  assert.deepEqual(ui.counts, {tones: 4, polls: 9});
});
