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
let routesCache = null;
let trackingTimer = null;
let trackedQuery = '';
let trackingMap = null;
let trackingMapKey = '';
let trackingMapBounds = null;
let trackingBusMarker = null;
let passengerName = '';
let passengerContact = '';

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
    document.getElementById('retry-search').addEventListener('click', () => searchTrips({ scroll: true }));
    return;
  }
  if (!trips.length) {
    target.innerHTML = '<div class="empty-state"><p class="title-4">No trips found</p><p class="body-5">Try another route or date. No trip or price has been invented.</p><button type="button" class="button-md button-secondary" id="reset-search">Show all destinations</button></div>';
    document.getElementById('reset-search').addEventListener('click', () => { document.getElementById('booking-destination').value = ''; searchTrips({ scroll: true }); });
    return;
  }

  const origin = document.getElementById('booking-origin')?.value.trim();
  const destination = document.getElementById('booking-destination')?.value.trim();
  const date = document.getElementById('booking-date')?.value;
  const routeLabel = origin && destination ? origin + ' → ' + destination : (origin || destination || 'All routes');
  const dateLabel = date ? formatShortDate(date + 'T12:00:00') : '';
  const heading = `<div class="results-heading">
    <p class="title-3">${escapeHtml(routeLabel)}${dateLabel ? ' · ' + escapeHtml(dateLabel) : ''}</p>
    <p class="caption-2">${trips.length} trip${trips.length === 1 ? '' : 's'} available · choose a trip to see seats</p>
  </div>`;
  target.innerHTML = heading + trips.map(trip => renderTripCard(trip)).join('');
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
  const currency = trip.currency || 'PHP';
  let durationLabel = 'Arrival time not recorded';
  if (trip.scheduled_start && trip.scheduled_end) {
    const minutes = Math.round((new Date(trip.scheduled_end).getTime() - new Date(trip.scheduled_start).getTime()) / 60000);
    if (Number.isFinite(minutes) && minutes > 0) durationLabel = formatDuration(minutes) + ' trip';
  }
  return `
    <article class="trip-card ${selected ? 'selected' : ''}">
      <div class="trip-main">
        <div class="trip-when">
          <p class="trip-departure">${formatTime(trip.scheduled_start)}</p>
          <p class="trip-date">${escapeHtml(formatShortDate(trip.scheduled_start))}</p>
        </div>
        <div class="trip-journey">
          <div class="journey-track" aria-hidden="true"><span class="journey-dot"></span><span class="journey-line"></span><span class="journey-dot journey-dot-end"></span></div>
          <div class="journey-cities">
            <div><strong>${escapeHtml(origin)}</strong><span class="journey-sub">Departure</span></div>
            <div><strong>${escapeHtml(destination)}</strong><span class="journey-sub">${escapeHtml(durationLabel)}</span></div>
          </div>
        </div>
        <div class="trip-buy">
          <div class="trip-price">
            <p class="trip-fare">${money(trip.fare_minor, currency)}</p>
            <p class="caption-2">Fare per seat</p>
          </div>
          <button type="button" class="button-md trip-action" data-show-seats="${escapeHtml(trip.trip_id)}" aria-expanded="${selected}">${selected ? 'Hide seats' : 'Show seats'}</button>
        </div>
      </div>
      <div class="trip-meta">
        <span><em>Bus type</em> ${escapeHtml(busType)}</span>
        <span><em>Operator</em> ${escapeHtml(trip.operator || 'Not recorded')}</span>
        <span><em>Seats left</em> ${escapeHtml(seatsLeft)}</span>
        <span><em>Trip code</em> ${escapeHtml(tripCode)}</span>
        ${trip.amenities?.length ? `<span class="trip-amenities"><em>Amenities</em> ${escapeHtml(trip.amenities.join(' · '))}</span>` : ''}
      </div>
      ${selected ? renderSeatSelection(trip) : ''}
    </article>
  `;
}

