// ============================================================================
// Admin App — clean router + fail-isolated sections
// ============================================================================

// ---------- Auth / identity ----------
requireAuth();

const ROLE = sessionStorage.getItem('admin_role') || 'admin';
const ACTOR = sessionStorage.getItem('admin_actor') || 'admin-test';
const headers = {
  'Content-Type': 'application/json',
  'X-Role': ROLE,
  'X-Actor': ACTOR
};

function requireAuth() {
  if (!sessionStorage.getItem('admin_auth')) {
    window.location.href = 'login.html';
  }
}

(function initHeader() {
  const userDisplay = document.getElementById('user-display');
  if (userDisplay) {
    userDisplay.textContent =
      (sessionStorage.getItem('admin_user') || 'admin') + ' (' + ROLE + ')';
  }
  const logout = document.getElementById('logout-btn');
  if (logout) {
    logout.addEventListener('click', () => {
      sessionStorage.clear();
      window.location.href = 'login.html';
    });
  }
})();

// ---------- Small helpers ----------
async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { ...headers, ...(options.headers || {}) }
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = body && body.detail ? body.detail : response.statusText;
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
  }
  return body;
}

function escapeHtml(value) {
  return String(value == null ? '' : value).replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  }[c]));
}

function render(value) {
  if (value == null) return '<p class="unknown">Unknown / no verified data; not zero</p>';
  if (typeof value === 'string') return '<span>' + escapeHtml(value) + '</span>';
  if (typeof value === 'number' || typeof value === 'boolean') return '<span>' + escapeHtml(value) + '</span>';
  if (Array.isArray(value)) {
    return value.length
      ? '<ul>' + value.map(v => '<li>' + render(v) + '</li>').join('') + '</ul>'
      : '<p class="unknown">No verified data; unknown is not zero</p>';
  }
  const entries = Object.entries(value);
  if (!entries.length) return '<p class="unknown">Empty</p>';
  return '<dl>' + entries.map(([k, v]) =>
    '<dt>' + escapeHtml(k) + '</dt><dd>' + render(v) + '</dd>'
  ).join('') + '</dl>';
}

function output(id, value) {
  const el = document.getElementById(id);
  if (el) el.innerHTML = render(value);
  else console.warn('output: missing element', id);
}

function outputHtml(id, html) {
  const el = document.getElementById(id);
  if (el) el.innerHTML = html;
  else console.warn('outputHtml: missing element', id);
}

function outputError(id, message) {
  output(id, { error: message });
}

function num(id) {
  const el = document.getElementById(id);
  if (!el) return null;
  if (el.value === '' || el.value == null) return null;
  const n = Number(el.value);
  return Number.isFinite(n) ? n : null;
}

function str(id) {
  const el = document.getElementById(id);
  if (!el) return null;
  const v = String(el.value).trim();
  return v === '' ? null : v;
}

// Bind a listener exactly once per element+event, even if a section re-inits.
const boundElements = new WeakMap();
function bind(id, event, handler) {
  const el = document.getElementById(id);
  if (!el) return;
  let events = boundElements.get(el);
  if (!events) { events = new Set(); boundElements.set(el, events); }
  if (events.has(event)) return;
  events.add(event);
  el.addEventListener(event, handler);
}

// ---------- Router ----------
const DEFAULT_SECTION = 'section-dashboard';
const navLinks = Array.from(document.querySelectorAll('.nav-link'));
const sections = Array.from(document.querySelectorAll('.content-section'));
const sectionInits = {};

function registerSection(id, initFn) {
  sectionInits[id] = initFn;
}

function idFromHash() {
  const h = window.location.hash.replace(/^#/, '');
  return h || DEFAULT_SECTION;
}

function activateSection(id) {
  let target = document.getElementById(id);
  if (!target || !target.classList.contains('content-section')) {
    id = DEFAULT_SECTION;
    target = document.getElementById(id);
  }
  sections.forEach(s => s.classList.toggle('active', s === target));
  navLinks.forEach(l => l.classList.toggle('active', l.dataset.section === id));

  const init = sectionInits[id];
  if (init) {
    try {
      init();
    } catch (err) {
      console.error('Section init failed:', id, err);
      outputError(id, 'Section load error: ' + err.message);
    }
  }

  if (id === DEFAULT_SECTION && map) {
    setTimeout(() => { try { map.invalidateSize(); } catch (e) { /* ignore */ } }, 120);
  }
}

navLinks.forEach(link => {
  link.addEventListener('click', event => {
    event.preventDefault();
    const id = link.dataset.section;
    if (idFromHash() === id) activateSection(id);
    else window.location.hash = id;
  });
});

window.addEventListener('hashchange', () => activateSection(idFromHash()));

// ============================================================================
// Dashboard — Live Fleet Map
// ============================================================================
let map = null;
const vehicleMarkers = {};
const conductorMarkers = {};
let ws = null;
let wsEnabled = false;

function initMap() {
  if (map) return true;
  const mapEl = document.getElementById('map');
  if (!mapEl) return false;
  if (typeof L === 'undefined') {
    output('map-status', { error: 'Map library (Leaflet) failed to load. Map disabled; other panels still work.' });
    return false;
  }
  try {
    map = L.map('map', { center: [14.5547, 121.0244], zoom: 13 });
    // Esri World Street Map: keyless and hotlink-friendly for browser apps
    // with attribution. (OSM tile servers 403-block browsers; CARTO now
    // requires an API key and serves "API KEY REQUIRED" placeholder tiles.)
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
      attribution: 'Tiles &copy; Esri &mdash; Source: Esri, HERE, Garmin, OpenStreetMap contributors',
      maxZoom: 19
    }).addTo(map);
    setTimeout(() => { try { map.invalidateSize(); } catch (e) { /* ignore */ } }, 100);
    return true;
  } catch (err) {
    console.error('Map init failed:', err);
    map = null;
    output('map-status', { error: 'Map init failed: ' + err.message });
    return false;
  }
}

function popupHtml(v) {
  const loc = v.location || {};
  const speed = loc.speed_meters_per_second != null
    ? (loc.speed_meters_per_second * 3.6).toFixed(1) + ' km/h' : 'unknown';
  const acc = loc.accuracy_meters != null ? loc.accuracy_meters.toFixed(0) + ' m' : 'unknown';
  const last = loc.last_updated || loc.received_at || 'unknown';
  return '<strong>' + escapeHtml(v.bus_number || v.vehicle_id) + '</strong><br>' +
    'Trip: ' + escapeHtml(v.trip_id || 'none') + '<br>' +
    'Conductor: ' + escapeHtml(v.conductor_id || '—') + '<br>' +
    'Route: ' + escapeHtml(v.route || '—') + '<br>' +
    'Speed: ' + escapeHtml(speed) + '<br>' +
    'Accuracy: ' + escapeHtml(acc) + '<br>' +
    'Status: ' + escapeHtml(v.tracking_status || 'unknown') + (loc.stale ? ' (STALE)' : '') + '<br>' +
    'Last update: ' + escapeHtml(last);
}

function conductorPopupHtml(entry) {
  const d = entry.device || {};
  const loc = entry.latest_location || {};
  const dist = loc.distance_to_bus_m != null ? loc.distance_to_bus_m.toFixed(0) + ' m' : 'not recorded';
  return '<strong>Conductor device (PDA)</strong><br>' +
    'Device: ' + escapeHtml(d.label || d.device_id || 'unknown') + '<br>' +
    'This is the conductor PDA, not the bus position.<br>' +
    'Proximity to bus: ' + escapeHtml(loc.proximity_status || 'not recorded') + ' (' + escapeHtml(dist) + ')<br>' +
    'Last PDA fix: ' + escapeHtml(loc.timestamp || 'not recorded');
}

function upsertConductorMarkers(entries) {
  if (!map || typeof L === 'undefined') return;
  const seen = new Set();
  for (const entry of entries) {
    const loc = entry.latest_location;
    const deviceId = entry.device && entry.device.device_id;
    if (!deviceId || !loc || loc.latitude == null || loc.longitude == null) continue;
    seen.add(deviceId);
    const latlng = [loc.latitude, loc.longitude];
    const far = loc.proximity_status === 'far_from_bus';
    const style = {
      radius: 7, color: far ? '#b42318' : '#dc6803',
      fillColor: far ? '#f04438' : '#f79009', fillOpacity: 0.85, weight: 2,
    };
    if (conductorMarkers[deviceId]) {
      conductorMarkers[deviceId].setLatLng(latlng).setStyle(style).setPopupContent(conductorPopupHtml(entry));
    } else {
      conductorMarkers[deviceId] = L.circleMarker(latlng, style).addTo(map).bindPopup(conductorPopupHtml(entry));
    }
  }
  for (const id of Object.keys(conductorMarkers)) {
    if (!seen.has(id)) {
      map.removeLayer(conductorMarkers[id]);
      delete conductorMarkers[id];
    }
  }
}

