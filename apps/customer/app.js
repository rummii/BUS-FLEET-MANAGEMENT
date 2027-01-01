const API = '';
const HEADERS = { 'Content-Type': 'application/json', 'X-Role': 'customer', 'X-Actor': 'customer-test' };

let bookingStep = 'trip'; // trip | passenger | payment | confirmed
let trips = [];
let selectedTrip = null;
let selectedSeat = null;
let seatAvailability = null;
let pickup = '';
let dropoff = '';
let reservation = null;
let confirmation = null;
let bookingLoading = false;
let bookingError = '';
let paymentReference = '';

async function api(path, options = {}) {
  const response = await fetch(API + path, { ...options, headers: { ...HEADERS, ...(options.headers || {}) } });
  const body = await response.json().catch(() => ({ detail: response.statusText }));
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || body));
  return body;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>'"]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[ch]));
}

function render(target, value) {
  const element = document.getElementById(target);
  if (value && typeof value === 'object') element.innerHTML = renderObject(value);
  else element.textContent = value || '';
}

function renderObject(value) {
  if (value === null || value === undefined) return '<p class="unknown">Unknown / no verified data; not zero</p>';
  if (Array.isArray(value)) return value.length ? '<ul>' + value.map(item => '<li>' + renderObject(item) + '</li>').join('') + '</ul>' : '<p class="unknown">None recorded; unknown is not zero.</p>';
  if (typeof value === 'object') return '<dl>' + Object.entries(value).map(([key, val]) => '<dt>' + escapeHtml(key) + '</dt><dd>' + renderObject(val) + '</dd>').join('') + '</dl>';
  return '<span>' + escapeHtml(String(value)) + '</span>';
}

function money(minor, currency = 'USD') {
  const amount = Number(minor || 0) / 100;
  try { return new Intl.NumberFormat(undefined, { style: 'currency', currency }).format(amount); }
  catch { return (minor || 0) + ' minor units'; }
}

function formatTime(value) {
  if (!value) return 'Unknown';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return escapeHtml(value);
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function formatShortDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleDateString(undefined, { weekday: 'short', day: '2-digit', month: 'short' });
}

function localDateString(date = new Date()) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function toInputDate(value) {
  if (!value) return '';
  const raw = String(value);
  if (/^\d{4}-\d{2}-\d{2}/.test(raw)) return raw.slice(0, 10);
  const parsed = new Date(raw);
  return Number.isNaN(parsed.getTime()) ? '' : localDateString(parsed);
}

function setBookingMessage(message, isError = false) {
  const target = document.getElementById('booking-message');
  target.textContent = message || '';
  target.classList.toggle('error', Boolean(isError));
}

function setBookingError(message) {
  const target = document.getElementById('booking-error');
  target.textContent = message || '';
  target.hidden = !message;
}

function renderBookingSteps(current) {
  const currentOrder = ['trip', 'passenger', 'payment', 'confirmed'].indexOf(current);
  const confirmed = current === 'confirmed';
  document.querySelectorAll('#booking-steps [data-step]').forEach(item => {
    const itemOrder = ['trip', 'passenger', 'payment'].indexOf(item.dataset.step);
    item.classList.toggle('done', confirmed || itemOrder < currentOrder);
    item.classList.toggle('active', !confirmed && itemOrder === currentOrder);
    if (!confirmed && itemOrder === currentOrder) item.setAttribute('aria-current', 'step');
    else item.removeAttribute('aria-current');
  });
}

function renderTripResults() {
  const target = document.getElementById('trip-results');
  if (bookingLoading) {
    target.innerHTML = '<div class="skeleton-list" aria-busy="true"><div class="skeleton trip-skeleton"></div><div class="skeleton trip-skeleton"></div></div>';
    return;
  }
  if (bookingError) {
    target.innerHTML = '<div class="inline-error" role="alert"><p class="title-4">Trip search failed</p><p class="body-5">' + escapeHtml(bookingError) + '</p><button type="button" class="button-md button-secondary" id="retry-search">Try search again</button></div>';
    document.getElementById('retry-search').addEventListener('click', searchTrips);
    return;
  }
  if (!trips.length) {
    target.innerHTML = '<div class="empty-state"><p class="title-4">No trips found</p><p class="body-5">Check origin, destination, date, or hide fully booked filter. No trip or price has been invented.</p><button type="button" class="button-md button-secondary" id="reset-search">Reset search</button></div>';
    document.getElementById('reset-search').addEventListener('click', () => { document.getElementById('booking-destination').value = ''; document.getElementById('hide-fully-booked').checked = false; searchTrips(); });
    return;
  }

  target.innerHTML = trips.map(trip => renderTripCard(trip)).join('');
  target.querySelectorAll('[data-show-seats]').forEach(button => {
    button.addEventListener('click', () => showSeats(button.dataset.showSeats));
  });
}

