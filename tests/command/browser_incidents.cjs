// REQ-OPS-008: exercise the real dashboard script with controlled endpoint responses.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

async function run(page) {
  const html = fs.readFileSync(path.join(__dirname, "../../src/command/dashboard.html"), "utf8");
  const routes = {
    "/api/airport": {airport_id: "TEST", latitude: 40.6, longitude: -73.7, perimeter: 1000,
      number_of_runways: 1, assignment_source: "runway_assignments", runways: [{runway_id: 1, status: "Available"}]},
    "/api/aircraft": {aircraft: [
      {aircraft_id: "A1", latitude: 40.62, longitude: -73.72, status: "Landing", timestamp: "12:00", record_freshness: "recent"},
      {aircraft_id: "B2", latitude: 40.63, longitude: -73.73, status: "Landing", timestamp: "12:01", record_freshness: "recent"}],
      lifecycle_available: true, stale_after_seconds: 5},
    "/api/command-messages": [],
    "/api/alerts": {active: [], recent: [], opened_count: 0, ignored_alert_count: 0}
  };
  let offline = false;
  let holdRadar = false;
  let heldRoute;
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.route("http://command.test/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/") return route.fulfill({contentType: "text/html", body: html});
    if (url.pathname === "/command/alert-controls.js") return route.fulfill({
      contentType: "text/javascript", path: path.join(__dirname, "../../src/command/alert-controls.js")
    });
    if (url.pathname === "/api/aircraft") {
      if (holdRadar) { heldRoute = route; return; }
      if (offline) return route.fulfill({status: 503, body: "offline"});
    }
    return route.fulfill({json: routes[url.pathname]});
  });
  const refresh = () => page.evaluate(() => refreshDashboard());
  const status = page.locator("#incident-summary");
  await page.goto("http://command.test/");
  await page.waitForFunction(() => document.querySelector("#system-status-text").textContent === "DATA LINKS NORMAL");
  routes["/api/aircraft"].aircraft[0].record_freshness = "old";
  await refresh(); await refresh();
  assert.match(await status.innerText(), /A1/);
  assert.equal(await page.locator("#incident-list li").count(), 1);
  assert.equal(await page.locator(".record-warning").count(), 1);
  await page.locator("#message-input").fill("My existing draft");
  await page.locator("#incident-contact").click();
  assert.equal(await page.locator("#message-input").inputValue(), "My existing draft");

  holdRadar = true;
  await page.evaluate(() => { void refreshDashboard(); });
  await page.waitForFunction(() => feeds.find(f => f.id === "aircraft").pending !== null);
  routes["/api/command-messages"] = [{content: "Message while Radar waits", sender:"tower", recipient:"command"}];
  await page.waitForFunction(() => !feeds.find(f=>f.id==="messages").pending);
  await page.evaluate(() => { void refreshDashboard(); });
  await page.getByText("Message while Radar waits", {exact: true}).waitFor({timeout: 1800});
  assert.ok(heldRoute);
  holdRadar = false;
  offline = true;
  await heldRoute.fulfill({status:503, body:"offline"});
  await refresh();
  assert.match(await status.innerText(), /Radar positions unavailable/);
  assert.equal(await page.locator(".aircraft-record").count(), 2);
  assert.equal(await page.locator(".runway-card").count(), 1);
  await refresh();
  assert.equal(await page.locator("#incident-list li").count(), 2);

  offline = false;
  routes["/api/aircraft"].aircraft[0].record_freshness = "recent";
  await refresh();
  assert.equal(await page.locator("#incident-list li").count(), 0);
  assert.equal(await page.locator("#recovery-list li").count(), 2);

  offline = true;
  await page.reload();
  await page.waitForFunction(() => document.querySelector("#incident-summary").textContent.includes("Radar positions unavailable"));
  assert.equal(await page.locator(".aircraft-record").count(), 0);
  assert.match(await page.locator("#incident-list").innerText(), /No data received yet/);
  await page.setViewportSize({width:390, height:844});
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launch({headless:true, ...(process.env.BROWSER_EXECUTABLE ? {executablePath:process.env.BROWSER_EXECUTABLE} : {})});
  try { await run(await browser.newPage()); } finally { await browser.close(); }
  console.log("R3 dashboard checks passed.");
})().catch(error => { console.error(error); process.exitCode = 1; });
