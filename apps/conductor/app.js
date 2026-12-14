const headers = { 'Content-Type': 'application/json', 'X-Role': 'conductor', 'X-Actor': 'conductor-test' };

async function api(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { ...headers, ...(options.headers || {}) } });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || response.statusText);
  return body;
}
function output(id, value) { document.getElementById(id).innerHTML = render(value); }
function escapeHtml(value) { return String(value).replace(/[&<>'"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[c])); }
function render(value) {
  if (value == null) return '<p class="unknown">Unknown / no verified data; not zero</p>';
  if (Array.isArray(value)) return value.length ? '<ul>' + value.map(v => '<li>' + render(v) + '</li>').join('') + '</ul>' : '<p class="unknown">No verified data; unknown is not zero</p>';
  if (typeof value === 'object') return '<dl>' + Object.entries(value).map(([k, v]) => '<dt>' + escapeHtml(k) + '</dt><dd>' + render(v) + '</dd>').join('') + '</dl>';
  return '<span>' + escapeHtml(value) + '</span>';
}
function num(id) { const value = document.getElementById(id).value; return value === '' ? null : Number(value); }
function str(id) { const value = document.getElementById(id).value.trim(); return value === '' ? null : value; }

// ---------- Trip status ----------
async function loadTripStatus() {
  try {
    const trips = await api('/v1/trips?status=active');
    if (trips && trips.length > 0) {
      output('trip-status-output', trips[0]);
    } else {
      output('trip-status-output', { message: 'No active trip. Trip start is detected automatically when the bus departs the depot geofence.' });
    }
  } catch (err) { output('trip-status-output', { error: err.message }); }
}
document.getElementById('refresh-trip').addEventListener('click', loadTripStatus);

// ---------- Stopover type confirmation ----------
async function loadPendingStopovers() {
  try {
    const trips = await api('/v1/trips?status=active');
    if (!trips || trips.length === 0) {
      output('pending-stopovers', { message: 'No active trip' });
      const sel = document.getElementById('so-stopover-id');
      sel.innerHTML = '<option value="">No active trip</option>';
      sel.disabled = true;
      return;
    }
    const tid = trips[0].trip_id;
    const data = await api('/v1/trips/' + encodeURIComponent(tid) + '/pending-stopovers');
    const sel = document.getElementById('so-stopover-id');
    sel.disabled = false;
    if (data.count === 0) {
      sel.innerHTML = '<option value="">No pending stopovers</option>';
      output('pending-stopovers', { message: 'No stopovers awaiting type confirmation' });
      return;
    }
    sel.innerHTML = '<option value="">Select a stopover</option>' + data.pending_stopovers.map(s =>
      `<option value="${escapeHtml(s.stopover_id)}">Stopover at ${escapeHtml(s.start_time || 'unknown time')} (${escapeHtml(s.duration_seconds || '?')}s)</option>`
    ).join('');
    output('pending-stopovers', data);
  } catch (err) { output('pending-stopovers', { error: err.message }); }
}
document.getElementById('refresh-stopovers').addEventListener('click', loadPendingStopovers);

document.getElementById('stopover-type-form').addEventListener('submit', async e => {
  e.preventDefault();
  try {
    const result = await api('/v1/stopovers/' + encodeURIComponent(str('so-stopover-id')) + '/stopover-type', {
      method: 'POST',
      body: JSON.stringify({
        stopover_type: str('so-stopover-type'),
        note: str('so-note')
      })
    });
    output('stopover-type-output', result);
    loadPendingStopovers();
  } catch (err) { output('stopover-type-output', { error: err.message }); }
});

// ---------- Stopover popup notification ----------
const stopoverAlert = document.getElementById('stopover-alert');
function showStopoverPopup(message) {
  stopoverAlert.style.display = 'block';
  stopoverAlert.innerHTML = '<strong>Stopover Detected:</strong> ' + escapeHtml(message) + ' — Confirm stopover type above.';
}
setInterval(() => {
  try {
    api('/v1/trips?status=active').then(t => {
      if (t && t.length > 0) {
        return api('/v1/trips/' + encodeURIComponent(t[0].trip_id) + '/pending-stopovers');
      }
      return null;
    }).then(d => {
      if (d && d.count > 0) {
        showStopoverPopup(d.count + ' stopover(s) awaiting your type confirmation.');
      }
    }).catch(() => {});
  } catch (err) {}
}, 30000);

// ---------- Checkpoint: total onboard only ----------
async function loadPendingCheckpoints() {
  try {
    const trips = await api('/v1/trips?status=active');
    if (!trips || trips.length === 0) {
      output('pending-checkpoints', { message: 'No active trip' });
      const sel = document.getElementById('cp-schedule-id');
      sel.innerHTML = '<option value="">No active trip</option>';
      sel.disabled = true;
      return;
    }
    const tid = trips[0].trip_id;
    const data = await api('/v1/trips/' + encodeURIComponent(tid) + '/pending-checkpoints');
    const sel = document.getElementById('cp-schedule-id');
    sel.disabled = false;
    if (data.count === 0) {
      sel.innerHTML = '<option value="">No pending checkpoints</option>';
      output('pending-checkpoints', { message: 'No checkpoints awaiting total onboard input' });
      return;
    }
    sel.innerHTML = '<option value="">Select a checkpoint</option>' + data.pending_checkpoints.map(cp =>
      `<option value="${escapeHtml(cp.schedule_id)}">Checkpoint #${escapeHtml(cp.checkpoint_sequence)} at ${escapeHtml(cp.scheduled_at || 'unknown time')}</option>`
    ).join('');
    output('pending-checkpoints', data);
  } catch (err) { output('pending-checkpoints', { error: err.message }); }
}
document.getElementById('refresh-checkpoints').addEventListener('click', loadPendingCheckpoints);

document.getElementById('checkpoint-form').addEventListener('submit', async e => {
  e.preventDefault();
  try {
    const result = await api('/v1/checkpoints/' + encodeURIComponent(str('cp-schedule-id')) + '/total-onboard', {
      method: 'POST',
      body: JSON.stringify({
        total_onboard: num('cp-total-onboard')
      })
    });
    output('checkpoint-output', result);
    loadPendingCheckpoints();
  } catch (err) { output('checkpoint-output', { error: err.message }); }
});

// ---------- Issue anonymous onboarding ticket (walk-on passenger) ----------
async function loadIssuedTickets() {
  try {
    const trips = await api('/v1/trips?status=active');
    if (!trips || trips.length === 0) {
      output('issued-tickets', { message: 'No active trip' });
      return;
    }
    const tid = trips[0].trip_id;
    const data = await api('/v1/trips/' + encodeURIComponent(tid) + '/onboarding-tickets');
    output('issued-tickets', data);
  } catch (err) { output('issued-tickets', { error: err.message }); }
}
document.getElementById('refresh-tickets').addEventListener('click', loadIssuedTickets);

function renderTicketQr(ticketData) {
  const container = document.getElementById('ticket-qr-canvas');
  container.innerHTML = '';
  if (typeof QRCode !== 'undefined') {
    new QRCode(container, {
      text: JSON.stringify({ ticket_id: ticketData.ticket_id, version: ticketData.version, signature: ticketData.signature }),
      width: 256,
      height: 256,
      colorDark: '#000000',
      colorLight: '#ffffff',
      correctLevel: QRCode.CorrectLevel.H
    });
  } else {
    container.innerHTML = '<p class="unknown">QRCode library not loaded</p><pre>' + escapeHtml(JSON.stringify(ticketData, null, 2)) + '</pre>';
  }
}

function printTicketQr(ticketData) {
  const win = window.open('', '_blank');
  win.document.write('<html><head><title>Walk-On Ticket QR</title><style>body{font-family:sans-serif;padding:20px}#qr{margin:20px 0}h1{font-size:18px}h2{font-size:14px;margin-top:24px}.meta{font-size:12px;color:#555}@media print{body{padding:0}}</style></head><body>');
  win.document.write('<h1>Walk-On Boarding Ticket</h1>');
  win.document.write('<div id="qr"></div>');
  win.document.write('<h2>Ticket ID</h2><div class="meta">' + escapeHtml(ticketData.ticket_id) + '</div>');
  win.document.write('<h2>Instructions</h2><p class="meta">Show this QR to the conductor at alighting. No PII, no payment secrets.</p>');
  win.document.write('<script src="https://cdn.jsdelivr.net/npm/qrcode@1.5.3/build/qrcode.min.js"></script>');
  win.document.write('<script>new QRCode(document.getElementById("qr"),{text:' + JSON.stringify(JSON.stringify({ ticket_id: ticketData.ticket_id, version: ticketData.version, signature: ticketData.signature })) + ',width:256,height:256,colorDark:"#000000",colorLight:"#ffffff",correctLevel:QRCode.CorrectLevel.H});</script>');
  win.document.write('<script>window.onload=function(){window.print();};</script>');
  win.document.write('</body></html>');
  win.document.close();
}

document.getElementById('ticket-issuance-form').addEventListener('submit', async e => {
  e.preventDefault();
  try {
    const result = await api('/v1/trips/' + await getCurrentTripId() + '/issue-onboarding-ticket', {
      method: 'POST',
      body: JSON.stringify({
        boarding_location_name: str('ti-location'),
        expires_in_minutes: num('ti-expires') || 60
      })
    });
    output('ticket-issuance-output', result);
    renderTicketQr(result);
    document.getElementById('print-ticket-btn').style.display = 'inline-block';
    document.getElementById('print-ticket-btn').onclick = () => printTicketQr(result);
    loadIssuedTickets();
  } catch (err) { output('ticket-issuance-output', { error: err.message }); }
});

async function getCurrentTripId() {
  const trips = await api('/v1/trips?status=active');
  return trips && trips.length > 0 ? trips[0].trip_id : null;
}

// ---------- Auto-load on page load ----------
loadTripStatus();
loadPendingStopovers();
loadPendingCheckpoints();
loadIssuedTickets();

// ---------- Checkpoint popup notification ----------
const checkpointAlert = document.getElementById('checkpoint-alert');
function showCheckpointPopup(message) {
  checkpointAlert.style.display = 'block';
  checkpointAlert.innerHTML = '<strong>Checkpoint Required:</strong> ' + escapeHtml(message) + ' — Enter total onboard above.';
}
setInterval(() => {
  try {
    const trips = api('/v1/trips?status=active');
    trips.then(t => {
      if (t && t.length > 0) {
        return api('/v1/trips/' + encodeURIComponent(t[0].trip_id) + '/pending-checkpoints');
      }
      return null;
    }).then(d => {
      if (d && d.count > 0) {
        showCheckpointPopup(d.count + ' checkpoint(s) awaiting your total onboard input.');
      }
    }).catch(() => {});
  } catch (err) {}
}, 30000);

// ---------- QR code library load check ----------
if (typeof QRCode === 'undefined') {
  const script = document.createElement('script');
  script.src = 'https://cdn.jsdelivr.net/npm/qrcode@1.5.3/build/qrcode.min.js';
  script.onload = () => console.log('QRCode library loaded');
  script.onerror = () => console.warn('QRCode library failed to load');
  document.head.appendChild(script);
}