function renderTripCard(trip) {
  const origin = trip.origin || 'Origin not recorded';
  const destination = trip.destination || 'Destination not recorded';
  const tripCode = trip.trip_code || trip.trip_id || 'Unknown';
  const busType = trip.bus_type || 'Bus type not recorded';
  const seatsLeft = trip.seats_left ?? (Array.isArray(trip.available_seats) ? trip.available_seats.length : 'Unknown');
  const selected = selectedTrip?.trip_id === trip.trip_id;
  const currency = trip.currency || 'USD';
  return `
    <article class="trip-card ${selected ? 'selected' : ''}">
      <div class="trip-card-top">
        <div class="trip-icon" aria-hidden="true"><svg viewBox="0 0 24 24" width="24" height="24"><path d="M5 4h14v12H5zM5 9h14M8 16v3m8-3v3M8 12h.01M16 12h.01" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></div>
        <div class="trip-time">
          <p class="title-3 trip-departure">${formatTime(trip.scheduled_start)}</p>
          <p class="caption-2 trip-date">${escapeHtml(formatShortDate(trip.scheduled_start))}</p>
        </div>
        <div class="trip-route">
          <p class="body-4"><strong>${escapeHtml(origin)}</strong></p>
          <p class="caption-2 route-arrow">to</p>
          <p class="body-4"><strong>${escapeHtml(destination)}</strong></p>
        </div>
        <div class="trip-price">
          <p class="caption-2">Fare per seat</p>
          <p class="title-3">${money(trip.fare_minor, currency)}</p>
        </div>
      </div>
      <div class="trip-meta">
        <div><p class="caption-2">Bus type</p><p class="body-5">${escapeHtml(busType)}</p></div>
        <div><p class="caption-2">Trip code</p><p class="body-5">${escapeHtml(tripCode)}</p></div>
        <div><p class="caption-2">Operator</p><p class="body-5">${escapeHtml(trip.operator || 'Not recorded')}</p></div>
        <div><p class="caption-2">Seats left</p><p class="body-5">${escapeHtml(seatsLeft)}</p></div>
      </div>
      ${trip.amenities?.length ? `<p class="caption-2 trip-amenities">Amenities · ${escapeHtml(trip.amenities.join(', '))}</p>` : ''}
      <button type="button" class="button-md trip-action" data-show-seats="${escapeHtml(trip.trip_id)}">${selected ? 'Hide seats' : 'Show seats'}</button>
      ${selected ? renderSeatSelection(trip) : ''}
    </article>
  `;
}

function renderSeatSelection(trip) {
  const capacity = Number(seatAvailability?.capacity || trip.capacity || 0);
  const available = new Set(seatAvailability?.available_seats || []);
  const unavailable = new Set(seatAvailability?.unavailable_seats || []);
  const seats = [];
  for (let seat = 1; seat <= capacity; seat += 1) {
    const reserved = unavailable.has(seat);
    const selected = selectedSeat === seat;
    seats.push(`<button type="button" class="seat ${selected ? 'selected' : reserved ? 'reserved' : 'available'}" data-seat="${seat}" ${reserved ? 'disabled' : ''} aria-pressed="${selected}" aria-label="Seat ${seat} ${reserved ? 'reserved' : selected ? 'selected' : 'available'}">${seat}</button>`);
  }

  const pickupOptions = [trip.origin || 'Origin'].map(value => `<option value="${escapeHtml(value)}" ${pickup === value ? 'selected' : ''}>${escapeHtml(value)}</option>`).join('');
  const dropoffOptions = [trip.destination || 'Destination'].map(value => `<option value="${escapeHtml(value)}" ${dropoff === value ? 'selected' : ''}>${escapeHtml(value)}</option>`).join('');
  const fare = trip.fare_minor || 0;
  const currency = trip.currency || 'USD';
  const total = selectedSeat ? fare : 0;

  return `
    <section class="seat-panel" aria-labelledby="seat-heading-${escapeHtml(trip.trip_id)}">
      <h3 id="seat-heading-${escapeHtml(trip.trip_id)}" class="title-3">Select your seat</h3>
      <div class="seat-map" role="group" aria-label="Seat map">${seats.join('') || '<p class="unknown">Seat layout not recorded</p>'}</div>
      <ul class="seat-legend" aria-label="Legend">
        <li><span class="seat available legend-dot"></span> Available</li>
        <li><span class="seat selected legend-dot"></span> Selected</li>
        <li><span class="seat reserved legend-dot"></span> Reserved</li>
      </ul>
      <p class="caption-2">Bus type · ${escapeHtml(trip.bus_type || 'Not recorded')}</p>
      ${trip.amenities?.length ? `<p class="caption-2">Amenities · ${escapeHtml(trip.amenities.join(', '))}</p>` : ''}
      <div class="seat-details">
        <div><p class="caption-2">Pick up time</p><p class="body-4">${formatTime(trip.scheduled_start)}</p></div>
        <label class="caption-2" for="pickup-${escapeHtml(trip.trip_id)}">Pick up <select id="pickup-${escapeHtml(trip.trip_id)}" class="pickup-select">${pickupOptions}</select></label>
        <label class="caption-2" for="dropoff-${escapeHtml(trip.trip_id)}">Drop off <select id="dropoff-${escapeHtml(trip.trip_id)}" class="dropoff-select">${dropoffOptions}</select></label>
        <div><p class="caption-2">Seat selected</p><p class="body-4" id="seat-selected">${selectedSeat || 'None selected'}</p></div>
        <div><p class="caption-2">Fare per seat</p><p class="body-4">${money(fare, currency)}</p></div>
        <div><p class="caption-2">Total fare</p><p class="title-4" id="fare-total">${money(total, currency)}</p></div>
      </div>
      <button type="button" class="button-md" id="proceed-to-passenger" ${selectedSeat ? '' : 'disabled'}>Proceed</button>
    </section>
  `;
}