function renderSeatSelection(trip) {
  const capacity = Number(seatAvailability?.capacity || trip.capacity || 0);
  const unavailable = new Set(seatAvailability?.unavailable_seats || []);
  const seats = [];
  for (let seat = 1; seat <= capacity; seat += 1) {
    const reserved = unavailable.has(seat);
    const selected = selectedSeat === seat;
    seats.push(`<button type="button" class="seat ${selected ? 'selected' : reserved ? 'reserved' : 'available'}" data-seat="${seat}" ${reserved ? 'disabled' : ''} aria-pressed="${selected}" aria-label="Seat ${seat} ${reserved ? 'reserved' : selected ? 'selected' : 'available'}">${seat}</button>`);
    if (seat % 4 === 2) seats.push('<span class="seat-aisle" aria-hidden="true"></span>');
  }

  const pickupOptions = [trip.origin || 'Origin'].map(value => `<option value="${escapeHtml(value)}" ${pickup === value ? 'selected' : ''}>${escapeHtml(value)}</option>`).join('');
  const dropoffOptions = [trip.destination || 'Destination'].map(value => `<option value="${escapeHtml(value)}" ${dropoff === value ? 'selected' : ''}>${escapeHtml(value)}</option>`).join('');
  const fare = trip.fare_minor || 0;
  const currency = trip.currency || 'PHP';
  const total = selectedSeat ? fare : 0;

  return `
    <section class="seat-panel" aria-labelledby="seat-heading-${escapeHtml(trip.trip_id)}">
      <div class="seat-layout">
        <div class="seat-map-wrap">
          <div class="seat-cabin-head" aria-hidden="true">Front of bus</div>
          <div class="seat-map" role="group" aria-label="Seat map">${seats.join('') || '<p class="unknown">Seat layout not recorded</p>'}</div>
          <ul class="seat-legend" aria-label="Legend">
            <li><span class="seat available legend-dot"></span> Available</li>
            <li><span class="seat selected legend-dot"></span> Selected</li>
            <li><span class="seat reserved legend-dot"></span> Reserved</li>
          </ul>
        </div>
        <div class="seat-side">
          <h3 id="seat-heading-${escapeHtml(trip.trip_id)}" class="title-1">Select your seat</h3>
          <p class="caption-2 seat-bus">Bus type · ${escapeHtml(trip.bus_type || 'Not recorded')}</p>
          ${trip.amenities?.length ? `<p class="caption-2 seat-bus">Amenities · ${escapeHtml(trip.amenities.join(' · '))}</p>` : ''}
          <div class="seat-details">
            <div class="seat-detail"><span class="caption-2">Pick up time</span><p class="body-4">${formatTime(trip.scheduled_start)}</p></div>
            <label class="seat-detail" for="pickup-${escapeHtml(trip.trip_id)}"><span class="caption-2">Pick up</span><select id="pickup-${escapeHtml(trip.trip_id)}" class="pickup-select">${pickupOptions}</select></label>
            <label class="seat-detail" for="dropoff-${escapeHtml(trip.trip_id)}"><span class="caption-2">Drop off</span><select id="dropoff-${escapeHtml(trip.trip_id)}" class="dropoff-select">${dropoffOptions}</select></label>
            <div class="seat-detail"><span class="caption-2">Seat selected</span><p class="body-4" id="seat-selected">${selectedSeat || 'None selected'}</p></div>
            <div class="seat-detail"><span class="caption-2">Fare per seat</span><p class="body-4">${money(fare, currency)}</p></div>
            <div class="seat-detail seat-detail-total"><span class="caption-2">Total fare</span><p class="title-3" id="fare-total">${money(total, currency)}</p></div>
          </div>
          <button type="button" class="button-md" id="proceed-to-passenger" ${selectedSeat ? '' : 'disabled'}>Proceed</button>
        </div>
      </div>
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
  passengerName = '';
  passengerContact = '';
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
  if (proceed) proceed.addEventListener('click', () => { bookingStep = 'passenger'; renderTripResults(); renderBookingFlow(); renderBookingSteps(bookingStep); requestAnimationFrame(scrollToBookingFlow); });
}

function scrollToBookingFlow() {
  const target = document.getElementById('booking-flow');
  if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function renderBookingFlow() {
  const target = document.getElementById('booking-flow');
  const checkout = ['passenger', 'payment', 'confirmed'].includes(bookingStep);
  document.getElementById('booking-body')?.classList.toggle('checking-out', checkout);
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
      <div class="summary-route"><span>${escapeHtml(selectedTrip.origin || 'Origin')}</span><span class="arrow" aria-hidden="true">→</span><span>${escapeHtml(selectedTrip.destination || 'Destination')}</span></div>
      <div class="summary-grid">
        <div><span>Date</span><strong>${escapeHtml(formatShortDate(selectedTrip.scheduled_start))}</strong></div>
        <div><span>Departure</span><strong>${formatTime(selectedTrip.scheduled_start)}</strong></div>
        <div><span>Seat</span><strong>${selectedSeat}</strong></div>
        <div><span>Trip code</span><strong>${escapeHtml(selectedTrip.trip_code || selectedTrip.trip_id)}</strong></div>
        <div><span>Pick up</span><strong>${escapeHtml(pickup || 'Not recorded')}</strong></div>
        <div><span>Drop off</span><strong>${escapeHtml(dropoff || 'Not recorded')}</strong></div>
        <div class="summary-total"><span>Total fare</span><strong>${money(selectedTrip.fare_minor, selectedTrip.currency || 'PHP')}</strong></div>
      </div>
    </div>`;
}

