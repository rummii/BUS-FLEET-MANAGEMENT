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
function outputHtml(id, html) { document.getElementById(id).innerHTML = html; }

// ---------- Fleet efficiency report: numbered file tags ----------
function moneyText(minor, currency) {
  if (minor == null) return NOT_RECORDED;
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency: currency || 'PHP' }).format(Number(minor) / 100);
  } catch (e) { return (Number(minor) / 100) + ' ' + (currency || ''); }
}

function friendlyStamp(value) {
  if (!value) return NOT_RECORDED;
  const d = new Date(value);
  if (isNaN(d.getTime())) return String(value);
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });
}

function chipRow(list, dedupe) {
  const source = Array.isArray(list) ? list.filter(v => v != null && v !== '') : (list != null && list !== '' ? [list] : []);
  if (!source.length) return '<span class="unknown">None recorded</span>';
  const seen = new Set();
  const chips = [];
  for (const item of source) {
    const text = humaniseText(item);
    if (dedupe && seen.has(text)) continue;
    seen.add(text);
    chips.push('<li>' + escapeHtml(text) + '</li>');
  }
  return '<ul class="chip-row">' + chips.join('') + '</ul>';
}

function fieldsDl(pairs) {
  return '<dl class="report-grid">' + pairs.map(([label, value]) =>
    '<div class="report-item status-' + (value == null || value === '' ? 'unknown' : 'ok') + '">' +
    '<dt>' + escapeHtml(label) + '</dt><dd>' + render(value) + '</dd></div>').join('') + '</dl>';
}

function fileTag(options) {
  return '<details class="file-tag' + (options.open ? ' open' : '') + '">' +
    '<summary>' +
      '<span class="file-tag-number">' + escapeHtml(options.number) + '</span>' +
      '<span class="file-tag-title">' + escapeHtml(options.title) + '</span>' +
      (options.meta ? '<span class="file-tag-meta">' + escapeHtml(options.meta) + '</span>' : '') +
      (options.pill ? '<span class="file-tag-pill ' + escapeHtml(options.pillClass || '') + '">' + escapeHtml(options.pill) + '</span>' : '') +
    '</summary>' +
    '<div class="file-tag-body">' + options.body + '</div>' +
  '</details>';
}

function trialBalanceHtml(tb, currency) {
  if (!tb || typeof tb !== 'object') return '<p class="unknown">' + NOT_RECORDED + '</p>';
  const accounts = Array.isArray(tb.accounts) ? tb.accounts : [];
  const rows = accounts.map(a =>
    '<tr><td>' + escapeHtml(humaniseText(a.account || a.account_name || 'Account')) + '</td>' +
    '<td>' + escapeHtml(moneyText(a.debit_minor, currency)) + '</td>' +
    '<td>' + escapeHtml(moneyText(a.credit_minor, currency)) + '</td>' +
    '<td>' + escapeHtml(moneyText(a.balance_minor, currency)) + '</td></tr>').join('');
  const balancedPill = '<span class="file-tag-pill ' + (tb.balanced ? 'ok' : 'warn') + '">' +
    (tb.balanced ? 'Balanced' : 'Not balanced') + '</span>';
  return '<table class="mini-table"><thead><tr><th>Account</th><th>Debit</th><th>Credit</th><th>Balance</th></tr></thead>' +
    '<tbody>' + rows + '</tbody></table>' +
    '<div class="chip-row-line"><span class="chip-row-label">Totals</span> ' +
    escapeHtml(moneyText(tb.total_debit_minor, currency)) + ' debit · ' +
    escapeHtml(moneyText(tb.total_credit_minor, currency)) + ' credit · ' +
    escapeHtml(String(tb.currency || currency || 'currency not recorded')) + ' ' + balancedPill + '</div>';
}