async function showSeats(tripId) {
  if (selectedTrip?.trip_id === tripId) {
    selectedTrip = null;
    selectedSeat = null;
    renderTripResults();
    renderBookingFlow();
    renderBookingSteps(bookingStep);
    return;
  }
  selectedTrip = trips.find(trip => trip.trip_id === tripId) || null;
  selectedSeat = null;
  bookingStep = 'trip';
  bookingError = '';
  if (!selectedTrip) return;
  pickup = selectedTrip.origin || '';
  dropoff = selectedTrip.destination || '';
  try {
    seatAvailability = await api('/v1/scheduled/trips/' + encodeURIComponent(tripId) + '/seats');
  } catch (error) {
    bookingError = error.message;
    setBookingMessage('Seat availability failed. No seat has been reserved. ' + error.message, true);
  }
  renderTripResults();
  renderBookingFlow();
  renderBookingSteps(bookingStep);
  if (selectedTrip) bindSeatControls(selectedTrip);
}

function bindSeatControls(trip) {
  document.querySelectorAll('[data-seat]').forEach(button => {
    button.addEventListener('click', () => {
      selectedSeat = Number(button.dataset.seat);
      renderTripResults();
      renderBookingFlow();
      renderBookingSteps(bookingStep);
      bindSeatControls(trip);
    });
  });
  const pickupSelect = document.querySelector('.pickup-select');
  const dropoffSelect = document.querySelector('.dropoff-select');
  if (pickupSelect) pickupSelect.addEventListener('change', event => { pickup = event.target.value; });
  if (dropoffSelect) dropoffSelect.addEventListener('change', event => { dropoff = event.target.value; });
  const proceed = document.getElementById('proceed-to-passenger');
  if (proceed) proceed.addEventListener('click', () => { bookingStep = 'passenger'; renderTripResults(); renderBookingFlow(); renderBookingSteps(bookingStep); });
}

function renderBookingFlow() {
  const target = document.getElementById('booking-flow');
  if (bookingStep === 'passenger') target.innerHTML = renderPassengerStep();
  else if (bookingStep === 'payment') target.innerHTML = renderPaymentStep();
  else if (bookingStep === 'confirmed') target.innerHTML = renderConfirmation();
  else target.innerHTML = '';

  if (bookingStep === 'passenger') bindPassengerForm();
  if (bookingStep === 'payment') bindPaymentForm();
  if (bookingStep === 'confirmed') bindConfirmationActions();
}

function tripSummary() {
  if (!selectedTrip || !selectedSeat) return '<p class="unknown">No trip + seat selected</p>';
  return `
    <div class="booking-summary">
      <p class="title-4">${escapeHtml(selectedTrip.origin || 'Origin')} to ${escapeHtml(selectedTrip.destination || 'Destination')}</p>
      <p class="body-5">${escapeHtml(formatShortDate(selectedTrip.scheduled_start))} · ${formatTime(selectedTrip.scheduled_start)}</p>
      <p class="body-5">Trip code · ${escapeHtml(selectedTrip.trip_code || selectedTrip.trip_id)}</p>
      <p class="body-5">Seat · ${selectedSeat}</p>
      <p class="body-5">Pick up · ${escapeHtml(pickup || 'Not recorded')}</p>
      <p class="body-5">Drop off · ${escapeHtml(dropoff || 'Not recorded')}</p>
      <p class="title-4">Total fare · ${money(selectedTrip.fare_minor, selectedTrip.currency || 'USD')}</p>
    </div>`;
}

