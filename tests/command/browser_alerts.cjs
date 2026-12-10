// REQ-OPS-007: browser behavior against controlled Tower snapshots; no live DB writes.
const {chromium} = require('playwright');
const fs = require('fs');
const path = require('path');
const os = require('os');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({headless:true, ...(process.env.BROWSER_EXECUTABLE ? {executablePath:process.env.BROWSER_EXECUTABLE} : {})});
  const page = await browser.newPage({viewport:{width:1440,height:1100}});
  const errors=[]; page.on('pageerror', e=>errors.push(e.message));
  const html=fs.readFileSync(path.join(__dirname,'../../src/command/dashboard.html'),'utf8');
  let state={active:[],recent:[],opened_count:0,latest_message_id:0,ignored_alert_count:0};
  let failed=false;
  const airport={airport_id:'DEMO-001',latitude:40.6413,longitude:-73.7781,perimeter:21000,number_of_runways:10,assignment_source:'runway_assignments',observed_at:'2026-11-19T10:00:00Z',runways:Array.from({length:10},(_,i)=>({runway_id:i+1,status:'Available',timestamp:'2026-11-19T10:00:00',aircraft_id:null}))};
  const aircraft={aircraft:[{aircraft_id:'A1',latitude:40.70,longitude:-73.80,altitude:2000,status:'Landing',timestamp:'2026-11-19T10:00:00'},{aircraft_id:'B2',latitude:40.75,longitude:-73.82,altitude:2500,status:'Landing',timestamp:'2026-11-19T10:00:00'}],invalid_coordinate_count:0,departed_count:0,lifecycle_available:true};
  await page.route('http://command.test/**', async route=>{
    const url=new URL(route.request().url());
    if(url.pathname==='/') return route.fulfill({contentType:'text/html',body:html});
    if(url.pathname==='/command/alert-controls.js') return route.fulfill({
      contentType:'text/javascript', path:path.join(__dirname,'../../src/command/alert-controls.js')});
    if(url.pathname==='/api/alerts' && failed) return route.fulfill({status:503,body:'unavailable'});
    const body=({'/api/airport':airport,'/api/aircraft':aircraft,'/api/command-messages':[],'/api/alerts':state})[url.pathname] || {};
    return route.fulfill({contentType:'application/json',body:JSON.stringify(body)});
  });
  const refresh=async()=>{await page.waitForFunction(()=>feeds.every(feed=>!feed.pending)); await page.evaluate(()=>refreshDashboard());};
  const incident=(id,severity=1)=>({key:`${severity===1?'separation':'conflict'}:${id}`,episode:`test-${id}`,opened_message_id:id,last_message_id:id,opened_at:'2026-11-19T10:00:00',updated_at:'2026-11-19T10:00:00',type:severity===1?'separation':'conflict',severity,aircraft_ids:['B2','A1'],aircraft_id:'B2',reason:severity===1?'':'Low on gas',destination:severity===1?[40.81,-73.8]:null,status:severity===1?'instructed':'active',reports:1});
  await page.addInitScript(() => {
    window.tones = [];
    const Audio = window.AudioContext || window.webkitAudioContext;
    const original = Audio.prototype.createOscillator;
    Audio.prototype.createOscillator = function() {
      window.tones.push({
        active: document.querySelector('#alert-list').textContent,
        brief: document.querySelector('#brief-alert').textContent,
      });
      return original.call(this);
    };
  });
  await page.goto('http://command.test/');
  await page.waitForFunction(() => lastAlertSnapshot !== null && feeds.every(feed => !feed.pending));
  await page.getByRole('button', {name:'Test sound', exact:true}).click();
  await page.waitForFunction(() => window.tones.length === 1);
  state.active=[incident(1)]; state.latest_message_id=1;
  await refresh();
  assert.match(await page.evaluate(() => window.tones[1].active), /Unsafe separation/);
  await refresh();
  assert.equal(await page.evaluate(() => window.tones.length), 2);
  assert.equal(await page.locator('.aircraft-alert-detail').count(),2);
  await page.getByRole('button',{name:'Mute alert sounds',exact:true}).click();
  await refresh();
  assert.equal(await page.evaluate(() => window.tones.length), 2);
  await page.getByRole('button',{name:'Enable alert sounds',exact:true}).click();
  await page.waitForFunction(() => window.tones.length === 3);
  assert.equal(await page.getByRole('button',{name:'Acknowledge',exact:true}).count(),0);
  assert.equal(await page.locator('.flight-marker.alert-severity-1').count(),2);
  await page.locator('#message-input').fill('Keep my draft');
  await page.getByRole('button',{name:'Contact Tower',exact:true}).click();
  assert.equal(await page.locator('#message-input').inputValue(),'Keep my draft');
  await page.reload(); await page.waitForFunction(()=>lastAlertSnapshot!==null && feeds.every(feed=>!feed.pending));
  assert.equal(await page.evaluate(() => window.tones.length), 0);
  state.active=[incident(2,2)]; state.recent=[{...incident(1),status:'resolved'}];state.latest_message_id=3;
  await refresh();
  assert.equal(await page.locator('.flight-marker.alert-severity-2').count(),2);
  assert.equal(await page.locator('.flight-marker.alert-severity-1').count(),0);
  await page.screenshot({path:path.join(os.tmpdir(),'command-r2-desktop.png'),fullPage:true});
  failed=true; await refresh();
  assert.equal(await page.locator('#alerts-error').isVisible(),true);
  assert.equal(await page.locator('.flight-marker.alert-severity-2').count(),2);
  failed=false; state.active=[]; await refresh();
  assert.equal(await page.locator('.flight-marker.alert-severity-2').count(),0);
  assert.equal(await page.locator('.flight-marker.arrival').count(),2);
  await page.getByRole('button',{name:'Test sound',exact:true}).click();
  await page.waitForFunction(() => window.tones.length > 0);
  const beforeBrief = await page.evaluate(() => window.tones.length);
  state.recent=[{...incident(4,2),status:'resolved',last_message_id:5}];
  state.latest_message_id=5;
  await refresh();
  const tones = await page.evaluate(() => window.tones);
  assert.equal(tones.length,beforeBrief+1);
  assert.match(tones.at(-1).brief,/Conflict · B2 \/ A1/);
  assert.equal(await page.locator('#brief-alert').isVisible(),true);
  await refresh();
  assert.equal(await page.evaluate(() => window.tones.length),tones.length);
  state.active=[incident(6),incident(7,2)]; state.latest_message_id=7;
  await refresh();
  // Both incident severities on the same aircraft retain the highest warning.
  assert.equal(await page.locator('.flight-marker.alert-severity-1').count(),2);
  await page.getByRole('button',{name:'View B2',exact:true}).first().click();
  assert.equal(await page.evaluate(()=>selectedAircraft),'B2');
  await page.setViewportSize({width:390,height:844});await refresh();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.screenshot({path:path.join(os.tmpdir(),'command-r2-mobile.png'),fullPage:true});
  assert.deepEqual(errors,[]);
  console.log('Browser checks passed: colors, details, synchronized audio, brief conflicts, simple operator actions, draft preservation, reload, resolution, outage/recovery, selection, mobile layout.');
  await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