function upsertMarker(v) {
  if (!map) return;
  // REST responses nest coordinates under location.location; WebSocket updates
  // set them flat on v.location. Accept both shapes.
  const pos = (v.location && (v.location.location || v.location)) || {};
  if (pos.latitude == null || pos.longitude == null) {
    if (vehicleMarkers[v.vehicle_id]) {
      map.removeLayer(vehicleMarkers[v.vehicle_id]);
      delete vehicleMarkers[v.vehicle_id];
    }
    return;
  }
  const latlng = [pos.latitude, pos.longitude];
  if (vehicleMarkers[v.vehicle_id]) {
    vehicleMarkers[v.vehicle_id].setLatLng(latlng).setPopupContent(popupHtml(v));
  } else {
    vehicleMarkers[v.vehicle_id] = L.marker(latlng).addTo(map).bindPopup(popupHtml(v));
  }
}

function vehicleHasGps(v) {
  const pos = (v.location && (v.location.location || v.location)) || {};
  return pos.latitude != null && pos.longitude != null;
}

async function loadVehicleLocations() {
  try {
    const mapReady = initMap();
    const vehicles = await api('/v1/vehicles');
    if (!Array.isArray(vehicles)) throw new Error('Unexpected /v1/vehicles response');

    await Promise.all(vehicles.map(async v => {
      try {
        v.location = await api('/v1/vehicles/' + encodeURIComponent(v.vehicle_id) + '/location?stale_after_seconds=300');
      } catch (e) {
        v.location = null;
      }
      if (mapReady) upsertMarker(v);
    }));

    // Conductor PDAs (orange/red dots, lost-device aid) — never bus markers.
    if (mapReady) {
      try {
        const conductorDevices = await api('/v1/conductor-devices/locations');
        if (Array.isArray(conductorDevices)) upsertConductorMarkers(conductorDevices);
      } catch (e) { /* conductor locations optional; bus map still works */ }
    }

    if (mapReady && map) {
      const group = L.featureGroup(Object.values(vehicleMarkers));
      if (group.getLayers().length > 0) {
        map.fitBounds(group.getBounds(), { padding: [24, 24] });
      }
    }

    output('map-status', {
      vehicles: vehicles.length,
      on_the_map: vehicles.filter(vehicleHasGps).length,
      without_gps: vehicles.filter(v => !vehicleHasGps(v)).length,
      note: 'Buses appear on the map once their onboard computer has sent GPS telemetry. Click a bus marker for live details.'
    });
  } catch (err) {
    console.error('loadVehicleLocations failed:', err);
    output('map-status', { error: err.message });
  }
}

function connectMapWS() {
  const wsUrl = (window.location.protocol === 'https:' ? 'wss:' : 'ws:') + '//' + window.location.host + '/v1/realtime';
  ws = new WebSocket(wsUrl);
  ws.onopen = () => {
    wsEnabled = true;
    const btn = document.getElementById('map-ws-toggle');
    if (btn) btn.textContent = 'Disable Live Updates';
    ws.send(JSON.stringify({ type: 'subscribe', events: ['vehicle.location'] }));
  };
  ws.onmessage = event => {
    try {
      const msg = JSON.parse(event.data);
      if (msg.event_type !== 'vehicle.location' || !msg.payload) return;
      const p = msg.payload;
      if (p.latitude == null || p.longitude == null) return;
      api('/v1/vehicles/' + encodeURIComponent(p.vehicle_id)).then(v => {
        v.location = {
          latitude: p.latitude, longitude: p.longitude,
          speed_meters_per_second: p.speed_meters_per_second,
          accuracy_meters: p.accuracy_meters,
          last_updated: p.timestamp, source: p.source, stale: false, received_at: p.timestamp
        };
        upsertMarker(v);
      }).catch(() => {});
    } catch (err) {
      // ignore malformed socket messages
    }
  };
  const reset = () => {
    wsEnabled = false;
    const btn = document.getElementById('map-ws-toggle');
    if (btn) btn.textContent = 'Enable Live Updates';
  };
  ws.onclose = reset;
  ws.onerror = reset;
}

// ---------- Dashboard — plain-language helpers ----------
function friendlyDate(value) {
  if (!value) return 'Not recorded';
  const d = new Date(value);
  if (isNaN(d.getTime())) return 'Not recorded';
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });
}

function humanWords(code) {
  if (!code) return 'Not recorded';
  const words = String(code).replace(/[_-]+/g, ' ').trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : 'Not recorded';
}

function busLabel(t, vehiclesById) {
  if (t.bus_number) return t.bus_number;
  if (vehiclesById && t.vehicle_id && vehiclesById[t.vehicle_id]) return vehiclesById[t.vehicle_id];
  return 'Bus (number not recorded)';
}

function conductorLabel(id) {
  if (!id) return 'Not recorded';
  const cleaned = String(id).replace(/^conductor[-_ ]?/i, '').replace(/[-_]+/g, ' ').trim();
  if (!cleaned) return 'Not recorded';
  return cleaned.replace(/\b\w/g, c => c.toUpperCase());
}

function statusLabel(status) {
  const map = { active: 'On the road', completed: 'Finished', cancelled: 'Cancelled', scheduled: 'Scheduled' };
  return map[status] || humanWords(status);
}

function shortTripLabel(t) {
  const parts = [];
  if (t.route_name) parts.push(t.route_name);
  const when = friendlyDate(t.started_at || t.ended_at || t.created_at);
  if (when !== 'Not recorded') parts.push(when);
  return parts.length ? parts.join(' · ') : 'Trip (details not recorded)';
}

async function vehiclesByIdMap() {
  try {
    const vehicles = await api('/v1/vehicles');
    const map = {};
    if (Array.isArray(vehicles)) {
      for (const v of vehicles) if (v.vehicle_id && v.bus_number) map[v.vehicle_id] = v.bus_number;
    }
    return map;
  } catch (e) { return {}; }
}

// ---------- Dashboard — Active Trips ----------
function renderTripList(trips, vehiclesById) {
  if (!Array.isArray(trips)) return render(trips);
  if (!trips.length) return '<p class="unknown">No buses are on the road right now.</p>';
  return '<table class="data-table"><thead><tr>' +
    '<th>Bus</th><th>Route</th><th>Conductor</th><th>Left the depot</th><th>Status</th>' +
    '</tr></thead><tbody>' +
    trips.map(t =>
      '<tr><td>' + escapeHtml(busLabel(t, vehiclesById)) + '</td>' +
      '<td>' + escapeHtml(t.route_name || 'Not recorded') + '</td>' +
      '<td>' + escapeHtml(conductorLabel(t.conductor_id)) + '</td>' +
      '<td>' + escapeHtml(friendlyDate(t.started_at)) + '</td>' +
      '<td>' + escapeHtml(statusLabel(t.status)) + '</td></tr>'
    ).join('') +
    '</tbody></table>';
}

async function loadDashboardTrips() {
  try {
    const [trips, vehiclesById] = await Promise.all([
      api('/v1/trips?status=active'),
      vehiclesByIdMap(),
    ]);
    outputHtml('trips-dash', renderTripList(trips, vehiclesById));
  } catch (err) {
    console.error('loadDashboardTrips failed:', err);
    output('trips-dash', { error: err.message });
  }
}