function renderPassengerStep() {
  return `
    <section class="booking-stage" aria-labelledby="passenger-heading">
      <h3 id="passenger-heading" class="heading-4">Passenger details</h3>
      ${tripSummary()}
      <form id="passenger-form" class="passenger-form" novalidate>
        <label for="passenger-name" class="caption-3">Passenger name</label>
        <input id="passenger-name" name="customer-name" type="text" required autocomplete="name" placeholder="e.g. Juan Dela Cruz">
        <label for="passenger-contact" class="caption-3">Contact email (test data only)</label>
        <input id="passenger-contact" name="customer-contact" type="email" autocomplete="email" placeholder="e.g. juan@example.com">
        <p class="form-error" id="passenger-error" role="alert" hidden></p>
        <div class="stage-actions">
          <button type="button" class="button-md button-secondary" id="back-to-trip">Back</button>
          <button type="submit" class="button-md">Continue to payment</button>
        </div>
      </form>
    </section>`;
}

function bindPassengerForm() {
  document.getElementById('back-to-trip').addEventListener('click', () => { bookingStep = 'trip'; renderTripResults(); renderBookingFlow(); renderBookingSteps(bookingStep); if (selectedTrip) bindSeatControls(selectedTrip); });
  document.getElementById('passenger-form').addEventListener('submit', async event => {
    event.preventDefault();
    const nameInput = document.getElementById('passenger-name');
    const contactInput = document.getElementById('passenger-contact');
    const errorTarget = document.getElementById('passenger-error');
    const name = nameInput.value.trim();
    const contact = contactInput.value.trim();
    const invalid = !name ? 'Passenger name is required.' : contact && !contactInput.validity.valid ? 'Contact email format is invalid. Check it or leave it empty.' : '';
    if (invalid) { errorTarget.textContent = invalid; errorTarget.hidden = false; nameInput.setAttribute('aria-invalid', String(!name)); contactInput.setAttribute('aria-invalid', String(Boolean(contact && !contactInput.validity.valid))); return; }
    errorTarget.hidden = true;
    nameInput.setAttribute('aria-invalid', 'false');
    contactInput.setAttribute('aria-invalid', 'false');
    const submit = event.currentTarget.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      reservation = await api('/v1/scheduled/reservations/hold', {
        method: 'POST',
        body: JSON.stringify({
          trip_id: selectedTrip.trip_id,
          customer_name: name,
          customer_contact: contact || null,
          seat_number: selectedSeat,
          pickup,
          dropoff,
          passenger_count: 1,
        }),
      });
      bookingStep = 'payment';
      paymentReference = 'sandbox-' + crypto.randomUUID();
      renderTripResults(); renderBookingFlow(); renderBookingSteps(bookingStep);
    } catch (error) {
      errorTarget.textContent = error.message + '. No seat has been reserved; refresh availability or choose another seat.';
      errorTarget.hidden = false;
      submit.disabled = false;
    }
  });
}

function renderPaymentStep() {
  const currency = reservation?.currency || selectedTrip?.currency || 'USD';
  const total = reservation?.price_minor ?? selectedTrip?.fare_minor ?? 0;
  return `
    <section class="booking-stage" aria-labelledby="payment-heading">
      <h3 id="payment-heading" class="heading-4">Payment</h3>
      ${tripSummary()}
      <div class="payment-box">
        <p class="title-4">Sandbox payment</p>
        <p class="body-5">No card number, CVV, bank, or production payment. Server checks verified payment, amount, currency, state, hold, idempotency, QR ticket, cancellation, refund, reconciliation, and policy.</p>
        <label class="caption-3" for="payment-method">Payment method</label>
        <select id="payment-method"><option value="sandbox">Sandbox verified payment</option></select>
        <p class="body-4">Amount due · ${money(total, currency)}</p>
        <p class="caption-2">Reservation · ${escapeHtml(reservation?.reservation_id || 'Unknown')}</p>
        <p class="caption-2">Hold expires · ${escapeHtml(reservation?.hold_expires_at || 'Unknown')}</p>
      </div>
      <form id="payment-form" class="payment-form">
        <p class="form-error" id="payment-error" role="alert" hidden></p>
        <div class="stage-actions">
          <button type="button" class="button-md button-secondary" id="back-to-passenger">Back</button>
          <button type="submit" class="button-md">Pay sandbox + issue QR ticket</button>
        </div>
      </form>
    </section>`;
}

function bindPaymentForm() {
  document.getElementById('back-to-passenger').addEventListener('click', () => { bookingStep = 'passenger'; renderBookingFlow(); renderBookingSteps(bookingStep); });
  document.getElementById('payment-form').addEventListener('submit', async event => {
    event.preventDefault();
    const errorTarget = document.getElementById('payment-error');
    const submit = event.currentTarget.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      confirmation = await api('/v1/scheduled/reservations/' + encodeURIComponent(reservation.reservation_id) + '/pay', {
        method: 'POST',
        body: JSON.stringify({
          payment_reference: paymentReference,
          idempotency_key: reservation.reservation_id + '-checkout',
          amount_minor: reservation.price_minor,
          currency: reservation.currency,
        }),
      });
      bookingStep = 'confirmed';
      renderTripResults(); renderBookingFlow(); renderBookingSteps(bookingStep);
      loadBookings();
    } catch (error) {
      errorTarget.textContent = error.message + '. No QR ticket has been issued; check hold expiry + seat availability + payment status + reconciliation.';
      errorTarget.hidden = false;
      submit.disabled = false;
    }
  });
}

