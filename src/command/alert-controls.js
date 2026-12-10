// REQ-OPS-007: sound follows the same Tower snapshot as the visible alerts.
function setupAlertControls(refreshDashboard) {
  const byId = id => document.getElementById(id);
  const toggle = byId("sound-toggle");
  const test = byId("sound-test");
  const note = byId("sound-note");
  const reminder = byId("alert-reminder");
  const poll = byId("dashboard-refresh");
  const brief = byId("brief-alert");
  let audio = null;
  let enabled = true;
  let hasActive = false;
  let lastMessageId = null;
  let reminderTimer = null;
  let pollTimer;

  function soundNote() {
    toggle.textContent = enabled ? "Mute alert sounds" : "Enable alert sounds";
    toggle.setAttribute("aria-pressed", String(enabled));
    note.textContent = !enabled ? "Alert sounds muted." : audio?.state === "running"
      ? "Sound on for new and ongoing Tower alerts."
      : "Click Test sound or interact with the page to allow alert sounds.";
  }

  async function prepareAudio() {
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!audio) audio = new Audio();
    if (audio.state !== "running") await audio.resume();
    if (audio.state !== "running") throw new Error("Audio unavailable");
  }

  function playTone() {
    if (audio?.state !== "running") return;
    const start = audio.currentTime;
    const oscillator = audio.createOscillator();
    const gain = audio.createGain();
    oscillator.frequency.setValueAtTime(660, start);
    oscillator.frequency.setValueAtTime(880, start + .12);
    gain.gain.setValueAtTime(0, start);
    gain.gain.linearRampToValueAtTime(.12, start + .02);
    gain.gain.setValueAtTime(.12, start + .22);
    gain.gain.linearRampToValueAtTime(0, start + .3);
    oscillator.connect(gain);
    gain.connect(audio.destination);
    oscillator.onended = () => { oscillator.disconnect(); gain.disconnect(); };
    oscillator.start(start);
    oscillator.stop(start + .31);
  }

  function restartReminders() {
    window.clearInterval(reminderTimer);
    reminderTimer = null;
    if (hasActive && enabled && audio?.state === "running") {
      reminderTimer = window.setInterval(playTone, Number(reminder.value));
    }
  }

  async function allowSound(testOnly = false) {
    try {
      await prepareAudio();
      if (testOnly || (enabled && hasActive && reminderTimer === null)) playTone();
      restartReminders();
      soundNote();
    } catch {
      note.textContent = "Browser audio unavailable. Click Test sound to retry.";
    }
  }

  toggle.addEventListener("click", () => {
    enabled = !enabled;
    soundNote();
    if (enabled) void allowSound();
    else restartReminders();
  });
  test.addEventListener("click", () => allowSound(true));
  function unlock(event) {
    if (enabled && audio?.state !== "running" && !event.target.closest?.("#sound-test, #sound-toggle")) {
      void allowSound();
    }
  }
  document.addEventListener("pointerdown", unlock);
  document.addEventListener("keydown", unlock);
  reminder.addEventListener("change", restartReminders);
  function schedulePolls() {
    window.clearInterval(pollTimer);
    pollTimer = window.setInterval(refreshDashboard, Number(poll.value));
  }
  poll.addEventListener("change", schedulePolls);
  schedulePolls();
  soundNote();

  return function onTowerSnapshot(snapshot) {
    if (!snapshot) {
      hasActive = false;
      restartReminders();
      return;
    }
    // Only live openings count. A routine resolution has an older opening ID.
    const hasBaseline = lastMessageId !== null && snapshot.latest_message_id >= lastMessageId;
    const openedSinceRead = alert => hasBaseline && alert.opened_message_id > lastMessageId;
    const shortLived = snapshot.recent.filter(openedSinceRead);
    if (!hasBaseline) brief.hidden = true;
    if (shortLived.length) {
      const labels = shortLived.map(alert =>
        (alert.severity === 0 ? "Emergency" : alert.type === "separation" ? "Unsafe separation" : "Conflict") + " · " + alert.aircraft_ids.join(" / "));
      brief.textContent = "Last reported and cleared between updates · " + labels.join(" • ");
      brief.hidden = false;
    }
    const wasActive = hasActive;
    hasActive = snapshot.active.length > 0;
    const announce = (hasActive && !wasActive) || snapshot.active.some(openedSinceRead) || shortLived.length > 0;
    lastMessageId = snapshot.latest_message_id;
    if (announce && enabled) playTone();
    if (announce || hasActive !== wasActive) restartReminders();
  };
}