// ---------- Dashboard — Revenue ----------
async function loadDashboardRevenue() {
  try {
    const vehicles = await api('/v1/vehicles');
    if (!Array.isArray(vehicles)) throw new Error('Unexpected /v1/vehicles response');
    const rows = [];
    for (const v of vehicles) {
      let totalCash = null;
      let tripsWithRecon = 0;
      let currency = null;
      let trips = [];
      try {
        trips = await api('/v1/trips?vehicle_id=' + encodeURIComponent(v.vehicle_id) + '&status=completed');
      } catch (e) { trips = []; }
      for (const t of trips) {
        try {
          const recons = await api('/v1/trips/' + encodeURIComponent(t.trip_id) + '/reconciliation');
          if (recons && recons.remitted_cash_minor != null) {
            totalCash = (totalCash || 0) + recons.remitted_cash_minor;
            tripsWithRecon += 1;
            if (recons.currency) currency = recons.currency;
          }
        } catch (e) { /* unknown stays unknown */ }
      }
      rows.push({
        bus: v.bus_number || 'Bus (number not recorded)',
        completed_trips: trips.length,
        remitted_cash_minor: totalCash,
        trips_with_reconciliation: tripsWithRecon,
        currency: currency || 'PHP'
      });
    }
    const moneyText = (minor, currency) => {
      if (minor == null) return 'Not recorded';
      try {
        return new Intl.NumberFormat(undefined, { style: 'currency', currency: currency || 'PHP' }).format(minor / 100);
      } catch (e) { return (minor / 100).toFixed(2) + ' ' + (currency || 'PHP'); }
    };
    const countText = (n) => n === 0 ? 'None yet' : String(n);
    outputHtml('revenue-dash', '<table class="data-table"><thead><tr>' +
      '<th>Bus</th><th>Finished trips</th><th>Cash handed in</th><th>Trips checked</th>' +
      '</tr></thead><tbody>' +
      rows.map(r =>
        '<tr><td>' + escapeHtml(r.bus) + '</td>' +
        '<td>' + escapeHtml(countText(r.completed_trips)) + '</td>' +
        '<td>' + escapeHtml(moneyText(r.remitted_cash_minor, r.currency)) + '</td>' +
        '<td>' + escapeHtml(r.trips_with_reconciliation ? countText(r.trips_with_reconciliation) : 'Not recorded') + '</td></tr>'
      ).join('') + '</tbody></table>' +
      '<p class="unknown">Cash handed in is what conductors have remitted so far — not profit.</p>');
  } catch (err) {
    console.error('loadDashboardRevenue failed:', err);
    output('revenue-dash', { error: err.message });
  }
}

// ---------- Dashboard — Alerts ----------
async function loadDashboardAlerts() {
  try {
    const trips = await api('/v1/trips?status=completed');
    if (!Array.isArray(trips)) throw new Error('Unexpected /v1/trips response');
    const alerts = [];
    for (const t of trips.slice(0, 25)) {
      try {
        const r = await api('/v1/trips/' + encodeURIComponent(t.trip_id) + '/reconciliation');
        const issues = [].concat(r.issues || [], r.mismatch_flags || [], r.source_disagreement || []);
        const unknowns = r.unknowns || [];
        if (issues.length || unknowns.length) {
          alerts.push({ label: shortTripLabel(t), issues, unknowns, revenue_status: r.revenue_status });
        }
      } catch (e) { /* skip trip with no reconciliation data */ }
    }
    if (!alerts.length) {
      outputHtml('alerts-dash', '<p class="unknown">' + (trips.length
        ? 'All clear — nothing needs attention in the last ' + trips.length + ' finished trip' + (trips.length === 1 ? '' : 's') + '.'
        : 'No finished trips yet, so there is nothing to check.') + '</p>');
      return;
    }
    outputHtml('alerts-dash', '<table class="data-table"><thead><tr>' +
      '<th>Trip</th><th>Needs attention</th><th>Missing information</th><th>Cash status</th>' +
      '</tr></thead><tbody>' +
      alerts.map(a =>
        '<tr><td>' + escapeHtml(a.label) + '</td>' +
        '<td>' + escapeHtml(a.issues.length ? a.issues.map(humanWords).join('; ') : 'Nothing') + '</td>' +
        '<td>' + escapeHtml(a.unknowns.length ? a.unknowns.map(humanWords).join('; ') : 'Nothing missing') + '</td>' +
        '<td>' + escapeHtml(a.revenue_status ? humanWords(a.revenue_status) : 'Not recorded') + '</td></tr>'
      ).join('') + '</tbody></table>');
  } catch (err) {
    console.error('loadDashboardAlerts failed:', err);
    output('alerts-dash', { error: err.message });
  }
}

// ---------- Dashboard — Departure board (airport style) ----------
function boardStatus(trip, now) {
  const start = trip.scheduled_start ? new Date(trip.scheduled_start) : null;
  const end = trip.scheduled_end ? new Date(trip.scheduled_end) : null;
  if (!start || isNaN(start.getTime())) return { label: 'Time not recorded', cls: 'arrived' };
  if (end && now >= end) return { label: 'Arrived (scheduled time passed)', cls: 'arrived' };
  if (now >= start) return { label: 'Departed — en route', cls: 'enroute' };
  if (start - now <= 60 * 60 * 1000) return { label: 'Boarding soon', cls: 'boarding' };
  return { label: 'Scheduled', cls: 'scheduled' };
}

function boardTime(value) {
  if (!value) return 'Not recorded';
  const d = new Date(value);
  if (isNaN(d.getTime())) return 'Not recorded';
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}

async function loadScheduleBoard() {
  try {
    const [trips, vehiclesById] = await Promise.all([
      api('/v1/scheduled/trips'),
      vehiclesByIdMap(),
    ]);
    if (!Array.isArray(trips) || !trips.length) {
      outputHtml('schedule-dash', '<p>No buses are scheduled yet.</p>');
      return;
    }
    const now = new Date();
    const sorted = trips.slice().sort((a, b) =>
      new Date(a.scheduled_start || 0) - new Date(b.scheduled_start || 0));
    // Upcoming first; if everything is in the past (demo data), show the most recent.
    const upcoming = sorted.filter(t => new Date(t.scheduled_end || t.scheduled_start || 0) >= now);
    const shown = (upcoming.length ? upcoming : sorted.slice(-8)).slice(0, 8);
    outputHtml('schedule-dash',
      '<table class="data-table"><thead><tr>' +
      '<th>Bus</th><th>Route</th><th>Departs</th><th>Arrives (scheduled)</th><th>Status</th>' +
      '</tr></thead><tbody>' +
      shown.map(t => {
        const s = boardStatus(t, now);
        const route = [t.origin, t.destination].filter(Boolean).join(' → ') || t.route_name || 'Not recorded';
        const bus = t.bus_number || vehiclesById[t.vehicle_id] || 'Not recorded';
        return '<tr><td>' + escapeHtml(bus) + '</td>' +
          '<td>' + escapeHtml(route + (t.route_name && route === t.route_name ? '' : '')) + '</td>' +
          '<td>' + escapeHtml(boardTime(t.scheduled_start)) + '</td>' +
          '<td>' + escapeHtml(boardTime(t.scheduled_end)) + '</td>' +
          '<td><span class="board-status ' + s.cls + '">' + escapeHtml(s.label) + '</span></td></tr>';
      }).join('') +
      '</tbody></table>' +
      '<p class="board-note">Times are the schedule as planned — not live predictions. A bus only shows as departed once its trip actually starts.</p>');
  } catch (err) {
    console.error('loadScheduleBoard failed:', err);
    output('schedule-dash', { error: err.message });
  }
}

function initDashboard() {
  bind('refresh-map', 'click', loadVehicleLocations);
  bind('map-ws-toggle', 'click', () => {
    if (wsEnabled && ws && ws.readyState === WebSocket.OPEN) {
      ws.close();
      wsEnabled = false;
      const btn = document.getElementById('map-ws-toggle');
      if (btn) btn.textContent = 'Enable Live Updates';
    } else {
      connectMapWS();
    }
  });
  bind('refresh-trips-dash', 'click', loadDashboardTrips);
  bind('refresh-revenue-dash', 'click', loadDashboardRevenue);
  bind('refresh-alerts-dash', 'click', loadDashboardAlerts);
  bind('refresh-schedule-dash', 'click', loadScheduleBoard);

  loadVehicleLocations();
  loadDashboardTrips();
  loadDashboardRevenue();
  loadDashboardAlerts();
  loadScheduleBoard();
}
registerSection('section-dashboard', initDashboard);

// ============================================================================
// Geofence
// ============================================================================
function initGeofence() {
  bind('geofence-form', 'submit', async event => {
    event.preventDefault();
    try {
      const vehicleId = str('gf-vehicle-id');
      if (!vehicleId) { outputError('geofence-output', 'Vehicle ID is required'); return; }
      const result = await api('/v1/vehicles/' + encodeURIComponent(vehicleId) + '/geofence', {
        method: 'POST',
        body: JSON.stringify({
          depot_latitude: num('gf-lat'),
          depot_longitude: num('gf-lon'),
          depot_radius_meters: num('gf-radius'),
          geofence_name: str('gf-name') || 'depot',
          active: true
        })
      });
      output('geofence-output', result);
      loadGeofences();
    } catch (err) {
      outputError('geofence-output', err.message);
    }
  });

  bind('refresh-geofences', 'click', loadGeofences);
  loadGeofences();
}

