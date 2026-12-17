const API = '';
let currentRole = 'mechanic';
const headers = () => ({ 'Content-Type': 'application/json', 'X-Role': currentRole, 'X-Actor': currentRole + '-test' });
async function api(path, options = {}) {
  const response = await fetch(API + path, { ...options, headers: { ...headers(), ...(options.headers || {}) } });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    let message;
    if (typeof body.detail === 'string') {
      message = body.detail;
    } else if (Array.isArray(body.detail)) {
      message = body.detail.map(d => {
        const field = Array.isArray(d.loc) && d.loc.length ? d.loc[d.loc.length - 1] + ': ' : '';
        return field + String(d.msg || JSON.stringify(d)).replace(/^Value error, /, '');
      }).join('; ');
    } else {
      message = JSON.stringify(body.detail || body);
    }
    throw new Error(message);
  }
  return body;
}
function escapeHtml(value) { return String(value == null ? '' : value).replace(/[&<>'"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[c])); }

const NOT_RECORDED = 'Not recorded';
const REPORT_STATUS_LABELS = {
  draft: 'Draft — assistive AI, not verified',
  needs_review: 'Draft — assistive AI, awaiting review',
  corrected_draft: 'Corrected draft — awaiting re-review',
  final: 'Final — human reviewed and approved'
};
const REPORT_EXTRA_TITLES = {
  unknowns: 'Unknown fields (not zero)',
  mismatch_flags: 'Mismatch flags',
  contradictions: 'Contradictions and review flags',
  recommendations: 'Recommendations (conditional — verify before acting)',
  conditional_causes: 'Conditional causes (investigate, not conclusions)',
  audit_questions: 'Audit questions',
  stopovers: 'Stopovers'
};
const REPORT_INTERNAL_KEYS = new Set([
  'headline', 'status', 'sections', 'findings', 'notes', 'disclaimer', 'raw',
  'period_days', 'trip_id', 'report_id', 'version', 'generated_at', 'currency'
]);

function humaniseKey(key) {
  const text = String(key == null ? '' : key).replace(/_/g, ' ').trim();
  if (!text) return '';
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function humaniseText(value) {
  if (value == null || value === '') return NOT_RECORDED;
  const text = String(value);
  if (/^(unknown|not_recorded|none)$/i.test(text.trim())) return NOT_RECORDED;
  if (REPORT_STATUS_LABELS[text]) return REPORT_STATUS_LABELS[text];
  if (/^[a-z0-9]+(_[a-z0-9]+)+$/.test(text)) {
    const spaced = text.replace(/_/g, ' ');
    return spaced.charAt(0).toUpperCase() + spaced.slice(1);
  }
  return text;
}

function isShapedReport(value) {
  return Boolean(value && typeof value === 'object' && !Array.isArray(value) &&
    Array.isArray(value.sections) &&
    value.sections.every(s => s && typeof s === 'object' && Array.isArray(s.items)));
}

function renderRaw(raw, title) {
  if (raw === undefined) return '';
  let text;
  try { text = JSON.stringify(raw, null, 2); } catch (e) { text = String(raw); }
  return '<details class="report-raw"><summary>' + escapeHtml(title || 'Technical details (raw records)') +
    '</summary><pre>' + escapeHtml(text) + '</pre></details>';
}

function renderFindings(findings) {
  if (!Array.isArray(findings) || !findings.length) return '';
  return '<ul class="report-findings">' + findings.map(f => {
    const message = typeof f === 'string'
      ? f
      : (f && typeof f === 'object' ? (f.message || f.label || JSON.stringify(f)) : String(f));
    const severity = f && typeof f === 'object' && f.severity ? String(f.severity).toLowerCase() : 'info';
    return '<li class="finding severity-' + escapeHtml(severity) + '">' + escapeHtml(message) + '</li>';
  }).join('') + '</ul>';
}

function renderReportItem(item) {
  const status = item.status || 'ok';
  const display = item.display == null || item.display === '' ? NOT_RECORDED : humaniseText(item.display);
  const hint = item.hint ? '<span class="report-hint">' + escapeHtml(String(item.hint)) + '</span>' : '';
  return '<div class="report-item status-' + escapeHtml(status) + '">' +
    '<dt>' + escapeHtml(item.label || 'Item') + '</dt>' +
    '<dd><span class="report-value">' + escapeHtml(display) + '</span>' + hint + '</dd></div>';
}

function renderReportItems(items) {
  return Array.isArray(items) && items.length
    ? '<dl class="report-grid">' + items.map(renderReportItem).join('') + '</dl>'
    : '<p class="unknown">' + NOT_RECORDED + '</p>';
}

function renderReportSubsections(children) {
  if (!Array.isArray(children) || !children.length) return '';
  return children.map(child =>
    '<section class="report-subsection status-' + escapeHtml(child.status || 'ok') + '">' +
    '<h5>' + escapeHtml(child.title || 'Details') + '</h5>' +
    renderReportItems(child.items) +
    '</section>'
  ).join('');
}

function renderReportSection(section) {
  const body = renderReportItems(section.items) + renderReportSubsections(section.children);
  if (section.collapsible) {
    const badge = section.badge ? '<span class="report-badge">' + escapeHtml(String(section.badge)) + '</span>' : '';
    return '<details class="report-section report-collapsible status-' + escapeHtml(section.status || 'ok') + '">' +
      '<summary><span class="report-collapsible-title">' + escapeHtml(section.title || 'Details') + '</span>' + badge + '</summary>' +
      '<div class="report-collapsible-body">' + body + '</div></details>';
  }
  return '<section class="report-section"><h4>' + escapeHtml(section.title || 'Details') + '</h4>' + body + '</section>';
}

function renderReport(report) {
  let html = '<div class="report">';
  if (report.headline) html += '<p class="report-headline">' + escapeHtml(report.headline) + '</p>';
  if (report.status) {
    const label = typeof report.status === 'object'
      ? (report.status.label || humaniseText(report.status.key))
      : humaniseText(report.status);
    html += '<p class="report-status">' + escapeHtml(label) + '</p>';
  }
  html += renderFindings(report.findings);
  html += report.sections.map(renderReportSection).join('');
  Object.entries(report).forEach(([key, value]) => {
    if (REPORT_INTERNAL_KEYS.has(key)) return;
    if (value == null || (Array.isArray(value) && !value.length)) return;
    html += '<section class="report-extra"><h4>' + escapeHtml(REPORT_EXTRA_TITLES[key] || humaniseKey(key)) +
      '</h4>' + render(value) + '</section>';
  });
  if (Array.isArray(report.notes) && report.notes.length) {
    html += '<details class="report-raw"><summary>Reading notes</summary><ul class="report-notes">' +
      report.notes.map(n => '<li>' + escapeHtml(String(n)) + '</li>').join('') + '</ul></details>';
  }
  if (report.disclaimer) html += '<p class="report-disclaimer">' + escapeHtml(String(report.disclaimer)) + '</p>';
  html += renderRaw(report.raw, 'Technical details (raw records)');
  html += '</div>';
  return html;
}

function renderObject(value) {
  const entries = Object.entries(value);
  if (!entries.length) return '<span class="unknown">' + NOT_RECORDED + '</span>';
  const rows = entries.filter(([key]) => key !== 'raw');
  let html = '<dl class="record-fields">' + rows.map(([key, item]) =>
    '<dt>' + escapeHtml(humaniseKey(key)) + '</dt><dd>' + render(item) + '</dd>'
  ).join('') + '</dl>';
  if (Object.prototype.hasOwnProperty.call(value, 'raw')) {
    html += renderRaw(value.raw, 'Technical details (raw records)');
  }
  return html;
}

function render(value) {
  if (value == null || value === '') return '<span class="unknown">' + NOT_RECORDED + '</span>';
  if (typeof value === 'boolean') return '<span>' + (value ? 'Yes' : 'No') + '</span>';
  if (typeof value === 'number') return '<span>' + escapeHtml(value) + '</span>';
  if (typeof value === 'string') return '<span>' + escapeHtml(humaniseText(value)) + '</span>';
  if (Array.isArray(value)) {
    if (!value.length) return '<span class="unknown">None recorded</span>';
    if (value.every(v => v == null || typeof v !== 'object')) {
      return '<ul class="plain-list">' + value.map(v => '<li>' + render(v) + '</li>').join('') + '</ul>';
    }
    return '<ol class="record-list">' + value.map(v => '<li>' + render(v) + '</li>').join('') + '</ol>';
  }
  if (isShapedReport(value)) return renderReport(value);
  return renderObject(value);
}
function output(id, value) { document.getElementById(id).innerHTML = render(value); }
function showError(id, error) { document.getElementById(id).innerHTML = '<p class="error"><strong>Error:</strong> ' + escapeHtml(error && error.message ? error.message : String(error)) + '</p>'; }
function num(id) { const el = document.getElementById(id); if (!el) return null; const value = el.value; return value === '' ? null : Number(value); }
function str(id) { const el = document.getElementById(id); if (!el) return null; const value = el.value.trim(); return value || null; }
function csv(id) { const el = document.getElementById(id); return (el ? el.value : '').split(',').map(v => v.trim()).filter(Boolean); }
function json(id, fallback = []) { const el = document.getElementById(id); try { return JSON.parse((el && el.value) || JSON.stringify(fallback)); } catch { return fallback; } }

// Tab switching
document.querySelectorAll('.tab-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('tab-' + btn.dataset.tab).classList.add('active');
  });
});

// ---------- Compact dashboard formatters ----------

function compactWorkOrders(orders) {
  if (!Array.isArray(orders) || !orders.length) return { sections: [] };
  return {
    sections: [{
      title: 'Work Orders (' + orders.length + ')',
      collapsible: true,
      items: [],
      children: orders.map(wo => ({
        title: wo.title || 'Not recorded',
        status: wo.safety_critical ? 'critical' : (wo.status === 'completed' ? 'ok' : 'warning'),
        collapsible: true,
        items: [
          { label: 'Work order', value: wo.work_order_id || 'Not recorded' },
          { label: 'Status', value: humaniseText(wo.status || 'Not recorded') },
          { label: 'Vehicle', value: wo.vehicle_id || 'Not recorded' },
          { label: 'Component', value: wo.component_id || 'Not recorded' },
          { label: 'Type', value: humaniseText(wo.service_type || 'Not recorded') },
          { label: 'Priority', value: humaniseText(wo.priority || 'Not recorded') },
          { label: 'Safety critical', value: wo.safety_critical ? 'Yes' : 'No' },
          { label: 'Assigned to', value: wo.assigned_to || 'Not recorded' },
          { label: 'Vendor', value: wo.vendor || 'Not recorded' },
          { label: 'Estimated cost', value: wo.estimated_cost_minor == null ? 'Not recorded' : wo.estimated_cost_minor + ' minor units' },
          { label: 'Actual cost', value: wo.actual_cost_minor == null ? 'Not recorded' : wo.actual_cost_minor + ' minor units' },
          { label: 'Created by', value: wo.created_by || 'Not recorded' },
          { label: 'Approved by', value: wo.approved_by || 'Not recorded' },
          { label: 'Created at', value: wo.created_at || 'Not recorded' },
        ]
      }))
    }]
  };
}

function compactInvoices(invoices) {
  if (!Array.isArray(invoices) || !invoices.length) return { sections: [] };
  return {
    sections: [{
      title: 'Invoices (' + invoices.length + ')',
      collapsible: true,
      items: [],
      children: invoices.map(inv => ({
        title: inv.invoice_number || 'Not recorded',
        status: inv.verified ? 'ok' : 'warning',
        collapsible: true,
        items: [
          { label: 'Invoice', value: inv.invoice_id || 'Not recorded' },
          { label: 'Vendor', value: inv.vendor || 'Not recorded' },
          { label: 'Date', value: inv.invoice_date || 'Not recorded' },
          { label: 'Amount', value: inv.amount_minor == null ? 'Not recorded' : inv.amount_minor + ' minor units' },
          { label: 'Total', value: inv.total_minor == null ? 'Not recorded' : inv.total_minor + ' minor units' },
          { label: 'Currency', value: inv.currency || 'Not recorded' },
          { label: 'Vehicle', value: inv.vehicle_id || 'Not recorded' },
          { label: 'Work order', value: inv.work_order_id || 'Not recorded' },
          { label: 'Verified', value: inv.verified ? 'Yes' : 'No' },
          { label: 'Payment status', value: humaniseText(inv.payment_status || 'Not recorded') },
          { label: 'Created by', value: inv.created_by || 'Not recorded' },
        ]
      }))
    }]
  };
}

// ---------- Dashboard ----------
document.getElementById('refresh-dashboard').addEventListener('click', async () => { try { const [efficiency, exceptions, reconciliation, workOrders, invoices] = await Promise.all([api('/v1/efficiency/reports'), api('/v1/maintenance/exceptions'), api('/v1/financial-controls'), api('/v1/maintenance/work-orders?limit=10'), api('/v1/maintenance/invoices?limit=10')]); output('dashboard-output', { efficiency: efficiency, exceptions: exceptions, reconciliation: reconciliation, work_orders: compactWorkOrders(workOrders), invoices: compactInvoices(invoices) }); } catch (e) { showError('dashboard-output', e); } });
document.getElementById('load-vehicles').addEventListener('click', async () => { try { output('vehicles-output', await api('/v1/vehicles')); } catch (e) { showError('vehicles-output', e); } });

// ---------- Components ----------
document.getElementById('component-form').addEventListener('submit', async e => { e.preventDefault(); try { const result = await api('/v1/maintenance/components', { method: 'POST', body: JSON.stringify({ vehicle_id: document.getElementById('vehicle-id').value.trim(), component_type: document.getElementById('component-type').value, name: str('component-name'), position: str('position'), serial_number: str('serial'), installed_at: str('installed-at'), installation_odometer: num('installation-odometer'), next_due_at: str('next-due-at'), next_due_odometer: num('next-due-odometer'), service_interval_km: num('interval-km'), service_interval_days: num('interval-days'), condition_status: document.getElementById('condition').value, inspection_required: document.getElementById('inspection-required').checked, safety_critical: document.getElementById('safety-critical').checked, priority: document.getElementById('priority').value, policy_source: str('policy-source') || 'operator', policy_version: str('policy-version'), expected_life_km: num('expected-life') }) }); output('component-output', result); document.getElementById('history-component-id').value = result.component_id; document.getElementById('service-component-id').value = result.component_id; document.getElementById('work-component-id').value = result.component_id; } catch (e) { showError('component-output', e); } });

// ---------- Service events ----------
document.getElementById('service-form').addEventListener('submit', async e => {
  e.preventDefault();
  try {
    const body = {
      vehicle_id: document.getElementById('service-vehicle-id').value,
      component_id: str('service-component-id'),
      service_type: document.getElementById('service-type').value,
      service_name: str('service-name'),
      performed_at: str('performed-at'),
      odometer: num('service-odometer'),
      engine_hours: num('engine-hours'),
      mechanic_id: str('mechanic'),
      vendor: str('vendor'),
      condition_before: str('condition-before'),
      condition_after: str('condition-after'),
      measured_value: num('measured-value'),
      parts: json('parts-json'),
      parts_cost_minor: num('parts-cost'),
      labor_cost_minor: num('labor-cost'),
      total_cost_minor: num('total-cost'),
      evidence_ids: csv('service-evidence'),
      verified: document.getElementById('service-verified').checked,
      next_due_at: str('service-next-due-at'),
      next_due_odometer: num('service-next-due-odometer'),
    };
    const result = await api('/v1/maintenance/service-events', { method: 'POST', body: JSON.stringify(body) });
    output('service-output', result);
  } catch (e) { showError('service-output', e); }
});

document.getElementById('load-roster').addEventListener('click', async () => { try { output('roster-output', await api('/v1/maintenance/service-roster')); } catch (e) { showError('roster-output', e); } });
document.getElementById('load-component-history').addEventListener('click', async () => { try { output('roster-output', { history: await api('/v1/maintenance/components/' + encodeURIComponent(document.getElementById('history-component-id').value) + '/history'), conditional_life: await api('/v1/maintenance/components/' + encodeURIComponent(document.getElementById('history-component-id').value) + '/conditional-life') }); } catch (e) { showError('roster-output', e); } });

// ---------- Work orders ----------
document.getElementById('work-order-form').addEventListener('submit', async e => { e.preventDefault(); try { const result = await api('/v1/maintenance/work-orders', { method: 'POST', body: JSON.stringify({ vehicle_id: document.getElementById('work-vehicle-id').value, component_id: str('work-component-id'), title: document.getElementById('work-title').value, service_type: document.getElementById('work-type').value, priority: document.getElementById('work-priority').value, safety_critical: document.getElementById('work-safety').checked, estimated_cost_minor: num('work-estimated'), assigned_to: str('work-assigned'), vendor: str('work-vendor') }) }); output('work-output', result); document.getElementById('work-order-id').value = result.work_order_id; } catch (e) { showError('work-output', e); } });
function workPath(action) { return '/v1/maintenance/work-orders/' + encodeURIComponent(document.getElementById('work-order-id').value) + '/' + action; }
document.getElementById('approve-work').addEventListener('click', async () => { try { output('work-output', await api(workPath('approve'), { method: 'POST', headers: { 'X-Role': 'fleet_manager' }, body: JSON.stringify({ approved_by: 'fleet-manager-test', notes: 'reviewed evidence + safety + cost + policy' }) })); } catch (e) { showError('work-output', e); } });
document.getElementById('schedule-work').addEventListener('click', async () => { try { output('work-output', await api(workPath('schedule'), { method: 'POST', body: '{}' })); } catch (e) { showError('work-output', e); } });
document.getElementById('start-work').addEventListener('click', async () => { try { output('work-output', await api(workPath('start'), { method: 'POST', body: '{}' })); } catch (e) { showError('work-output', e); } });
document.getElementById('complete-work').addEventListener('click', async () => { const actual = prompt('Actual cost in integer minor units, e.g. 170000 (leave blank if unknown)'); const invoice = prompt('Invoice ID, e.g. invoice-1234abcd (leave blank if none)'); try { output('work-output', await api(workPath('complete'), { method: 'POST', headers: { 'X-Role': 'fleet_manager' }, body: JSON.stringify({ approved_by: 'fleet-manager-test', actual_cost_minor: actual === null || actual === '' ? null : Number(actual), invoice_id: invoice || null, notes: 'condition after + evidence + correction + review' }) })); } catch (e) { showError('work-output', e); } });
document.getElementById('defer-work').addEventListener('click', async () => { try { output('work-output', await api(workPath('defer'), { method: 'POST', body: JSON.stringify({ notes: prompt('Defer reason + reschedule condition + safety + review (e.g. part on order; review 2026-12-20)') || 'deferred' }) })); } catch (e) { showError('work-output', e); } });
document.getElementById('cancel-work').addEventListener('click', async () => { try { output('work-output', await api(workPath('cancel'), { method: 'POST', body: JSON.stringify({ notes: prompt('Cancel reason + safety + review (e.g. duplicate request)') || 'cancelled' }) })); } catch (e) { showError('work-output', e); } });

// ---------- Fuel ----------
document.getElementById('fuel-form').addEventListener('submit', async e => { e.preventDefault(); try { output('invoice-output', await api('/v1/maintenance/fuel', { method: 'POST', body: JSON.stringify({ vehicle_id: document.getElementById('fuel-vehicle-id').value, quantity: num('fuel-quantity'), total_minor: num('fuel-total'), odometer: num('fuel-odometer'), vendor: str('fuel-vendor'), receipt_reference: str('fuel-receipt'), source_document: str('fuel-source-document'), verified: document.getElementById('fuel-verified').checked }) })); } catch (e) { showError('invoice-output', e); } });

// ---------- Invoices ----------
document.getElementById('invoice-form').addEventListener('submit', async e => { e.preventDefault(); try { const result = await api('/v1/maintenance/invoices', { method: 'POST', body: JSON.stringify({ vendor: document.getElementById('invoice-vendor').value, invoice_number: document.getElementById('invoice-number').value, invoice_date: document.getElementById('invoice-date').value, amount_minor: num('invoice-amount'), tax_minor: num('invoice-tax') || 0, discount_minor: num('invoice-discount') || 0, total_minor: num('invoice-total'), vehicle_id: str('invoice-vehicle'), component_id: str('invoice-component'), work_order_id: str('invoice-work-order'), receipt_reference: str('invoice-receipt'), source_document: str('invoice-source') }) }); output('invoice-output', result); document.getElementById('invoice-id').value = result.invoice_id; } catch (e) { showError('invoice-output', e); } });
document.getElementById('verify-invoice').addEventListener('click', async () => { try { output('invoice-output', await api('/v1/maintenance/invoices/' + encodeURIComponent(document.getElementById('invoice-id').value) + '/verify', { method: 'POST', headers: { 'X-Role': 'finance' }, body: JSON.stringify({ verified_by: 'finance-test', approved_by: 'fleet-manager-test', payment_status: 'unpaid', reconciliation_status: 'reconciliation_pending' }) })); } catch (e) { showError('invoice-output', e); } });
document.getElementById('post-invoice').addEventListener('click', async () => { try { output('invoice-output', await api('/v1/accounting/invoices/' + encodeURIComponent(document.getElementById('invoice-id').value) + '/post', { method: 'POST', headers: { 'X-Role': 'finance' }, body: '{}' })); } catch (e) { showError('invoice-output', e); } });

// ---------- Financial ----------
document.getElementById('load-financial').addEventListener('click', async () => { try { output('financial-output', await api('/v1/financial-controls')); } catch (e) { showError('financial-output', e); } });

// ---------- AI ----------
document.getElementById('ai-maintenance').addEventListener('click', async () => { try { const vehicle = str('ai-vehicle-id'); output('ai-output', await api('/v1/maintenance/ai-report' + (vehicle ? '?vehicle_id=' + encodeURIComponent(vehicle) : ''), { method: 'POST', body: '{}' })); } catch (e) { showError('ai-output', e); } });
document.getElementById('ai-fleet').addEventListener('click', async () => { try { output('ai-output', await api('/v1/efficiency/reports/draft', { method: 'POST', body: JSON.stringify({ period_days: 30 }) })); } catch (e) { showError('ai-output', e); } });

// ---------- Maintenance plan ----------
document.getElementById('maintenance-plan-form').addEventListener('submit', async e => {
  e.preventDefault();
  try {
    const vid = str('plan-vehicle-id');
    const result = await api('/v1/vehicles/' + vid + '/maintenance-plan', {
      method: 'POST',
      body: JSON.stringify({
        bus_type: document.getElementById('plan-bus-type').value,
        manufacturer: str('plan-manufacturer'),
        model: str('plan-model'),
        year: num('plan-year'),
        current_odometer_km: num('plan-current-odometer'),
        current_engine_hours: num('plan-current-engine-hours'),
        last_service_at: str('plan-last-service-at'),
        last_service_odometer_km: num('plan-last-service-odometer'),
        last_service_engine_hours: num('plan-last-service-engine-hours'),
        oil_change_interval_km: num('plan-oil-change-interval-km'),
        service_interval_km: num('plan-service-interval-km'),
        tire_rotation_interval_km: num('plan-tire-rotation-interval-km'),
        brake_inspection_interval_km: num('plan-brake-inspection-interval-km'),
        notes: str('plan-notes')
      })
    });
    output('maintenance-plan-output', result);
  } catch (e) { showError('maintenance-plan-output', e); }
});

// ---------- Service reminders ----------
async function loadReminders() {
  const vehicle = str('reminder-vehicle-id');
  const status = str('reminder-status');
  const type = str('reminder-type');
  const params = new URLSearchParams();
  if (vehicle) params.set('vehicle_id', vehicle);
  if (status) params.set('status', status);
  if (type) params.set('reminder_type', type);
  try {
    output('reminders-output', await api('/v1/vehicles/' + vehicle + '/maintenance-reminders' + (params.toString() ? '?' + params.toString() : '')));
  } catch (e) {
    try { output('reminders-output', await api('/v1/fleet/maintenance-reminders' + (params.toString() ? '?' + params.toString() : ''))); }
    catch (e2) { showError('reminders-output', e2); }
  }
}
document.getElementById('load-reminders').addEventListener('click', loadReminders);
document.getElementById('load-reminders').click();