function renderConfirmation() {
  const ticket = confirmation?.ticket || {};
  const reservationId = confirmation?.reservation_id || reservation?.reservation_id || '';
  return `
    <section class="booking-stage confirmation" aria-labelledby="confirmation-heading">
      <h3 id="confirmation-heading" class="heading-4">Booking confirmed</h3>
      ${tripSummary()}
      <div class="qr-ticket">
        <p class="title-4">QR ticket</p>
        <p class="body-5">Server verified sandbox payment + issued QR ticket. Show this QR to the conductor. No production payment.</p>
        ${ticket.credential ? `<img class="qr-ticket-image" id="qr-image" src="/v1/scheduled/bookings/${encodeURIComponent(reservationId)}/qr.svg?v=${encodeURIComponent((ticket.credential || '').slice(-10))}" alt="QR code for ticket ${escapeHtml(ticket.ticket_id || '')}" width="240" height="240">` : '<p class="unknown">No ticket issued; check payment + reconciliation.</p>'}
        <p class="caption-2">Ticket · ${escapeHtml(ticket.ticket_id || 'Unknown')}</p>
        <p class="caption-2">Reservation · ${escapeHtml(reservationId)}</p>
      </div>
      <div class="stage-actions">
        <button type="button" class="button-md button-secondary" id="copy-ticket">Copy QR credential</button>
        <button type="button" class="button-md button-secondary" id="print-ticket">Print ticket</button>
        <button type="button" class="button-md button-secondary" id="reissue-ticket">Reissue ticket</button>
        <button type="button" class="button-md button-secondary" id="cancel-confirmed">Cancel + refund</button>
      </div>
      <p class="form-error" id="confirmation-error" role="alert" hidden></p>
    </section>`;
}

function renderTicketSheet(record, trip) {
  const ticket = record?.ticket || {};
  const reservationId = record?.reservation_id || reservation?.reservation_id || '';
  const origin = trip?.origin || record?.pickup || '';
  const destination = trip?.destination || record?.dropoff || '';
  const when = trip?.scheduled_start ? formatShortDate(trip.scheduled_start) + ' · ' + formatTime(trip.scheduled_start) : 'Departure time not recorded';
  const payment = paymentStatusLabel(record?.payment_status);
  return `
    <div class="print-sheet">
      <header class="print-header">
        <p class="print-brand">Bus Fleet</p>
        <p class="print-sub">Boarding ticket · Sandbox (not a production ticket)</p>
      </header>
      <h1 class="print-route">${escapeHtml(origin && destination ? origin + ' → ' + destination : (trip?.route_name || 'Route not recorded'))}</h1>
      <p class="print-when">${escapeHtml(when)}</p>
      ${ticket.credential ? `<img class="print-qr" src="/v1/scheduled/bookings/${encodeURIComponent(reservationId)}/qr.svg?v=${encodeURIComponent((ticket.credential || '').slice(-10))}" alt="QR ticket" width="220" height="220">` : ''}
      <table class="print-table">
        <tr><th>Passenger</th><td>${escapeHtml(record?.customer_name || 'Not recorded')}</td></tr>
        <tr><th>Contact</th><td>${escapeHtml(record?.customer_contact || 'Not recorded')}</td></tr>
        <tr><th>Seat</th><td>${escapeHtml(record?.seat_number ?? 'Not recorded')}</td></tr>
        <tr><th>Pick up</th><td>${escapeHtml(record?.pickup || 'Not recorded')}</td></tr>
        <tr><th>Drop off</th><td>${escapeHtml(record?.dropoff || 'Not recorded')}</td></tr>
        <tr><th>Passengers</th><td>${escapeHtml(record?.passenger_count ?? 1)}</td></tr>
        <tr><th>Total fare</th><td>${money(record?.price_minor, record?.currency || trip?.currency || 'PHP')}</td></tr>
        <tr><th>Payment</th><td>${escapeHtml(payment)}${record?.payment_reference ? ' · ' + escapeHtml(record.payment_reference) : ''}</td></tr>
        <tr><th>Booking reference</th><td><strong>${escapeHtml(record?.booking_reference || bookingReference(reservationId))}</strong></td></tr>
        <tr><th>Booking ID</th><td>${escapeHtml(reservationId)}</td></tr>
        <tr><th>Ticket</th><td>${escapeHtml(ticket.ticket_id || 'Not recorded')}</td></tr>
        <tr><th>Status</th><td>${escapeHtml(bookingStatusLabel(record?.status))}</td></tr>
      </table>
      <p class="print-note">Show the QR code to the conductor. Sandbox ticket — no real payment or personal data.</p>
    </div>`;
}