function renderPassengerStep() {
  return `
    <section class="booking-stage" aria-labelledby="passenger-heading">
      <p class="eyebrow">Step 2 of 3</p>
      <h3 id="passenger-heading" class="heading-4">Passenger details</h3>
      ${tripSummary()}
      <form id="passenger-form" class="passenger-form" novalidate>
        <label for="passenger-name" class="caption-3">Passenger name</label>
        <input id="passenger-name" name="customer-name" type="text" required autocomplete="name" placeholder="e.g. Juan Dela Cruz" value="${escapeHtml(passengerName)}">
        <label for="passenger-contact" class="caption-3">Contact email (test data only)</label>
        <input id="passenger-contact" name="customer-contact" type="email" autocomplete="email" placeholder="e.g. juan@example.com" value="${escapeHtml(passengerContact)}">
        <p class="form-error" id="passenger-error" role="alert" hidden></p>
        <div class="stage-actions">
          <button type="button" class="button-md button-secondary" id="back-to-trip">Back</button>
          <button type="submit" class="button-md">Continue to payment</button>
        </div>
      </form>
    </section>`;
}

function bindPassengerForm() {
  document.getElementById('back-to-trip').addEventListener('click', () => { bookingStep = 'trip'; renderTripResults(); renderBookingFlow(); renderBookingSteps(bookingStep); if (selectedTrip) bindSeatControls(selectedTrip); scrollToTripResults(); });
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
    passengerName = name;
    passengerContact = contact;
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
      requestAnimationFrame(scrollToBookingFlow);
    } catch (error) {
      errorTarget.textContent = error.message + '. No seat has been reserved; refresh availability or choose another seat.';
      errorTarget.hidden = false;
      submit.disabled = false;
    }
  });
}