function renderEfficiencyReport(data, busLabels) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) return render(data);
  const efficiency = data.efficiency || {};
  const recon = data.reconciliation || {};
  const trips = Array.isArray(efficiency.trips) ? efficiency.trips : [];
  const reconTrips = Array.isArray(recon.trip_reconciliation) ? recon.trip_reconciliation : [];
  const totals = efficiency.totals || {};
  const currency = (recon.trial_balance && recon.trial_balance.currency) || data.currency || 'PHP';
  const busFor = id => (busLabels && id && busLabels[id]) || 'Bus ID not recorded';

  let html = '<div class="report">';
  html += '<p class="report-headline">Fleet efficiency + financial control report</p>';
  html += '<ul class="chip-row meta">' +
    '<li>' + escapeHtml(humaniseText(data.report_type || 'Fleet efficiency and financial control')) + '</li>' +
    '<li>Period · ' + escapeHtml(humaniseText(data.period_days || efficiency.period_days)) + ' days</li>' +
    '<li>Generated · ' + escapeHtml(friendlyStamp(data.generated_at)) + '</li>' +
    '<li>Version ' + escapeHtml(humaniseText(data.version)) + '</li>' +
    '<li>Report ' + escapeHtml(String(data.report_id || 'id not recorded')) + '</li>' +
  '</ul>';

  // Fleet summary
  html += '<section class="report-section"><h4>Fleet summary — ' + escapeHtml(String(efficiency.trip_count != null ? efficiency.trip_count : trips.length)) + ' trip' + (Number(efficiency.trip_count) === 1 ? '' : 's') + ' in period</h4>' +
    fieldsDl([
      ['Boarding total', totals.boarding_total],
      ['Alighting total', totals.alighting_total],
      ['Revenue total', moneyText(totals.revenue_minor, currency)],
      ['Idle minutes', totals.idle_minutes],
      ['Stopover count', totals.stopover_count],
      ['Distance km', totals.distance_km],
    ]) + '</section>';

  // Trip files (numbered)
  if (trips.length) {
    html += '<h4 class="eff-h4">Trip files (' + trips.length + ')</h4>';
    html += trips.map((t, i) => {
      const title = t.route || 'Trip ' + (t.trip_id || 'id not recorded');
      const meta = busFor(t.vehicle_id) + ' · ' + (t.trip_id || 'trip id not recorded');
      const pillClass = t.conditional === 'Yes' ? 'warn' : 'ok';
      const pill = 'Revenue ' + moneyText(t.revenue_minor, currency);
      const body = fieldsDl([
        ['Bus', busFor(t.vehicle_id)],
        ['Conductor', humaniseText(t.conductor_id)],
        ['Boarding', t.boarding_total],
        ['Alighting', t.alighting_total],
        ['Occupancy start', t.occupancy_start],
        ['Occupancy end', t.occupancy_end],
        ['Capacity', t.capacity],
        ['Paying / free', (t.paying_count != null ? humaniseText(t.paying_count) : NOT_RECORDED) + ' / ' + (t.free_count != null ? humaniseText(t.free_count) : NOT_RECORDED)],
        ['Stopovers', t.stopover_count],
        ['Idle / moving minutes', (t.idle_minutes != null ? humaniseText(t.idle_minutes) : NOT_RECORDED) + ' / ' + (t.moving_minutes != null ? humaniseText(t.moving_minutes) : NOT_RECORDED)],
        ['GPS points', t.gps_point_count],
        ['Mismatch flags', Array.isArray(t.mismatch_flags) && t.mismatch_flags.length ? humaniseText(t.mismatch_flags.join(', ')) : null],
      ]) +
      '<details class="report-raw"><summary>All fields for this trip (complete record)</summary>' + render(t) + '</details>';
      return fileTag({ number: 'Trip ' + (i + 1), title, meta, pill, pillClass, body });
    }).join('');
  }

  // Reconciliation
  html += '<section class="report-section"><h4>Reconciliation — trip checks (' + reconTrips.length + ')</h4>';
  if (reconTrips.length) {
    html += reconTrips.map((r, i) => {
      const review = r.human_review_required === true || r.human_review_required === 'Yes';
      const pill = review ? 'Human review required' : 'No review required';
      const pillClass = review ? 'warn' : 'ok';
      const title = busFor(r.vehicle_id) + ' — ' + (r.trip_id || 'trip id not recorded');
      const rt = r.totals || {};
      const body = fieldsDl([
        ['Conductor', humaniseText(r.conductor_id)],
        ['Capacity', r.capacity],
        ['Boarding total', rt.boarding_total],
        ['Alighting total', rt.alighting_total],
        ['Paying total', rt.paying_total],
        ['Revenue total', moneyText(rt.revenue_minor_total, currency)],
        ['Conductor reported', moneyText(r.conductor_reported_revenue_minor, currency)],
        ['Remitted cash', moneyText(r.remitted_cash_minor, currency)],
        ['Variance', moneyText(r.revenue_variance_minor, currency)],
        ['Revenue status', r.revenue_status],
      ]) +
      '<p class="chip-row-label">Mismatch flags</p>' + chipRow(r.mismatch_flags, true) +
      '<p class="chip-row-label">Unknowns</p>' + chipRow(r.unknowns, true) +
      '<details class="report-raw"><summary>All fields for this trip check (complete record)</summary>' + render(r) + '</details>';
      return fileTag({ number: 'Check ' + (i + 1), title, pill, pillClass, body });
    }).join('');
  } else {
    html += '<p class="unknown">No trip reconciliation recorded.</p>';
  }
  html += '</section>';

  // Trial balance
  html += '<section class="report-section"><h4>Trial balance</h4>' + trialBalanceHtml(recon.trial_balance, currency) + '</section>';

  // Verified expenses + exceptions
  html += '<section class="report-section"><h4>Verified expenses + exceptions</h4>' +
    fieldsDl([
      ['Verified fuel expense', moneyText(data.verified_fuel_expense_minor, currency)],
      ['Verified maintenance expense', moneyText(data.verified_maintenance_expense_minor, currency)],
      ['Verified invoice total', moneyText(data.verified_invoice_total_minor, currency)],
      ['Trip reconciliation exceptions', recon.trip_reconciliation_exception_count],
      ['Verified fuel records', recon.verified_fuel_record_count],
    ]) + '</section>';

  // Flags
  html += '<section class="report-section"><h4>Unknowns, flags + recommendations</h4>' +
    '<p class="chip-row-label">Unknowns (deduplicated for display; raw list kept below)</p>' + chipRow(data.unknowns, true) +
    '<p class="chip-row-label">Mismatch flags</p>' + chipRow(data.mismatch_flags, true) +
    '<p class="chip-row-label">Contradictions</p>' + chipRow(data.contradictions, true) +
    '<p class="chip-row-label">Recommendations (conditional — verify before acting)</p>' +
    (Array.isArray(data.recommendations) && data.recommendations.length
      ? '<ol class="rec-list">' + data.recommendations.map(r =>
          '<li>' + escapeHtml(humaniseText(r.action || r.recommendation || JSON.stringify(r))) +
          ' <span class="report-hint">(conditional: ' + escapeHtml(humaniseText(r.conditional)) + ' · evidence required: ' + escapeHtml(humaniseText(r.evidence_required)) + ')</span></li>'
        ).join('') + '</ol>'
      : '<span class="unknown">None recorded</span>') +
    '</section>';

  // Financial controls + review
  html += '<section class="report-section"><h4>Financial controls</h4>' + render(data.financial_controls || null) + '</section>';
  html += '<section class="report-section"><h4>Review</h4>' + render(data.review || null) + '</section>';
  if (data.maintenance_attention) html += '<section class="report-section"><h4>Maintenance attention</h4>' + render(data.maintenance_attention) + '</section>';
  if (data.disclaimer) html += '<p class="report-disclaimer">' + escapeHtml(String(data.disclaimer)) + '</p>';
  html += renderRaw(data, 'Technical details (full raw report)');
  html += '</div>';
  return html;
}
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
document.getElementById('ai-fleet').addEventListener('click', async () => { try { let busLabels = {}; try { const vehicles = await api('/v1/vehicles'); if (Array.isArray(vehicles)) for (const v of vehicles) if (v && v.vehicle_id) busLabels[v.vehicle_id] = v.bus_number || v.fleet_number || v.vehicle_id; } catch (e) { /* labels optional */ } outputHtml('ai-output', renderEfficiencyReport(await api('/v1/efficiency/reports/draft', { method: 'POST', body: JSON.stringify({ period_days: 30 }) }), busLabels)); } catch (e) { showError('ai-output', e); } });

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