async function printTicket() {
  const record = confirmation || reservation || {};
  const reservationId = record.reservation_id || '';
  let trip = selectedTrip;
  if (!trip && record.trip_id) {
    const tripMap = await loadTripLookup();
    trip = tripMap[record.trip_id] || null;
  }
  let sheet = document.getElementById('ticket-print');
  if (!sheet) {
    sheet = document.createElement('div');
    sheet.id = 'ticket-print';
    sheet.className = 'ticket-print';
    sheet.setAttribute('aria-hidden', 'true');
    document.body.appendChild(sheet);
  }
  sheet.innerHTML = renderTicketSheet(record, trip);
  const image = sheet.querySelector('img');
  if (image && !image.complete) {
    await new Promise(resolve => { image.onload = resolve; image.onerror = resolve; setTimeout(resolve, 1500); });
  }
  window.print();
}

function bindConfirmationActions() {
  const reservationId = confirmation?.reservation_id || reservation?.reservation_id;
  document.getElementById('copy-ticket').addEventListener('click', async () => {
    const credential = confirmation?.ticket?.credential || '';
    try { await navigator.clipboard.writeText(credential); setBookingMessage('QR credential copied.'); }
    catch { setBookingMessage('Clipboard failed. Select QR credential manually.', true); }
  });
  document.getElementById('print-ticket').addEventListener('click', printTicket);
  document.getElementById('reissue-ticket').addEventListener('click', async () => {
    try { confirmation = await api('/v1/scheduled/bookings/' + encodeURIComponent(reservationId) + '/reissue', { method: 'POST', body: '{}' }); renderBookingFlow(); }
    catch (error) { document.getElementById('confirmation-error').textContent = error.message; document.getElementById('confirmation-error').hidden = false; }
  });
  document.getElementById('cancel-confirmed').addEventListener('click', async () => {
    try { await api('/v1/scheduled/bookings/' + encodeURIComponent(reservationId) + '/cancel', { method: 'POST', body: JSON.stringify({ reason: document.getElementById('cancel-reason')?.value || 'customer request', refund: true }) }); bookingStep = 'trip'; reservation = null; confirmation = null; selectedSeat = null; await searchTrips(); loadBookings(); }
    catch (error) { document.getElementById('confirmation-error').textContent = error.message; document.getElementById('confirmation-error').hidden = false; }
  });
}

async function searchTrips() {
  const origin = document.getElementById('booking-origin').value.trim();
  const destination = document.getElementById('booking-destination').value.trim();
  const date = document.getElementById('booking-date').value;
  const hideFullyBooked = document.getElementById('hide-fully-booked').checked;
  const params = new URLSearchParams();
  if (origin) params.set('origin', origin);
  if (destination) params.set('destination', destination);
  if (date) params.set('date', date);
  params.set('hide_fully_booked', String(hideFullyBooked));

  bookingLoading = true; bookingError = ''; setBookingError(''); setBookingMessage('Checking authoritative schedule + seat availability…');
  renderTripResults(); renderBookingSteps('trip');
  try {
    const result = await api('/v1/scheduled/search?' + params.toString());
    trips = result.trips || [];
    selectedTrip = null; selectedSeat = null; seatAvailability = null;
    bookingStep = 'trip';
    setBookingMessage(result.trip_count ? result.trip_count + ' trip' + (result.trip_count === 1 ? '' : 's') + ' found. Conditional schedule + price + seat checks are server authoritative.' : 'No trips found; no schedule or price has been invented.');
    renderDateRail(date);
  } catch (error) {
    trips = []; bookingError = error.message; setBookingError(error.message); setBookingMessage('Trip search failed. ' + error.message, true);
  } finally { bookingLoading = false; renderTripResults(); renderBookingFlow(); renderBookingSteps(bookingStep); }
}

function renderDateRail(selectedDate) {
  const target = document.getElementById('booking-date-rail');
  const base = toInputDate(selectedDate) || localDateString();
  const days = [];
  for (let offset = 0; offset < 5; offset += 1) {
    const date = new Date(base + 'T12:00:00');
    date.setDate(date.getDate() + offset);
    const value = localDateString(date);
    const matching = trips.filter(trip => String(trip.scheduled_start || '').slice(0, 10) === value).length;
    days.push(`<button type="button" class="date-chip ${value === base ? 'active' : ''}" data-date="${value}"><span>${formatShortDate(value + 'T12:00:00')}</span><small>${matching ? matching + ' found' : 'No data'}</small></button>`);
  }
  target.innerHTML = days.join('');
  target.querySelectorAll('[data-date]').forEach(button => button.addEventListener('click', () => { document.getElementById('booking-date').value = button.dataset.date; searchTrips(); }));
}