async function loadGeofences() {
  try {
    const vehicles = await api('/v1/vehicles');
    if (!Array.isArray(vehicles)) throw new Error('Unexpected /v1/vehicles response');
    const rows = [];
    for (const v of vehicles) {
      let g = null;
      try { g = await api('/v1/vehicles/' + encodeURIComponent(v.vehicle_id) + '/geofence'); }
      catch (e) { g = null; }
      rows.push({ vehicle: v.vehicle_id, bus: v.bus_number, geofence: g });
    }
    outputHtml('geofence-list', '<table class="data-table"><thead><tr>' +
      '<th>Bus</th><th>Vehicle ID</th><th>Depot Lat</th><th>Depot Lon</th><th>Radius (m)</th>' +
      '</tr></thead><tbody>' +
      rows.map(r => {
        const gf = r.geofence || {};
        return '<tr><td>' + escapeHtml(r.bus || '') + '</td>' +
          '<td>' + escapeHtml(r.vehicle) + '</td>' +
          '<td>' + escapeHtml(gf.depot_latitude != null ? gf.depot_latitude : 'not set') + '</td>' +
          '<td>' + escapeHtml(gf.depot_longitude != null ? gf.depot_longitude : 'not set') + '</td>' +
          '<td>' + escapeHtml(gf.depot_radius_meters != null ? gf.depot_radius_meters : 'not set') + '</td></tr>';
      }).join('') + '</tbody></table>');
  } catch (err) {
    outputError('geofence-list', err.message);
  }
}
registerSection('section-geofence', initGeofence);

// ============================================================================
// Active Trips
// ============================================================================
function initTrips() {
  bind('refresh-trips', 'click', async () => {
    try {
      const trips = await api('/v1/trips?status=active');
      outputHtml('trips-list', renderTripList(trips));
    } catch (err) {
      outputError('trips-list', err.message);
    }
  });
}
registerSection('section-trips', initTrips);

// ============================================================================
// Trip Detail (review) — human-readable report + raw records on demand
// ============================================================================
function reportItem(item) {
  const status = item.status || 'ok';
  return '<div class="report-item status-' + escapeHtml(status) + '">' +
    '<dt>' + escapeHtml(item.label) + '</dt>' +
    '<dd><span class="report-value">' + escapeHtml(item.display) + '</span>' +
    (item.hint ? '<span class="report-hint">' + escapeHtml(item.hint) + '</span>' : '') +
    '</dd></div>';
}

function renderTripReport(report) {
  if (!report || !Array.isArray(report.sections)) {
    return '<p class="unknown">No report was returned for this trip.</p>';
  }
  const findings = (report.findings || []).length
    ? '<ul class="report-findings">' + report.findings.map(f =>
        '<li class="finding severity-' + escapeHtml(f.severity) + '">' + escapeHtml(f.message) + '</li>'
      ).join('') + '</ul>'
    : '<p class="unknown">No findings.</p>';
  const sections = report.sections.map(section =>
    '<section class="report-section">' +
      '<h4>' + escapeHtml(section.title) + '</h4>' +
      '<dl class="report-grid">' + section.items.map(reportItem).join('') + '</dl>' +
    '</section>'
  ).join('');
  const notes = (report.notes || []).length
    ? '<ul class="report-notes">' + report.notes.map(n => '<li>' + escapeHtml(n) + '</li>').join('') + '</ul>'
    : '';
  return '<div class="report">' +
    '<p class="report-headline">' + escapeHtml(report.headline) + '</p>' +
    '<h3 class="report-subheading">What this record says</h3>' +
    findings +
    sections +
    '<details class="report-raw"><summary>Technical details (raw records)</summary>' +
      '<pre>' + escapeHtml(JSON.stringify(report.raw, null, 2)) + '</pre>' +
    '</details>' +
    '<details class="report-raw"><summary>Reading notes</summary>' + notes + '</details>' +
  '</div>';
}

function humaniseKey(key) {
  const text = String(key).replace(/_/g, ' ').trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function aiItem(label, value, hint) {
  const text = value == null || value === '' ? 'Not recorded' : String(value);
  return '<div class="report-item">' +
    '<dt>' + escapeHtml(label) + '</dt>' +
    '<dd><span class="report-value">' + escapeHtml(text) + '</span>' +
    (hint ? '<span class="report-hint">' + escapeHtml(hint) + '</span>' : '') +
    '</dd></div>';
}

function renderAIStopovers(stopovers) {
  if (!Array.isArray(stopovers) || !stopovers.length) {
    return '<p class="unknown">No stopovers recorded for this trip.</p>';
  }
  const rows = stopovers.map(function (s) {
    return '<tr>' +
      '<td>' + escapeHtml(s.sequence == null ? 'Not recorded' : s.sequence) + '</td>' +
      '<td>' + escapeHtml(formatDateTime(s.started)) + '</td>' +
      '<td>' + escapeHtml(formatDateTime(s.ended)) + '</td>' +
      '<td>' + escapeHtml(formatDurationSecs(s.duration)) + '</td>' +
      '<td>' + escapeHtml(s.location) + '</td>' +
      '<td>' + escapeHtml(s.boarding == null ? 'Not recorded' : s.boarding) + '</td>' +
      '<td>' + escapeHtml(s.alighting == null ? 'Not recorded' : s.alighting) + '</td>' +
      '<td>' + escapeHtml(s.paying == null ? 'Not recorded' : s.paying) + '</td>' +
      '<td>' + escapeHtml(s.free == null ? 'Not recorded' : s.free) + '</td>' +
      '<td>' + escapeHtml(s.revenue) + '</td>' +
      '<td>' + escapeHtml(s.confirmed) + '</td>' +
      '<td>' + escapeHtml(s.conditional) + '</td>' +
      '<td>' + escapeHtml(s.evidence_count) + '</td>' +
      '<td>' + escapeHtml(s.review_status) + '</td>' +
      '</tr>';
  }).join('');
  return '<div class="table-scroll"><table class="data-table"><thead><tr>' +
    '<th>Seq</th><th>Started</th><th>Ended</th><th>Duration</th><th>Location</th>' +
    '<th>Boarding</th><th>Alighting</th><th>Paying</th><th>Free</th><th>Revenue</th>' +
    '<th>Confirmed</th><th>Conditional</th><th>Evidence</th><th>Review</th>' +
    '</tr></thead><tbody>' + rows + '</tbody></table></div>';
}

function formatDateTime(value) {
  if (!value) return 'Not recorded';
  try {
    const d = new Date(value.replace(' ', 'T').replace('Z', '') + (value.endsWith('Z') ? '' : 'Z'));
    if (isNaN(d.getTime())) return 'Not recorded';
    return d.getUTCDate() + ' ' + ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][d.getUTCMonth()] + ' ' +
      d.getUTCFullYear() + ', ' + ((d.getUTCHours() % 12) || 12) + ':' + String(d.getUTCMinutes()).padStart(2, '0') +
      (d.getUTCHours() < 12 ? ' AM' : ' PM') + ' UTC';
  } catch (e) { return 'Not recorded'; }
}

function formatDurationSecs(seconds) {
  if (seconds == null) return 'Not recorded';
  const total = Number(seconds);
  if (total < 1) return total.toFixed(1) + ' s';
  const whole = Math.round(total);
  if (whole < 60) return whole + ' s';
  const minutes = Math.floor(whole / 60), secs = whole % 60;
  if (minutes < 60) return secs ? minutes + ' min ' + secs + ' s' : minutes + ' min';
  const hours = Math.floor(minutes / 60);
  const mins = minutes % 60;
  return hours + ' h ' + (mins ? mins + ' min' : '');
}

