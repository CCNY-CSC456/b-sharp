// REQ-OPS-006: the coordinates read from the map match where aircraft are drawn.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const vm = require("node:vm");

const page = fs.readFileSync("src/command/dashboard.html", "utf8");
const code = page.slice(page.indexOf("function projectAircraft"), page.indexOf("function altitudeLabel"));
const map = vm.runInNewContext(code + "; ({ projectAircraft, pointToCoordinates });");
const airport = { latitude: 40.6413, longitude: -73.7781 };

test("pointing at a plane reads back its coordinates", () => {
  const plane = { latitude: 40.95, longitude: -74.1 };
  const { x, y } = map.projectAircraft(plane, airport, 100000);
  const point = map.pointToCoordinates(x, y, airport, 100000);
  assert.ok(Math.abs(point.latitude - plane.latitude) < 1e-9);
  assert.ok(Math.abs(point.longitude - plane.longitude) < 1e-9);
});

test("the right edge of the map is 100 km due east", () => {
  const point = map.pointToCoordinates(100, 50, airport, 100000);
  assert.equal(Math.round(point.km), 100);
  assert.equal(Math.round(point.bearing), 90);
});