// ---------- tracking ----------
document.getElementById('tracking-form').addEventListener('submit', async event => {
  event.preventDefault();
  const busNumber = document.getElementById('bus-number').value.trim();
  const status = document.getElementById('tracking-status');
  status.textContent = 'Checking authoritative backend…';
  try {
    const result = await api('/v1/buses/' + encodeURIComponent(busNumber) + '/location');
    render('tracking-result', result);
    status.textContent = result.tracking_status + (result.stale ? '; stale' : '') + (result.last_updated ? '; last updated ' + result.last_updated : '; no last updated time');
  } catch (error) { status.textContent = 'Could not check location'; render('tracking-result', { tracking_status: 'no_data', error: error.message, unknown_not_zero: true }); }
});

// ---------- booking management ----------
function bookingStatusLabel(status) {
  return ({
    held: 'Awaiting payment',
    confirmed: 'Confirmed',
    checked_in: 'Checked in',
    completed: 'Completed',
    cancelled: 'Cancelled',
    refunded: 'Refunded',
    expired: 'Expired',
    no_show: 'Missed',
  })[status] || (status ? String(status).replace(/[_-]+/g, ' ') : 'Status not recorded');
}

function paymentStatusLabel(status) {
  return ({ paid: 'Paid', unpaid: 'Not paid yet', refunded: 'Refunded', pending: 'Payment pending', failed: 'Payment failed' })[status] || (status ? String(status).replace(/[_-]+/g, ' ') : 'Not recorded');
}

async function loadTripLookup() {
  try {
    const list = await api('/v1/scheduled/trips');
    const map = {};
    if (Array.isArray(list)) for (const trip of list) map[trip.trip_id] = trip;
    return map;
  } catch (error) { return {}; }
}

function bookingRouteTitle(booking, tripMap) {
  const trip = tripMap[booking.trip_id] || {};
  const from = trip.origin || booking.pickup || '';
  const to = trip.destination || booking.dropoff || '';
  if (from && to) return from + ' → ' + to;
  if (trip.route_name) return trip.route_name;
  return 'Trip details not recorded';
}

function bookingReference(reservationId) {
  let body = String(reservationId || '');
  if (body.startsWith('reservation-')) body = body.slice('reservation-'.length);
  return body.replace(/-/g, '').slice(0, 8).toUpperCase();
}

function renderBookings(bookings, tripMap = {}) {
  if (!bookings.length) return '<div class="empty-state"><p class="title-4">No bookings found</p><p class="body-5">No matching booking was found. Check the booking reference, passenger name, or ticket ID, or load all bookings.</p></div>';
  return '<div class="booking-card-list">' + bookings.map(booking => {
    const trip = tripMap[booking.trip_id] || {};
    const when = trip.scheduled_start ? formatShortDate(trip.scheduled_start) + ' · ' + formatTime(trip.scheduled_start) : 'Departure time not recorded';
    const status = bookingStatusLabel(booking.status);
    const payment = paymentStatusLabel(booking.payment_status);
    const hasTicket = ['confirmed', 'checked_in'].includes(booking.status);
    const canAct = !['cancelled', 'refunded', 'expired'].includes(booking.status);
    const reference = booking.booking_reference || bookingReference(booking.reservation_id);
    return `
    <article class="booking-card" data-booking="${escapeHtml(booking.reservation_id)}">
      <div class="booking-card-head">
        <div>
          <p class="title-4">${escapeHtml(bookingRouteTitle(booking, tripMap))}</p>
          <p class="body-5">${escapeHtml(when)} · Seat ${escapeHtml(booking.seat_number)}</p>
        </div>
        <span class="booking-badge booking-badge-${escapeHtml(booking.status)}">${escapeHtml(status)}</span>
      </div>
      <div class="booking-card-meta">
        <p class="caption-2">Booking reference · <strong>${escapeHtml(reference)}</strong></p>
        ${booking.customer_name ? `<p class="caption-2">Passenger · ${escapeHtml(booking.customer_name)}</p>` : ''}
        <p class="caption-2">Pick up · ${escapeHtml(booking.pickup || 'Not recorded')}</p>
        <p class="caption-2">Drop off · ${escapeHtml(booking.dropoff || 'Not recorded')}</p>
        <p class="caption-2">Total · ${money(booking.price_minor, booking.currency || 'PHP')} · ${escapeHtml(payment)}</p>
      </div>
      ${canAct ? `<div class="row-actions">
        ${hasTicket ? `<button type="button" data-show-qr="${escapeHtml(booking.reservation_id)}">Show QR ticket</button>` : ''}
        ${hasTicket ? `<button type="button" data-reissue="${escapeHtml(booking.reservation_id)}">New QR ticket</button>` : ''}
        <button type="button" data-cancel="${escapeHtml(booking.reservation_id)}">Cancel + refund</button>
      </div>` : ''}
      <div class="booking-card-qr" data-qr-slot="${escapeHtml(booking.reservation_id)}" hidden></div>
    </article>`;
  }).join('') + '</div>';
}