function renderAIReport(report) {
  if (!report || !Array.isArray(report.sections)) {
    return '<p class="unknown">No AI report was returned for this trip.</p>';
  }
  const findings = (report.findings || []).length
    ? '<ul class="report-findings">' + report.findings.map(f =>
        '<li class="finding severity-' + escapeHtml(f.severity) + '">' + escapeHtml(f.message) + '</li>'
      ).join('') + '</ul>'
    : '<p class="unknown">No findings.</p>';
  const sections = report.sections.map(section =>
    '<section class="report-section">' +
      '<h4>' + escapeHtml(section.title) + '</h4>' +
      '<dl class="report-grid">' + section.items.map(function (item) {
        return '<dt>' + escapeHtml(item.label) + '</dt>' +
          '<dd><span class="report-value">' + escapeHtml(item.display || (item.value == null ? 'Not recorded' : item.value)) + '</span>' +
          (item.hint ? '<span class="report-hint">' + escapeHtml(item.hint) + '</span>' : '') +
          '</dd>';
      }).join('') + '</dl>' +
    '</section>'
  ).join('');
  const notes = (report.notes || []).length
    ? '<ul class="report-notes">' + report.notes.map(n => '<li>' + escapeHtml(n) + '</li>').join('') + '</ul>'
    : '';
  const recommendations = (report.recommendations || []).length
    ? '<h4>Recommendations (conditional — verify before acting)</h4><ul>' +
      report.recommendations.map(function (r) {
        return '<li>' + escapeHtml(r.action || r.recommendation || humaniseKey(r)) +
          ' <span class="report-hint">(' + escapeHtml(r.priority || 'normal') + ', evidence required: ' +
          escapeHtml(String(r.evidence_required)) + ')</span></li>';
      }).join('') + '</ul>'
    : '';
  const causes = (report.conditional_causes || []).length
    ? '<h4>Conditional causes (investigate, not conclusions)</h4><ul>' +
      report.conditional_causes.map(function (c) {
        return '<li><b>' + escapeHtml(c.flag) + '</b>: ' + escapeHtml(c.conditional_cause) +
          ' <span class="report-hint">(evidence required: ' + escapeHtml(String(c.evidence_required)) + ')</span></li>';
      }).join('') + '</ul>'
    : '';
  const audit = (report.audit_questions || []).length
    ? '<h4>Audit questions</h4><ul>' + report.audit_questions.map(q => '<li>' + escapeHtml(q) + '</li>').join('') + '</ul>'
    : '';
  const review = report.review || {};
  const evidence = report.evidence || {};
  return '<div class="report">' +
    '<p class="report-headline">' + escapeHtml(report.headline) + '</p>' +
    '<p class="report-subheading">' + escapeHtml(report.status.label) +
    ' · Report ' + escapeHtml(report.report_id || 'Not recorded') + ' · version ' + escapeHtml(report.version == null ? 'Not recorded' : report.version) + '</p>' +
    findings +
    sections +
    '<h4>Stopovers</h4>' + renderAIStopovers(report.stopovers) +
    recommendations + causes + audit +
    '<dl class="report-grid">' +
    aiItem('Evidence events listed', evidence.ids && evidence.ids.length, evidence.status) +
    aiItem('Evidence events verified', evidence.verified_count) +
    aiItem('Reviewed by', review.reviewed_by) +
    aiItem('Reviewed at', review.reviewed_at) +
    aiItem('Corrections', review.corrections_count) +
    '</dl>' +
    '<details class="report-raw"><summary>Technical details (raw AI record)</summary>' +
      '<pre>' + escapeHtml(JSON.stringify(report.raw, null, 2)) + '</pre>' +
    '</details>' +
    '<details class="report-raw"><summary>Reading notes</summary>' + notes + '</details>' +
    '<p class="report-hint">' + escapeHtml(report.disclaimer || '') + '</p>' +
  '</div>';
}

function renderRecordTable(rows, emptyMessage) {
  if (!Array.isArray(rows) || !rows.length) {
    return '<p class="unknown">' + escapeHtml(emptyMessage) + '</p>';
  }
  const columns = Object.keys(rows[0]);
  return '<div class="table-scroll"><table class="data-table"><thead><tr>' +
    columns.map(c => '<th>' + escapeHtml(humaniseKey(c)) + '</th>').join('') +
    '</tr></thead><tbody>' +
    rows.map(row => '<tr>' + columns.map(c => {
      const value = row[c];
      const text = value == null ? 'Not recorded'
        : typeof value === 'object' ? JSON.stringify(value) : String(value);
      return '<td>' + escapeHtml(text) + '</td>';
    }).join('') + '</tr>').join('') +
    '</tbody></table></div>';
}

function initTripDetail() {
  bind('load-trip-detail', 'click', async () => {
    try {
      const tid = str('td-trip-id');
      if (!tid) { outputError('trip-detail-output', 'Please enter a Trip ID'); return; }
      localStorage.setItem('admin_last_trip_id', tid);
      const [report, apc, handovers] = await Promise.all([
        api('/v1/trips/' + encodeURIComponent(tid) + '/report'),
        api('/v1/trips/' + encodeURIComponent(tid) + '/apc-counts').catch(e => ({ error: e.message })),
        api('/v1/trips/' + encodeURIComponent(tid) + '/cash-handovers').catch(e => ({ error: e.message }))
      ]);
      outputHtml('trip-detail-output', renderTripReport(report));
      outputHtml('apc-counts', apc && apc.error
        ? '<p class="unknown">Could not load: ' + escapeHtml(apc.error) + '</p>'
        : renderRecordTable(apc && apc.apc_counts, 'No APC counts on file for this trip.'));
      outputHtml('cash-handovers', handovers && handovers.error
        ? '<p class="unknown">Could not load: ' + escapeHtml(handovers.error) + '</p>'
        : renderRecordTable(handovers && handovers.cash_handovers, 'No cash handovers on file for this trip.'));
    } catch (err) {
      localStorage.setItem('admin_last_trip_id', str('td-trip-id') || '');
      outputError('trip-detail-output', err.message);
    }
  });

  const lastTrip = localStorage.getItem('admin_last_trip_id');
  if (lastTrip) {
    const input = document.getElementById('td-trip-id');
    if (input && !input.value) input.value = lastTrip;
  }
}
registerSection('section-trip-detail', initTripDetail);

// ============================================================================
// Cash Handover
// ============================================================================
function initCashHandover() {
  bind('cash-handover-approve-form', 'submit', async event => {
    event.preventDefault();
    try {
      const tid = str('ch-trip-id');
      if (!tid) { outputError('cash-handover-approve-output', 'Please enter a Trip ID'); return; }
      const collected = num('ch-collected');
      if (collected == null) { outputError('cash-handover-approve-output', 'Collected amount is required'); return; }
      const agreed = num('ch-agreed');
      const result = await api('/v1/trips/' + encodeURIComponent(tid) + '/cash-handover', {
        method: 'POST',
        body: JSON.stringify({
          amount_minor: agreed != null ? agreed : collected,
          collected_by_conductor_minor: collected,
          agreed_by_admin_minor: agreed,
          admin_id: str('ch-admin-id') || 'admin-1',
          receipt_reference: str('ch-handover-id'),
          notes: str('ch-notes')
        })
      });
      output('cash-handover-approve-output', result);
    } catch (err) {
      outputError('cash-handover-approve-output', err.message);
    }
  });

  bind('refresh-cash-handovers', 'click', async () => {
    try {
      const tid = str('ch-trip-id');
      if (!tid) { outputError('cash-handover-approve-output', 'Enter a Trip ID to load handovers'); return; }
      const data = await api('/v1/trips/' + encodeURIComponent(tid) + '/cash-handovers');
      output('cash-handover-approve-output', { trip_id: tid, count: data.count, cash_handovers: data.cash_handovers });
    } catch (err) {
      outputError('cash-handover-approve-output', err.message);
    }
  });
}
registerSection('section-cash-handover', initCashHandover);

// ============================================================================
// Close Trip
// ============================================================================
function initCloseTrip() {
  bind('close-trip-form', 'submit', async event => {
    event.preventDefault();
    try {
      const tid = str('ct-trip-id');
      if (!tid) { outputError('close-trip-output', 'Please enter a Trip ID'); return; }
      const result = await api('/v1/admin/trips/' + encodeURIComponent(tid) + '/close', {
        method: 'POST',
        body: JSON.stringify({
          closing_reason: str('ct-reason') || 'Trip completed and verified',
          final_revenue_minor: num('ct-revenue'),
          final_occupancy_end: num('ct-occupancy'),
          approval_notes: str('ct-notes')
        })
      });
      output('close-trip-output', result);
    } catch (err) {
      outputError('close-trip-output', err.message);
    }
  });
}
registerSection('section-close-trip', initCloseTrip);