function renderPaymentStep() {
  const currency = reservation?.currency || selectedTrip?.currency || 'PHP';
  const total = reservation?.price_minor ?? selectedTrip?.fare_minor ?? 0;
  return `
    <section class="booking-stage" aria-labelledby="payment-heading">
      <p class="eyebrow">Step 3 of 3</p>
      <h3 id="payment-heading" class="heading-4">Payment</h3>
      ${tripSummary()}
      <div class="payment-box">
        <p class="title-4">Sandbox payment</p>
        <p class="caption-2">No card number, CVV, bank, or production payment. Server checks verified payment, amount, currency, state, hold, idempotency, QR ticket, cancellation, refund, reconciliation, and policy.</p>
        <label class="caption-3" for="payment-method">Payment method</label>
        <select id="payment-method"><option value="sandbox">Sandbox verified payment</option></select>
        <p class="title-2">Amount due · ${money(total, currency)}</p>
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
  document.getElementById('back-to-passenger').addEventListener('click', () => { bookingStep = 'passenger'; renderBookingFlow(); renderBookingSteps(bookingStep); scrollToBookingFlow(); });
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
      requestAnimationFrame(scrollToBookingFlow);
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
      <p class="eyebrow">You're booked</p>
      <h3 id="confirmation-heading" class="heading-4">Booking confirmed</h3>
      ${tripSummary()}
      <div class="qr-ticket">
        <p class="title-2">QR ticket</p>
        <p class="caption-2">Server verified sandbox payment + issued QR ticket. Show this QR to the conductor. No production payment.</p>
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

function markActiveRouteCard() {
  const origin = (document.getElementById('booking-origin')?.value || '').trim().toLowerCase();
  const destination = (document.getElementById('booking-destination')?.value || '').trim().toLowerCase();
  document.querySelectorAll('.route-card').forEach(card => {
    const match = card.dataset.routeOrigin.trim().toLowerCase() === origin && card.dataset.routeDestination.trim().toLowerCase() === destination;
    card.classList.toggle('active', match);
    card.setAttribute('aria-pressed', String(match));
  });
}

function scrollToTripResults() {
  const target = document.getElementById('trip-results');
  if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

async function searchTrips({ scroll = false } = {}) {
  const origin = document.getElementById('booking-origin').value.trim();
  const destination = document.getElementById('booking-destination').value.trim();
  const date = document.getElementById('booking-date').value;
  const hideFullyBookedField = document.getElementById('hide-fully-booked');
  const hideFullyBooked = hideFullyBookedField ? hideFullyBookedField.checked : false;
  markActiveRouteCard();
  const params = new URLSearchParams();
  if (origin) params.set('origin', origin);
  if (destination) params.set('destination', destination);
  if (date) params.set('date', date);
  params.set('hide_fully_booked', String(hideFullyBooked));

  // If the customer is mid-checkout, a new search starts over at trip selection.
  if (bookingStep !== 'trip') { reservation = null; confirmation = null; }
  bookingLoading = true; bookingError = ''; setBookingError(''); setBookingMessage('Finding trips…');
  renderTripResults(); renderBookingSteps('trip');
  try {
    const result = await api('/v1/scheduled/search?' + params.toString());
    trips = result.trips || [];
    selectedTrip = null; selectedSeat = null; seatAvailability = null;
    passengerName = ''; passengerContact = '';
    bookingStep = 'trip';
    setBookingMessage('');
  } catch (error) {
    trips = []; bookingError = error.message; setBookingError(error.message); setBookingMessage('Trip search failed. ' + error.message, true);
  } finally { bookingLoading = false; renderDateRail(date); renderTripResults(); renderBookingFlow(); renderBookingSteps(bookingStep); markActiveRouteCard(); if (scroll) requestAnimationFrame(scrollToTripResults); }
}

function renderDateRail(selectedDate) {
  const target = document.getElementById('booking-date-rail');
  if (!target) return;
  const base = toInputDate(selectedDate) || localDateString();
  const today = localDateString();
  const days = [];
  for (let offset = 0; offset < 5; offset += 1) {
    const date = new Date(base + 'T12:00:00');
    date.setDate(date.getDate() + offset);
    const value = localDateString(date);
    const isSelected = value === base;
    const weekday = value === today ? 'Today' : date.toLocaleDateString(undefined, { weekday: 'short' });
    const dayLabel = date.toLocaleDateString(undefined, { day: '2-digit', month: 'short' });
    const count = isSelected && !bookingLoading ? (trips.length ? trips.length + (trips.length === 1 ? ' trip' : ' trips') : 'No trips') : '';
    days.push(`<button type="button" class="date-chip ${isSelected ? 'active' : ''}" data-date="${value}" aria-pressed="${isSelected}"><span class="date-chip-weekday">${escapeHtml(weekday)}</span><span class="date-chip-day">${escapeHtml(dayLabel)}</span>${count ? `<small>${escapeHtml(count)}</small>` : ''}</button>`);
  }
  target.innerHTML = days.join('');
  target.querySelectorAll('[data-date]').forEach(button => button.addEventListener('click', () => { document.getElementById('booking-date').value = button.dataset.date; searchTrips({ scroll: true }); }));
}

// ---------- routes + live tracking ----------
function formatDuration(minutes) {
  const value = Number(minutes || 0);
  if (!value) return 'Duration not recorded';
  const hours = Math.floor(value / 60);
  const mins = value % 60;
  if (!hours) return mins + ' min';
  return hours + 'h' + (mins ? ' ' + mins + 'm' : '');
}

async function ensureRoutes() {
  if (routesCache) return routesCache;
  try {
    const data = await api('/v1/routes');
    routesCache = data.routes || [];
  } catch (error) { routesCache = []; }
  return routesCache;
}

function routeForName(name) {
  if (!name || !routesCache) return null;
  const low = String(name).toLowerCase();
  return routesCache.find(route => route.route_name.toLowerCase() === low)
    || routesCache.find(route => low.includes(route.destination.toLowerCase()) && low.includes('cubao'))
    || routesCache.find(route => route.route_name.toLowerCase().includes(low))
    || null;
}

async function loadRouteCards() {
  const target = document.getElementById('route-cards');
  if (!target) return;
  const routes = await ensureRoutes();
  if (!routes.length) {
    target.innerHTML = '<p class="unknown">Routes could not be loaded right now.</p>';
    return;
  }
  target.innerHTML = routes.map(route => `
    <button type="button" class="route-card" data-route-origin="${escapeHtml(route.origin)}" data-route-destination="${escapeHtml(route.destination)}">
      <span class="route-card-cities"><strong>${escapeHtml(route.origin)}</strong><span class="route-card-arrow">→</span><strong>${escapeHtml(route.destination)}</strong></span>
      <span class="route-card-meta">${escapeHtml(formatDuration(route.duration_minutes))} · from ${money(route.fare_minor, route.currency || 'PHP')}</span>
    </button>`).join('');
  const originList = document.getElementById('origin-options');
  const destinationList = document.getElementById('destination-options');
  if (originList) originList.innerHTML = [...new Set(routes.map(route => route.origin))].map(value => `<option value="${escapeHtml(value)}"></option>`).join('');
  if (destinationList) destinationList.innerHTML = [...new Set(routes.map(route => route.destination))].map(value => `<option value="${escapeHtml(value)}"></option>`).join('');
  target.querySelectorAll('[data-route-origin]').forEach(button => button.addEventListener('click', () => {
    document.getElementById('booking-origin').value = button.dataset.routeOrigin;
    document.getElementById('booking-destination').value = button.dataset.routeDestination;
    document.getElementById('booking-date').value = localDateString();
    markActiveRouteCard();
    searchTrips({ scroll: true });
  }));
  markActiveRouteCard();
}

function relativeAge(seconds) {
  if (seconds == null) return 'Unknown';
  const s = Math.max(0, Number(seconds));
  if (s < 5) return 'just now';
  if (s < 60) return Math.round(s) + 's ago';
  if (s < 3600) return Math.round(s / 60) + ' min ago';
  return Math.round(s / 3600) + 'h ago';
}

function mapRouteKey(route) {
  const points = route?.points || [];
  if (!points.length) return '';
  return `${route.origin}|${route.destination}|${points[0].join(',')}|${points[points.length - 1].join(',')}|${points.length}`;
}

function destroyTrackingMap() {
  if (trackingMap) { trackingMap.remove(); trackingMap = null; }
  trackingMapKey = '';
  trackingMapBounds = null;
  trackingBusMarker = null;
}

function refreshTrackingMapView() {
  if (!trackingMap) return;
  trackingMap.invalidateSize();
  if (trackingMapBounds) trackingMap.fitBounds(trackingMapBounds, { padding: [34, 34], maxZoom: 12 });
}

// Mounts an OpenStreetMap (Leaflet) map inside the tracking card. Reuses the
// existing map container across the 8-second refresh when the route is unchanged.
function renderRouteMap(route, lat, lon, existingMap = null) {
  const points = route?.points || [];
  const container = document.getElementById('tracking-map');
  if (!container || !points.length) { destroyTrackingMap(); return; }
  if (!window.L) {
    destroyTrackingMap();
    container.innerHTML = `<p class="route-map-fallback">Map could not load right now. Route: ${escapeHtml(route.origin)} to ${escapeHtml(route.destination)}.</p>`;
    return;
  }
  const hasBus = lat != null && lon != null && Number.isFinite(Number(lat)) && Number.isFinite(Number(lon));
  const key = mapRouteKey(route);
  if (existingMap && trackingMap && trackingMapKey === key) {
    // Re-attach the live map to the refreshed card so tiles do not reload/flicker.
    container.replaceWith(existingMap);
    trackingMap.invalidateSize();
    if (trackingBusMarker) {
      if (hasBus) trackingBusMarker.setLatLng([lat, lon]).addTo(trackingMap);
      else trackingMap.removeLayer(trackingBusMarker);
    }
    return;
  }
  destroyTrackingMap();
  trackingMap = L.map(container, { scrollWheelZoom: false, zoomControl: true, attributionControl: true });
  trackingMapKey = key;
  // Esri World Street Map tiles: free, no key, and no per-IP blocking policy
  // (OpenStreetMap's own tile servers can return 403 under their usage policy).
  const tiles = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
    maxZoom: 19,
    attribution: 'Tiles &copy; <a href="https://www.esri.com/" target="_blank" rel="noopener">Esri</a> · map data &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
  }).addTo(trackingMap);
  tiles.on('tileerror', () => {
    if (!document.querySelector('.route-map-tile-error')) {
      const note = document.createElement('p');
      note.className = 'route-map-tile-error';
      note.textContent = 'Map tiles could not load right now.';
      container.appendChild(note);
    }
  });
  const latLngs = points.map(([la, lo]) => [la, lo]);
  L.polyline(latLngs, { color: '#ffffff', weight: 9, opacity: 0.85, lineCap: 'round', lineJoin: 'round', interactive: false }).addTo(trackingMap);
  L.polyline(latLngs, { color: '#175cd3', weight: 4, opacity: 0.95, lineCap: 'round', lineJoin: 'round', interactive: false }).addTo(trackingMap);
  const start = points[0], end = points[points.length - 1];
  L.circleMarker(start, { radius: 6, color: '#175cd3', weight: 3, fillColor: '#ffffff', fillOpacity: 1 })
    .addTo(trackingMap)
    .bindTooltip(route.origin || 'Origin', { permanent: true, direction: 'bottom', className: 'route-map-label', offset: [0, 8] });
  L.circleMarker(end, { radius: 6, color: '#175cd3', weight: 3, fillColor: '#ffffff', fillOpacity: 1 })
    .addTo(trackingMap)
    .bindTooltip(route.destination || 'Destination', { permanent: true, direction: 'top', className: 'route-map-label', offset: [0, -8] });
  if (hasBus) {
    trackingBusMarker = L.marker([lat, lon], {
      icon: L.divIcon({ className: 'route-map-bus-icon', html: '<span class="map-bus-dot"></span>', iconSize: [24, 24], iconAnchor: [12, 12] }),
      keyboard: false,
      title: 'Bus position',
    }).addTo(trackingMap).bindTooltip('Bus', { direction: 'top', offset: [0, -14], className: 'route-map-label' });
  }
  const bounds = L.latLngBounds(latLngs);
  if (hasBus) bounds.extend([lat, lon]);
  trackingMapBounds = bounds;
  trackingMap.fitBounds(bounds, { padding: [34, 34], maxZoom: 12 });
  window.setTimeout(() => { if (trackingMap) trackingMap.invalidateSize(); }, 0);
}

function renderTrackingCard(info) {
  if (!info || info.tracking_status === 'not_found') {
    return `<article class="tracking-card tracking-card-empty">
      <p class="title-4">Bus not found</p>
      <p class="body-5">No bus matches “${escapeHtml(info?.query || '')}”. Try one of the demo buses: PROV-101 to PROV-106 (or fleet numbers P101 to P106).</p>
    </article>`;
  }
  const busNumber = info.bus_number || 'Bus number not recorded';
  const plate = info.plate_number ? ' · Plate ' + escapeHtml(info.plate_number) : '';
  const fleet = info.fleet_number ? ' · Fleet ' + escapeHtml(info.fleet_number) : '';
  const statusMap = {
    on_trip: ['On trip · live', 'live'],
    idle: ['Idle · live signal', 'idle'],
    stale: ['Last known · stale', 'stale'],
    no_live_data: ['No live signal recorded', 'none'],
  };
  const [statusLabel, statusClass] = statusMap[info.tracking_status] || [String(info.tracking_status || 'Status not recorded'), 'none'];
  const loc = info.location || {};
  const hasLocation = loc.latitude != null && loc.longitude != null;
  const route = routeForName(info.route);
  const speed = info.speed_meters_per_second != null ? Math.round(info.speed_meters_per_second * 3.6) + ' km/h' : 'Not recorded';
  const heading = info.heading_degrees != null ? Math.round(info.heading_degrees) + '°' : 'Not recorded';
  const accuracy = info.accuracy_meters != null ? Math.round(info.accuracy_meters) + ' m' : 'Not recorded';
  const source = info.source === 'demo_simulator' ? 'Synthetic demo GPS (sandbox)' : (info.source || 'Not recorded');
  const coordinates = hasLocation ? loc.latitude.toFixed(5) + ', ' + loc.longitude.toFixed(5) : 'Not recorded';
  const updated = info.last_updated ? relativeAge(info.last_update_age_seconds) + ' (' + formatTime(info.last_updated) + ')' : 'Not recorded';
  const routeTitle = info.route || 'No active trip recorded';
  const hasRoute = Boolean(route && route.points?.length);
  return `<article class="tracking-card">
    <div class="tracking-card-head">
      <div>
        <p class="title-3">${escapeHtml(busNumber)}${plate}${fleet}</p>
        <p class="body-5">${escapeHtml(routeTitle)}</p>
      </div>
      <span class="tracking-pill tracking-pill-${statusClass}">${escapeHtml(statusLabel)}</span>
    </div>
    ${hasRoute ? `<div id="tracking-map" class="route-map" role="img" aria-label="Map of ${escapeHtml(route.origin)} to ${escapeHtml(route.destination)} with the latest recorded bus position"></div>` : ''}
    <div class="tracking-stats">
      <div><p class="caption-2">Speed</p><p class="body-5">${escapeHtml(speed)}</p></div>
      <div><p class="caption-2">Heading</p><p class="body-5">${escapeHtml(heading)}</p></div>
      <div><p class="caption-2">GPS accuracy</p><p class="body-5">${escapeHtml(accuracy)}</p></div>
      <div><p class="caption-2">Last updated</p><p class="body-5">${escapeHtml(updated)}</p></div>
      <div><p class="caption-2">Coordinates</p><p class="body-5">${escapeHtml(coordinates)}</p></div>
      <div><p class="caption-2">Source</p><p class="body-5">${escapeHtml(source)}</p></div>
    </div>
    <p class="caption-2 tracking-note">${info.stale ? 'Signal is stale — position is the last recorded fix.' : 'Live position refreshes automatically every 8 seconds on this demo.'} ${route && route.distance_km ? 'Route length about ' + escapeHtml(route.distance_km) + ' km.' : ''}</p>
  </article>`;
}

async function trackBus(busNumber, { auto = false } = {}) {
  const query = String(busNumber || '').trim();
  if (!query) return;
  if (trackingTimer) { clearTimeout(trackingTimer); trackingTimer = null; }
  trackedQuery = query;
  const status = document.getElementById('tracking-status');
  const target = document.getElementById('tracking-result');
  if (!auto) status.textContent = 'Checking live bus position…';
  try {
    await ensureRoutes();
    const result = await api('/v1/buses/' + encodeURIComponent(query) + '/location');
    if (trackedQuery !== query) return;
    const previousMap = document.getElementById('tracking-map');
    target.innerHTML = renderTrackingCard(result);
    const route = routeForName(result.route);
    if (route && route.points?.length) {
      const loc = result.location || {};
      renderRouteMap(route, loc.latitude, loc.longitude, previousMap);
    } else {
      destroyTrackingMap();
    }
    const matchedBus = String(result.bus_number || '').toLowerCase();
    document.querySelectorAll('#tracking-samples [data-bus]').forEach(chip => chip.classList.toggle('active', chip.dataset.bus.toLowerCase() === matchedBus));
    if (result.tracking_status === 'not_found') status.textContent = 'No bus found for that number.';
    else if (result.tracking_status === 'no_live_data') status.textContent = 'Bus found, but no live position has been recorded yet.';
    else status.textContent = (result.bus_number || query) + ' · ' + (result.route || 'no active trip') + (result.stale ? ' · stale' : ' · live demo tracking');
    if (result.tracking_status !== 'not_found') {
      trackingTimer = setTimeout(() => { if (trackedQuery === query) trackBus(query, { auto: true }); }, 8000);
    }
  } catch (error) {
    if (trackedQuery !== query) return;
    status.textContent = 'Could not check location: ' + error.message;
    target.innerHTML = '<div class="inline-error">' + escapeHtml(error.message) + '</div>';
  }
}

async function loadTrackingSamples() {
  const target = document.getElementById('tracking-samples');
  if (!target) return;
  try {
    const vehicles = await api('/v1/vehicles');
    if (!Array.isArray(vehicles) || !vehicles.length) return;
    target.innerHTML = '<span class="caption-2 chip-label">Demo buses:</span>' + vehicles.slice(0, 8).map(vehicle =>
      `<button type="button" class="chip" data-bus="${escapeHtml(vehicle.bus_number)}">${escapeHtml(vehicle.bus_number)}</button>`).join('');
    target.querySelectorAll('[data-bus]').forEach(button => button.addEventListener('click', () => {
      document.getElementById('bus-number').value = button.dataset.bus;
      target.querySelectorAll('[data-bus]').forEach(other => other.classList.toggle('active', other === button));
      trackBus(button.dataset.bus);
    }));
    if (!trackedQuery) {
      const first = vehicles[0].bus_number;
      document.getElementById('bus-number').value = first;
      target.querySelectorAll('[data-bus]').forEach(chip => chip.classList.toggle('active', chip.dataset.bus === first));
      trackBus(first, { auto: true });
    }
  } catch (error) { /* chips are optional */ }
}

document.getElementById('tracking-form').addEventListener('submit', event => {
  event.preventDefault();
  trackBus(document.getElementById('bus-number').value.trim());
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

document.getElementById('booking-search-form').addEventListener('submit', event => { event.preventDefault(); searchTrips({ scroll: true }); });
document.getElementById('switch-location').addEventListener('click', () => { const origin = document.getElementById('booking-origin'); const destination = document.getElementById('booking-destination'); const value = origin.value; origin.value = destination.value; destination.value = value; searchTrips({ scroll: true }); });
// Selecting a route/date from the search fields immediately shows matching trip cards.
['booking-origin', 'booking-destination', 'booking-date'].forEach(id => {
  const field = document.getElementById(id);
  if (field) field.addEventListener('change', () => searchTrips({ scroll: true }));
});
document.getElementById('load-bookings').addEventListener('click', loadBookings);
async function retrieveBooking() {
  const query = document.getElementById('retrieve-booking-query').value.trim();
  const status = document.getElementById('booking-action-status');
  if (!query) { status.textContent = 'Enter a booking reference, passenger name, or ticket ID.'; return; }
  try {
    const [results, tripMap] = await Promise.all([api('/v1/scheduled/bookings/lookup?q=' + encodeURIComponent(query)), loadTripLookup()]);
    document.getElementById('bookings').innerHTML = renderBookings(results, tripMap);
    status.textContent = results.length ? results.length + ' booking' + (results.length === 1 ? '' : 's') + ' found.' : 'No booking found for "' + query + '".';
    bindBookingActions(status, loadBookings);
  } catch (error) { document.getElementById('bookings').innerHTML = '<div class="inline-error">' + escapeHtml(error.message) + '</div>'; }
}
document.getElementById('retrieve-booking').addEventListener('click', retrieveBooking);
document.getElementById('retrieve-booking-query').addEventListener('keydown', event => {
  if (event.key === 'Enter') { event.preventDefault(); retrieveBooking(); }
});

// ---------- view switching (book / track / manage) ----------
function showView(name) {
  const views = Array.from(document.querySelectorAll('.view[data-view]'));
  const valid = views.some(view => view.dataset.view === name) ? name : 'book';
  views.forEach(view => { view.hidden = view.dataset.view !== valid; });
  document.querySelectorAll('[data-view-link]').forEach(link => {
    const active = link.dataset.viewLink === valid;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
  });
  window.scrollTo(0, 0);
  if (valid === 'manage') loadBookings();
  if (valid === 'track') {
    if (!trackedQuery) loadTrackingSamples();
    requestAnimationFrame(refreshTrackingMapView);
  }
  return valid;
}

document.querySelectorAll('[data-view-link]').forEach(link => link.addEventListener('click', event => {
  event.preventDefault();
  const name = showView(link.dataset.viewLink);
  const hash = name === 'book' ? '' : '#' + name;
  history.replaceState(null, '', hash || (window.location.pathname + window.location.search));
}));
window.addEventListener('hashchange', () => {
  const hash = (window.location.hash || '').replace('#', '');
  if (hash === 'track' || hash === 'tracking') showView('track');
  else if (hash === 'manage' || hash === 'booking-management') showView('manage');
  else if (hash === 'book' || hash === 'booking') showView('book');
});

// ---------- query params + initial search ----------
(function initCustomerBooking() {
  const params = new URLSearchParams(window.location.search);
  document.getElementById('booking-origin').value = params.get('origin') || 'EDSA Cubao';
  document.getElementById('booking-destination').value = params.get('destination') || params.get('to') || '';
  document.getElementById('booking-date').value = toInputDate(params.get('date')) || localDateString();
  renderDateRail(document.getElementById('booking-date').value);
  renderBookingSteps('trip');
  const hash = (window.location.hash || '').replace('#', '');
  const initialView = hash === 'track' || hash === 'tracking' ? 'track' : (hash === 'manage' || hash === 'booking-management') ? 'manage' : ('book');
  showView(initialView);
  searchTrips();
  loadRouteCards();
})();