function bindBookingActions(status, onReload) {
  document.querySelectorAll('[data-show-qr]').forEach(button => button.addEventListener('click', () => {
    const slot = document.querySelector('[data-qr-slot="' + CSS.escape(button.dataset.showQr) + '"]');
    if (!slot) return;
    const showing = !slot.hidden;
    slot.hidden = showing;
    button.textContent = showing ? 'Show QR ticket' : 'Hide QR ticket';
    if (!showing && !slot.querySelector('img')) {
      slot.innerHTML = '<img class="qr-ticket-image" src="/v1/scheduled/bookings/' + encodeURIComponent(button.dataset.showQr) + '/qr.svg?v=' + Date.now() + '" alt="QR ticket" width="240" height="240">';
    }
  }));
  document.querySelectorAll('[data-reissue]').forEach(button => button.addEventListener('click', async () => {
    try {
      await api('/v1/scheduled/bookings/' + encodeURIComponent(button.dataset.reissue) + '/reissue', { method: 'POST', body: '{}' });
      const slot = document.querySelector('[data-qr-slot="' + CSS.escape(button.dataset.reissue) + '"]');
      if (slot && !slot.hidden) slot.innerHTML = '<img class="qr-ticket-image" src="/v1/scheduled/bookings/' + encodeURIComponent(button.dataset.reissue) + '/qr.svg?v=' + Date.now() + '" alt="QR ticket" width="240" height="240">';
      status.textContent = 'New QR ticket issued — the old QR code no longer works.';
      onReload();
    } catch (error) { status.textContent = error.message; }
  }));
  document.querySelectorAll('[data-cancel]').forEach(button => button.addEventListener('click', async () => {
    try {
      await api('/v1/scheduled/bookings/' + encodeURIComponent(button.dataset.cancel) + '/cancel', { method: 'POST', body: JSON.stringify({ reason: document.getElementById('cancel-reason').value, refund: true }) });
      onReload();
    } catch (error) { status.textContent = error.message; }
  }));
}

async function loadBookings() {
  const status = document.getElementById('booking-action-status');
  try {
    const [bookings, tripMap] = await Promise.all([api('/v1/scheduled/bookings'), loadTripLookup()]);
    document.getElementById('bookings').innerHTML = renderBookings(bookings, tripMap);
    bindBookingActions(status, loadBookings);
  } catch (error) { document.getElementById('bookings').innerHTML = '<div class="inline-error">' + escapeHtml(error.message) + '</div>'; }
}

document.getElementById('booking-search-form').addEventListener('submit', event => { event.preventDefault(); searchTrips(); });
document.getElementById('switch-location').addEventListener('click', () => { const origin = document.getElementById('booking-origin'); const destination = document.getElementById('booking-destination'); const value = origin.value; origin.value = destination.value; destination.value = value; });
document.getElementById('add-filter').addEventListener('click', () => { const filters = document.getElementById('booking-filters'); filters.hidden = !filters.hidden; document.getElementById('add-filter').setAttribute('aria-expanded', String(!filters.hidden)); });
document.getElementById('hide-fully-booked').addEventListener('change', searchTrips);
document.getElementById('load-bookings').addEventListener('click', loadBookings);
document.getElementById('retrieve-booking').addEventListener('click', async () => {
  const query = document.getElementById('retrieve-booking-query').value.trim();
  const status = document.getElementById('booking-action-status');
  if (!query) { status.textContent = 'Enter a booking reference, passenger name, or ticket ID.'; return; }
  try {
    const [results, tripMap] = await Promise.all([api('/v1/scheduled/bookings/lookup?q=' + encodeURIComponent(query)), loadTripLookup()]);
    document.getElementById('bookings').innerHTML = renderBookings(results, tripMap);
    status.textContent = results.length ? results.length + ' booking' + (results.length === 1 ? '' : 's') + ' found.' : 'No booking found for "' + query + '".';
    bindBookingActions(status, loadBookings);
  } catch (error) { document.getElementById('bookings').innerHTML = '<div class="inline-error">' + escapeHtml(error.message) + '</div>'; }
});

// ---------- query params + initial search ----------
(function initCustomerBooking() {
  const params = new URLSearchParams(window.location.search);
  document.getElementById('booking-origin').value = params.get('origin') || 'EDSA Cubao';
  document.getElementById('booking-destination').value = params.get('destination') || params.get('to') || '';
  document.getElementById('booking-date').value = toInputDate(params.get('date')) || localDateString();
  renderDateRail(document.getElementById('booking-date').value);
  renderBookingSteps('trip');
  searchTrips();
})();