// ============================================================================
// Daily Submission
// ============================================================================
function initDailySubmission() {
  bind('daily-submission-form', 'submit', async event => {
    event.preventDefault();
    try {
      const result = await api('/v1/admin/daily-submission', {
        method: 'POST',
        body: JSON.stringify({
          submission_date: str('ds-date') || new Date().toISOString().slice(0, 10),
          total_cash_minor: num('ds-cash'),
          total_trips: num('ds-trips'),
          total_variance_minor: num('ds-variance'),
          accounting_period: str('ds-period') || '2026-12',
          admin_id: str('ds-admin') || 'admin-1'
        })
      });
      output('daily-submission-output', result);
    } catch (err) {
      outputError('daily-submission-output', err.message);
    }
  });

  const dateEl = document.getElementById('ds-date');
  if (dateEl && !dateEl.value) dateEl.value = new Date().toISOString().slice(0, 10);
}
registerSection('section-daily-submission', initDailySubmission);

// ============================================================================
// Offline Sync
// ============================================================================
function initOfflineSync() {
  bind('refresh-offline', 'click', async () => {
    try {
      const data = await api('/v1/offline/unsynced?limit=100');
      output('offline-list', { count: data.count, unsynced_events: data.unsynced_events });
    } catch (err) {
      outputError('offline-list', err.message);
    }
  });
}
registerSection('section-offline-sync', initOfflineSync);

// ============================================================================
// AI Report
// ============================================================================
function initAIReport() {
  bind('load-ai-report', 'click', async () => {
    try {
      const tid = str('ai-trip-id');
      if (!tid) { outputError('ai-report-output', 'Please enter a Trip ID'); return; }
      localStorage.setItem('admin_last_trip_id', tid);
      const result = await api('/v1/trips/' + encodeURIComponent(tid) + '/ai-report/readable');
      outputHtml('ai-report-output', renderAIReport(result));
    } catch (err) {
      outputError('ai-report-output', err.message);
    }
  });

  const lastTrip = localStorage.getItem('admin_last_trip_id');
  if (lastTrip) {
    const input = document.getElementById('ai-trip-id');
    if (input && !input.value) input.value = lastTrip;
  }
}
registerSection('section-ai-report', initAIReport);

// ============================================================================
// Trip Crew
// ============================================================================
function crewActionButton(crew, action, label) {
  if (crew.status === 'released' || crew.status === 'no_show') return '<span class="report-hint">(' + escapeHtml(crew.status) + ')</span>';
  return '<button type="button" class="secondary small-btn" data-crew-action="' + escapeHtml(action) + '" data-crew-id="' + escapeHtml(crew.crew_id) + '">' + escapeHtml(label) + '</button>';
}

function renderCrewTable(rows) {
  if (!Array.isArray(rows) || !rows.length) {
    return '<p class="unknown">No crew on file for this trip.</p>';
  }
  const html = rows.map(function (c) {
    const actions = [];
    if (c.status === 'assigned') actions.push(crewActionButton(c, 'check-in', 'Check in'));
    if (c.status === 'checked_in' || c.status === 'on_duty') actions.push(crewActionButton(c, 'check-out', 'Check out'));
    actions.push(crewActionButton(c, 'release', 'Release'));
    return '<tr>' +
      '<td>' + escapeHtml(c.position) + '</td>' +
      '<td>' + escapeHtml(c.staff_name || c.staff_id) + '</td>' +
      '<td>' + escapeHtml(c.staff_employee_number || 'Not recorded') + '</td>' +
      '<td>' + escapeHtml(formatDateTime(c.duty_start)) + '</td>' +
      '<td>' + escapeHtml(formatDateTime(c.duty_end)) + '</td>' +
      '<td>' + escapeHtml(c.status) + '</td>' +
      '<td>' + escapeHtml(formatDurationSecs(c.check_in_at && c.check_out_at ? (new Date(c.check_out_at) - new Date(c.check_in_at)) / 1000 : null)) + '</td>' +
      '<td>' + actions.join(' ') + '</td>' +
      '</tr>';
  }).join('');
  return '<div class="table-scroll"><table class="data-table"><thead><tr>' +
    '<th>Position</th><th>Staff</th><th>Employee</th><th>Duty start</th><th>Duty end</th><th>Status</th><th>On duty</th><th>Action</th>' +
    '</tr></thead><tbody>' + html + '</tbody></table></div>';
}

function initCrew() {
  bind('crew-form', 'submit', async (event) => {
    event.preventDefault();
    try {
      const tid = str('crew-trip-id');
      const sid = str('crew-staff-id');
      if (!tid || !sid) { outputError('crew-form-output', 'Trip ID and Staff ID are required'); return; }
      const result = await api('/v1/trips/' + encodeURIComponent(tid) + '/crew', {
        method: 'POST',
        body: JSON.stringify({
          staff_id: sid,
          position: str('crew-position'),
          duty_role: str('crew-duty-role'),
          duty_start: str('crew-duty-start') || null,
          duty_end: str('crew-duty-end') || null,
          notes: str('crew-notes') || null,
        })
      });
      outputHtml('crew-form-output', '<p class="ok">Crew assigned: ' + escapeHtml(result.crew_id) + ' (' + escapeHtml(result.position) + ', ' + escapeHtml(result.status) + ').' + (result.warnings && result.warnings.length ? ' <span class="report-hint">Warnings: ' + result.warnings.join('; ') + '</span>' : '') + '</p>');
      document.getElementById('crew-list-trip-id').value = tid;
      loadCrew();
    } catch (err) {
      outputError('crew-form-output', err.message);
    }
  });

  function loadCrew() {
    const tid = str('crew-list-trip-id') || str('crew-trip-id');
    if (!tid) { setListHtml('crew-list', '<p class="unknown">Enter a Trip ID to load its crew.</p>'); return; }
    api('/v1/trips/' + encodeURIComponent(tid) + '/crew').then(function (rows) {
      setListHtml('crew-list', renderCrewTable(rows));
      document.getElementById('crew-trip-id').value = tid;
    }).catch(function (err) { listError('crew-list', err); });
  }

  bind('load-crew', 'click', loadCrew);
  bind('refresh-crew', 'click', loadCrew);

  document.getElementById('crew-list').addEventListener('click', async (event) => {
    const btn = event.target.closest('[data-crew-action]');
    if (!btn) return;
    event.preventDefault();
    const action = btn.dataset.crewAction;
    const crewId = btn.dataset.crewId;
    const tid = str('crew-list-trip-id') || str('crew-trip-id');
    try {
      let result;
      if (action === 'check-in') result = await api('/v1/trips/' + encodeURIComponent(tid) + '/crew/' + encodeURIComponent(crewId) + '/check-in', { method: 'POST' });
      else if (action === 'check-out') result = await api('/v1/trips/' + encodeURIComponent(tid) + '/crew/' + encodeURIComponent(crewId) + '/check-out', { method: 'POST' });
      else if (action === 'release') result = await api('/v1/trips/' + encodeURIComponent(tid) + '/crew/' + encodeURIComponent(crewId) + '/release', { method: 'PATCH', body: JSON.stringify({ status: 'released' }) });
      output('crew-form-output', { ok: true, crew_id: crewId, action: action, status: result.status, warnings: result.warnings });
      loadCrew();
    } catch (err) {
      outputError('crew-form-output', err.message);
    }
  });

  const lastTrip = localStorage.getItem('admin_last_trip_id');
  if (lastTrip) {
    const input = document.getElementById('crew-trip-id');
    const listInput = document.getElementById('crew-list-trip-id');
    if (input && !input.value) input.value = lastTrip;
    if (listInput && !listInput.value) listInput.value = lastTrip;
    if (listInput && listInput.value) loadCrew();
  }
}
registerSection('section-crew', initCrew);

// ============================================================================
// Registry — buses, people, scheduled trips, assignments
// ============================================================================
let registryScheduledCache = [];

function setListHtml(id, html) {
  const el = document.getElementById(id);
  if (el) el.innerHTML = html;
}

function listError(id, err) {
  setListHtml(id, '<p class="unknown">Could not load: ' + escapeHtml(err.message) + '</p>');
}

function formatMoney(minor, currency) {
  if (minor == null) return '—';
  try {
    return new Intl.NumberFormat(undefined, {
      style: 'currency', currency: currency || 'PHP'
    }).format(Number(minor) / 100);
  } catch (err) {
    return (Number(minor) / 100).toFixed(2) + ' ' + (currency || '');
  }
}

function fillSelect(id, items, valueKey, labelFn, placeholder) {
  const el = document.getElementById(id);
  if (!el) return;
  const previous = el.value;
  el.innerHTML = (placeholder ? '<option value="">' + escapeHtml(placeholder) + '</option>' : '') +
    items.map(item => '<option value="' + escapeHtml(item[valueKey]) + '">' +
      escapeHtml(labelFn(item)) + '</option>').join('');
  if (previous && items.some(item => String(item[valueKey]) === previous)) el.value = previous;
}

