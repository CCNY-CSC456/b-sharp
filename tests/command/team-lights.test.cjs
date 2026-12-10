// REQ-OPS-008: the team lights describe the data Command can read.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const vm = require("node:vm");

const page = fs.readFileSync("src/command/dashboard.html", "utf8");
const code = page.slice(page.indexOf("const TOWER_QUIET_MS"), page.indexOf("let newestTowerMessage"));
const teamStates = vm.runInNewContext(code + "; teamStates;");
const healthy = {
  radarChecked: true, radarFailed: false, radarFresh: true,
  towerChecked: true, towerFailed: false, towerFresh: true,
  anyChecked: true, allFailed: false,
};
const words = (changes) => Object.values(teamStates({ ...healthy, ...changes })).map(([, word]) => word);

test("new data from everyone", () => {
  assert.deepEqual(words({}), ["receiving", "receiving", "online"]);
});

test("readable but nothing new is quiet, not down", () => {
  assert.deepEqual(words({ radarFresh: false, towerFresh: false }), ["quiet", "quiet", "online"]);
});

test("a feed that cannot be read turns that team red", () => {
  assert.deepEqual(words({ radarFailed: true }), ["can't read", "receiving", "online"]);
});

test("when nothing can be read, Command is unreachable", () => {
  assert.equal(words({ allFailed: true, radarFailed: true, towerFailed: true })[2], "can't reach");
});
