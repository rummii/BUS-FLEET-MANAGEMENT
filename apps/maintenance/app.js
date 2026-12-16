const API = '';
let currentRole = 'mechanic';
const headers = () => ({ 'Content-Type': 'application/json', 'X-Role': currentRole, 'X-Actor': currentRole + '-test' });
async function api(path, options = {}) { const response = await fetch(API + path, { ...options, headers: { ...headers(), ...(options.headers || {}) } }); const body = await response.json().catch(() => ({})); if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || body)); return body; }
function escapeHtml(value) { return String(value).replace(/[&<>'"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[c])); }
function render(value) { if (value == null) return '<p class="unknown">Unknown / no verified data; not zero</p>'; if (Array.isArray(value)) return value.length ? '<ul>' + value.map(render).map(v => '<li>' + v + '</li>').join('') + '</ul>' : '<p class="unknown">No verified + conditional + unknown records</p>'; if (typeof value === 'object') return '<dl>' + Object.entries(value).map(([k, v]) => '<dt>' + escapeHtml(k) + '</dt><dd>' + render(v) + '</dd>').join('') + '</dl>'; return '<span>' + escapeHtml(value) + '</span>'; }
function output(id, value) { document.getElementById(id).innerHTML = render(value); }
function showError(id, error) { output(id, { error: error.message, no_silent_correction: true, human_review_required: true }); }
function num(id) { const value = document.getElementById(id).value; return value === '' ? null : Number(value); }
function str(id) { const value = document.getElementById(id).value.trim(); return value || null; }
function csv(id) { return (str(id) || '').split(',').map(v => v.trim()).filter(Boolean); }
function json(id, fallback = []) { try { return JSON.parse(document.getElementById(id).value || JSON.stringify(fallback)); } catch { return fallback; } }

// Tab switching
document.querySelectorAll('.tab-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('tab-' + btn.dataset.tab).classList.add('active');
  });
});

// ---------- Dashboard ----------
document.getElementById('refresh-dashboard').addEventListener('click', async () => { try { output('dashboard-output', { efficiency: await api('/v1/efficiency/reports'), exceptions: await api('/v1/maintenance/exceptions'), reconciliation: await api('/v1/financial-controls'), work_orders: await api('/v1/maintenance/work-orders'), invoices: await api('/v1/maintenance/invoices') }); } catch (e) { showError('dashboard-output', e); } });
document.getElementById('load-vehicles').addEventListener('click', async () => { try { output('vehicles-output', await api('/v1/vehicles')); } catch (e) { showError('vehicles-output', e); } });

// ---------- Components ----------
document.getElementById('component-form').addEventListener('submit', async e => { e.preventDefault(); try { const result = await api('/v1/maintenance/components', { method: 'POST', body: JSON.stringify({ vehicle_id: document.getElementById('vehicle-id').value, component_type: document.getElementById('component-type').value, name: str('component-name'), position: str('position'), serial_number: str('serial'), installed_at: str('installed-at'), installation_odometer: num('installation-odometer'), next_due_at: str('next-due-at'), next_due_odometer: num('next-due-odometer'), service_interval_km: num('interval-km'), service_interval_days: num('interval-days'), condition_status: document.getElementById('condition').value, inspection_required: document.getElementById('inspection-required').checked, safety_critical: document.getElementById('safety-critical').checked, priority: document.getElementById('priority').value, policy_source: str('policy-source') || 'operator', policy_version: str('policy-version'), expected_life_km: num('expected-life') }) }); output('service-output', result); document.getElementById('history-component-id').value = result.component_id; document.getElementById('service-component-id').value = result.component_id; document.getElementById('work-component-id').value = result.component_id; } catch (e) { showError('service-output', e); } });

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
document.getElementById('complete-work').addEventListener('click', async () => { const actual = prompt('Actual cost in integer minor units (leave blank if unknown)'); const invoice = prompt('Invoice ID (leave blank if none)'); try { output('work-output', await api(workPath('complete'), { method: 'POST', headers: { 'X-Role': 'fleet_manager' }, body: JSON.stringify({ approved_by: 'fleet-manager-test', actual_cost_minor: actual === null || actual === '' ? null : Number(actual), invoice_id: invoice || null, notes: 'condition after + evidence + correction + review' }) })); } catch (e) { showError('work-output', e); } });
document.getElementById('defer-work').addEventListener('click', async () => { try { output('work-output', await api(workPath('defer'), { method: 'POST', body: JSON.stringify({ notes: prompt('Defer reason + reschedule condition + safety + review') || 'deferred' }) })); } catch (e) { showError('work-output', e); } });
document.getElementById('cancel-work').addEventListener('click', async () => { try { output('work-output', await api(workPath('cancel'), { method: 'POST', body: JSON.stringify({ notes: prompt('Cancel reason + safety + review') || 'cancelled' }) })); } catch (e) { showError('work-output', e); } });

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