function statusControls(kind, id, current, options, label) {
  return '<select class="inline-select" data-status-target="' + kind + '" data-id="' + escapeHtml(id) + '" aria-label="Status for ' + escapeHtml(label) + '">' +
    options.map(s => '<option value="' + s + '"' + (s === current ? ' selected' : '') + '>' + s + '</option>').join('') +
    '</select> ' +
    '<button type="button" class="secondary small" data-status-apply="' + kind + '" data-id="' + escapeHtml(id) + '">Set</button>';
}

async function loadRegistryBuses() {
  try {
    const vehicles = await api('/v1/vehicles');
    if (!Array.isArray(vehicles)) throw new Error('Unexpected /v1/vehicles response');
    if (!vehicles.length) {
      setListHtml('buses-list', '<p class="unknown">No buses registered yet.</p>');
      return;
    }
    setListHtml('buses-list',
      '<table class="data-table"><thead><tr>' +
      '<th>Bus number</th><th>Plate</th><th>Fleet</th><th>Capacity</th><th>Status</th>' +
      '<th>System vehicle ID</th><th>Change status</th>' +
      '</tr></thead><tbody>' +
      vehicles.map(v =>
        '<tr>' +
        '<td>' + escapeHtml(v.bus_number) + '</td>' +
        '<td>' + escapeHtml(v.plate_number || '—') + '</td>' +
        '<td>' + escapeHtml(v.fleet_number || '—') + '</td>' +
        '<td>' + escapeHtml(v.capacity) + '</td>' +
        '<td><span class="badge badge-' + escapeHtml(v.status) + '">' + escapeHtml(v.status) + '</span></td>' +
        '<td><code class="id-value">' + escapeHtml(v.vehicle_id) + '</code></td>' +
        '<td>' + statusControls('vehicle', v.vehicle_id, v.status,
          ['available', 'in_service', 'maintenance', 'retired'], v.bus_number) + '</td>' +
        '</tr>'
      ).join('') +
      '</tbody></table>');
  } catch (err) {
    listError('buses-list', err);
  }
}

async function loadRegistryStaff() {
  try {
    const staff = await api('/v1/staff');
    if (!Array.isArray(staff)) throw new Error('Unexpected /v1/staff response');
    if (!staff.length) {
      setListHtml('staff-list', '<p class="unknown">No people registered yet.</p>');
      return;
    }
    setListHtml('staff-list',
      '<table class="data-table"><thead><tr>' +
      '<th>Name</th><th>Role</th><th>Employee no.</th><th>Phone</th><th>Status</th>' +
      '<th>System staff ID</th><th>Change status</th>' +
      '</tr></thead><tbody>' +
      staff.map(s =>
        '<tr>' +
        '<td>' + escapeHtml(s.full_name) + '</td>' +
        '<td>' + escapeHtml(s.role) + '</td>' +
        '<td>' + escapeHtml(s.employee_number || '—') + '</td>' +
        '<td>' + escapeHtml(s.phone || '—') + '</td>' +
        '<td><span class="badge badge-' + escapeHtml(s.status) + '">' + escapeHtml(s.status) + '</span></td>' +
        '<td><code class="id-value">' + escapeHtml(s.staff_id) + '</code></td>' +
        '<td>' + statusControls('staff', s.staff_id, s.status,
          ['active', 'on_leave', 'inactive'], s.full_name) + '</td>' +
        '</tr>'
      ).join('') +
      '</tbody></table>');
  } catch (err) {
    listError('staff-list', err);
  }
}

async function loadRegistryScheduled() {
  try {
    const trips = await api('/v1/scheduled/trips');
    if (!Array.isArray(trips)) throw new Error('Unexpected /v1/scheduled/trips response');
    registryScheduledCache = trips;
    if (!trips.length) {
      setListHtml('scheduled-list', '<p class="unknown">No scheduled trips yet.</p>');
      return;
    }
    setListHtml('scheduled-list',
      '<table class="data-table"><thead><tr>' +
      '<th>Trip code</th><th>Route</th><th>Departure</th><th>Seats</th><th>Fare</th>' +
      '<th>Bus</th><th>System scheduled trip ID</th>' +
      '</tr></thead><tbody>' +
      trips.map(t =>
        '<tr>' +
        '<td>' + escapeHtml(t.trip_code || '—') + '</td>' +
        '<td>' + escapeHtml((t.origin || '—') + ' → ' + (t.destination || '—')) + '</td>' +
        '<td>' + escapeHtml(t.scheduled_start || '—') + '</td>' +
        '<td>' + escapeHtml(t.capacity) + '</td>' +
        '<td>' + escapeHtml(formatMoney(t.fare_minor, t.currency)) + '</td>' +
        '<td><code class="id-value">' + escapeHtml(t.vehicle_id) + '</code></td>' +
        '<td><code class="id-value">' + escapeHtml(t.trip_id) + '</code></td>' +
        '</tr>'
      ).join('') +
      '</tbody></table>');
  } catch (err) {
    listError('scheduled-list', err);
  }
}

async function loadRegistryAssignments() {
  try {
    const assignments = await api('/v1/assignments');
    if (!Array.isArray(assignments)) throw new Error('Unexpected /v1/assignments response');
    if (!assignments.length) {
      setListHtml('assignments-list', '<p class="unknown">No assignments yet.</p>');
      return;
    }
    setListHtml('assignments-list',
      '<table class="data-table"><thead><tr>' +
      '<th>Trip</th><th>Bus</th><th>Conductor</th><th>Driver</th><th>Type</th><th>Status</th>' +
      '<th>Assigned at</th><th>System assignment ID</th><th>Action</th>' +
      '</tr></thead><tbody>' +
      assignments.map(a => {
        const route = a.scheduled_origin || a.scheduled_destination
          ? (a.scheduled_origin || '—') + ' → ' + (a.scheduled_destination || '—')
          : null;
        return '<tr>' +
          '<td>' + (route ? escapeHtml(route) + '<br>' : '') +
          '<code class="id-value">' + escapeHtml(a.trip_id) + '</code></td>' +
          '<td>' + escapeHtml(a.bus_number || a.vehicle_id) + '</td>' +
          '<td>' + escapeHtml(a.conductor_name || '—') +
          (a.conductor_employee_number ? '<br><small>' + escapeHtml(a.conductor_employee_number) + '</small>' : '') + '</td>' +
          '<td>' + escapeHtml(a.driver_name || '—') +
          (a.driver_employee_number ? '<br><small>' + escapeHtml(a.driver_employee_number) + '</small>' : '') + '</td>' +
          '<td>' + escapeHtml(a.assignment_type) + '</td>' +
          '<td><span class="badge badge-' + escapeHtml(a.status) + '">' + escapeHtml(a.status) + '</span></td>' +
          '<td>' + escapeHtml(a.assigned_at || '—') + '</td>' +
          '<td><code class="id-value">' + escapeHtml(a.assignment_id) + '</code></td>' +
          '<td>' + (a.status === 'assigned' || a.status === 'active'
            ? '<button type="button" class="secondary small" data-release-assignment="' + escapeHtml(a.assignment_id) + '">Release</button>'
            : '—') + '</td>' +
          '</tr>';
      }).join('') +
      '</tbody></table>');
  } catch (err) {
    listError('assignments-list', err);
  }
}

async function populateRegistrySelects() {
  try {
    const vehicles = await api('/v1/vehicles');
    fillSelect('sched-vehicle', vehicles, 'vehicle_id',
      v => v.bus_number + (v.plate_number ? ' · ' + v.plate_number : ''),
      '— select a bus —');
    fillSelect('assign-vehicle', vehicles, 'vehicle_id',
      v => v.bus_number + (v.plate_number ? ' · ' + v.plate_number : ''),
      '— select a bus —');
  } catch (err) {
    // list loaders already surface errors
  }
  try {
    const conductors = await api('/v1/staff?role=conductor&status=active');
    fillSelect('assign-conductor', conductors, 'staff_id',
      s => s.full_name + (s.employee_number ? ' · ' + s.employee_number : ''),
      '— unassigned —');
  } catch (err) { /* ignore */ }
  try {
    const drivers = await api('/v1/staff?role=driver&status=active');
    fillSelect('assign-driver', drivers, 'staff_id',
      s => s.full_name + (s.employee_number ? ' · ' + s.employee_number : ''),
      '— unassigned —');
  } catch (err) { /* ignore */ }
  fillSelect('assign-scheduled-trip', registryScheduledCache, 'trip_id',
    t => (t.trip_code || 'trip') + ' · ' + (t.origin || '—') + ' → ' + (t.destination || '—') + ' · ' + (t.scheduled_start || ''),
    '— select a scheduled trip —');
}

async function refreshRegistry() {
  await loadRegistryScheduled();
  await Promise.all([
    loadRegistryBuses(),
    loadRegistryStaff(),
    loadRegistryAssignments(),
    populateRegistrySelects()
  ]);
}

function activateRegistryTab(name) {
  document.querySelectorAll('.tab-btn[data-registry-tab]').forEach(btn => {
    const active = btn.dataset.registryTab === name;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  document.querySelectorAll('.registry-panel').forEach(panel => {
    const active = panel.id === 'registry-' + name;
    panel.classList.toggle('active', active);
    panel.hidden = !active;
  });
}

function localDateTimeValue(date) {
  const pad = n => String(n).padStart(2, '0');
  return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate()) +
    'T' + pad(date.getHours()) + ':' + pad(date.getMinutes());
}

function initRegistry() {
  document.querySelectorAll('.tab-btn[data-registry-tab]').forEach(btn => {
    if (btn.dataset.bound) return;
    btn.dataset.bound = '1';
    btn.addEventListener('click', () => activateRegistryTab(btn.dataset.registryTab));
  });

  bind('bus-form', 'submit', async event => {
    event.preventDefault();
    try {
      const vehicle = await api('/v1/vehicles', {
        method: 'POST',
        body: JSON.stringify({
          bus_number: str('bus-number'),
          plate_number: str('bus-plate'),
          fleet_number: str('bus-fleet'),
          capacity: num('bus-capacity'),
          vehicle_model: str('bus-model'),
          fuel_type: str('bus-fuel')
        })
      });
      output('bus-form-output', {
        created: vehicle.bus_number,
        vehicle_id: vehicle.vehicle_id,
        note: 'System vehicle ID is generated by the backend and is read-only.'
      });
      event.target.reset();
      const capacityEl = document.getElementById('bus-capacity');
      if (capacityEl) capacityEl.value = '30';
      await refreshRegistry();
    } catch (err) {
      outputError('bus-form-output', err.message);
    }
  });

  bind('staff-form', 'submit', async event => {
    event.preventDefault();
    try {
      const staff = await api('/v1/staff', {
        method: 'POST',
        body: JSON.stringify({
          full_name: str('staff-name'),
          role: str('staff-role') || 'conductor',
          employee_number: str('staff-employee'),
          phone: str('staff-phone'),
          license_number: str('staff-license')
        })
      });
      output('staff-form-output', {
        created: staff.full_name,
        staff_id: staff.staff_id,
        role: staff.role,
        note: 'System staff ID is generated by the backend and is read-only.'
      });
      event.target.reset();
      await refreshRegistry();
    } catch (err) {
      outputError('staff-form-output', err.message);
    }
  });

  bind('scheduled-form', 'submit', async event => {
    event.preventDefault();
    try {
      const fare = num('sched-fare');
      if (fare == null) { outputError('scheduled-form-output', 'Enter a fare per seat'); return; }
      const trip = await api('/v1/scheduled/trips', {
        method: 'POST',
        body: JSON.stringify({
          vehicle_id: str('sched-vehicle'),
          origin: str('sched-origin'),
          destination: str('sched-destination'),
          scheduled_start: str('sched-start'),
          scheduled_end: str('sched-end'),
          capacity: num('sched-capacity'),
          fare_minor: Math.round(fare * 100),
          currency: str('sched-currency') || 'PHP',
          trip_code: str('sched-code')
        })
      });
      output('scheduled-form-output', {
        created: trip.trip_code,
        trip_id: trip.trip_id,
        route: (trip.origin || '') + ' → ' + (trip.destination || ''),
        fare_minor: trip.fare_minor,
        note: 'System scheduled trip ID is generated by the backend and is read-only.'
      });
      await refreshRegistry();
    } catch (err) {
      outputError('scheduled-form-output', err.message);
    }
  });

  bind('assign-type', 'change', () => {
    const scheduled = (str('assign-type') || 'scheduled') === 'scheduled';
    const schedLabel = document.getElementById('assign-scheduled-label');
    const actualLabel = document.getElementById('assign-actual-label');
    if (schedLabel) schedLabel.hidden = !scheduled;
    if (actualLabel) actualLabel.hidden = scheduled;
  });

  bind('assign-scheduled-trip', 'change', () => {
    const id = str('assign-scheduled-trip');
    if (!id) return;
    const trip = registryScheduledCache.find(t => t.trip_id === id);
    const vehicleSelect = document.getElementById('assign-vehicle');
    if (trip && vehicleSelect && trip.vehicle_id) vehicleSelect.value = trip.vehicle_id;
  });

  bind('assignment-form', 'submit', async event => {
    event.preventDefault();
    try {
      const type = str('assign-type') || 'scheduled';
      const tripId = type === 'scheduled' ? str('assign-scheduled-trip') : str('assign-actual-trip');
      if (!tripId) { outputError('assignment-form-output', 'Select or enter a trip'); return; }
      const assignment = await api('/v1/assignments', {
        method: 'POST',
        body: JSON.stringify({
          trip_id: tripId,
          vehicle_id: str('assign-vehicle'),
          conductor_id: str('assign-conductor'),
          driver_id: str('assign-driver'),
          assignment_type: type,
          notes: str('assign-notes')
        })
      });
      output('assignment-form-output', {
        assignment_id: assignment.assignment_id,
        trip_id: assignment.trip_id,
        conductor: assignment.conductor_name || 'unassigned',
        driver: assignment.driver_name || 'unassigned',
        status: assignment.status
      });
      await refreshRegistry();
    } catch (err) {
      outputError('assignment-form-output', err.message);
    }
  });

  bind('refresh-buses', 'click', loadRegistryBuses);
  bind('refresh-staff', 'click', loadRegistryStaff);
  bind('refresh-scheduled', 'click', async () => { await loadRegistryScheduled(); await populateRegistrySelects(); });
  bind('refresh-assignments', 'click', loadRegistryAssignments);

  bind('buses-list', 'click', async event => {
    const btn = event.target.closest('button[data-status-apply]');
    if (!btn) return;
    const select = btn.parentElement.querySelector('select');
    try {
      await api('/v1/vehicles/' + encodeURIComponent(btn.dataset.id) + '/status', {
        method: 'POST',
        body: JSON.stringify({ status: select.value })
      });
      await refreshRegistry();
    } catch (err) {
      outputError('bus-form-output', err.message);
    }
  });

  bind('staff-list', 'click', async event => {
    const btn = event.target.closest('button[data-status-apply]');
    if (!btn) return;
    const select = btn.parentElement.querySelector('select');
    try {
      await api('/v1/staff/' + encodeURIComponent(btn.dataset.id) + '/status', {
        method: 'POST',
        body: JSON.stringify({ status: select.value })
      });
      await refreshRegistry();
    } catch (err) {
      outputError('staff-form-output', err.message);
    }
  });

  bind('assignments-list', 'click', async event => {
    const btn = event.target.closest('button[data-release-assignment]');
    if (!btn) return;
    try {
      await api('/v1/assignments/' + encodeURIComponent(btn.dataset.releaseAssignment) + '/release', {
        method: 'POST'
      });
      await refreshRegistry();
    } catch (err) {
      outputError('assignment-form-output', err.message);
    }
  });

  const startEl = document.getElementById('sched-start');
  const endEl = document.getElementById('sched-end');
  if (startEl && !startEl.value) {
    const start = new Date(Date.now() + 24 * 60 * 60 * 1000);
    start.setHours(8, 0, 0, 0);
    startEl.value = localDateTimeValue(start);
  }
  if (endEl && !endEl.value) {
    const end = new Date(Date.now() + 24 * 60 * 60 * 1000);
    end.setHours(12, 0, 0, 0);
    endEl.value = localDateTimeValue(end);
  }

  refreshRegistry();
}
registerSection('section-registry', initRegistry);

// ============================================================================
// Boot: activate exactly one section, exactly once
// ============================================================================
activateSection(idFromHash());
console.log('Admin app ready. Sections:', Object.keys(sectionInits).join(', '));
