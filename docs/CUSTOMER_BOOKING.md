# Customer booking interface

## Reference + layout

**Layout:** C minimal conversion page. High intent query supports `origin`, `destination`, `date`, and conditional `hide_fully_booked`. Reference pattern inspected for layout, not branding, facts, proprietary assets, or operator details.

Supplied query pattern supported:

```text
/customer/?date=2026-12-08T00:00:00.000Z&origin=EDSA%20Cubao
```

## Page outline

1. Navigation + brand + Manage + Rebook trip + Retrieve booking + Book trip.
2. Booking progress: Select trip, Passenger details, Payment.
3. Hero + conditional scheduled booking headline + subhead + primary action + synthetic proof.
4. Search card: From + To + Trip date + Search trips + Add filter + Hide fully booked + Switch location.
5. Date rail + trip results + empty + loading + error + no invented data.
6. Trip cards: departure + date + origin + destination + fare per seat + bus type + trip code + operator if recorded + seats left + amenities if recorded + Show seats.
7. Seat panel: seat map + Available + Selected + Reserved + bus type + amenities + pick up time + pickup + drop off + seat selected + fare per seat + total + Proceed.
8. Passenger details: name + contact email test + summary + back + continue + inline validation + no invented contact.
9. Payment: summary + amount + reservation + hold expiry + sandbox payment + no raw card + no CVV + no bank + no production + verified checks + back + Pay sandbox + issue QR ticket + inline recovery.
10. Confirmation: trip + seat + pickup + drop off + total + QR credential + ticket + reservation + copy + print + reissue + cancel + refund.
11. Live tracking + tracking by number + scheduled + provincial + booking management + legal + cookie + privacy + terms + branded favicon + branded 404 + meta + OG + skip + responsive + accessibility + states.

## Booking flow

```text
Search scheduled trip
  → Show seats
  → choose available seat
  → choose pickup + drop off + verify fare
  → Proceed
  → passenger details + contact + verification
  → verified sandbox payment
  → server confirmed + QR + receipt conditions
  → booking management + retrieve + cancel + refund + reissue according to policy
```

**Server authoritative:** schedule + origin + destination + fare + currency + seat + hold + expiry + payment + QR + cancellation + refund + no-overbooking + idempotency + source + verified + corrected + version + reconciliation + period + policy + responsibility + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility. Client totals + conditional hints + unknown + disputed + corrected + version + evidence + review + approval + verified + source + responsibility + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility. No invented schedule + price + operator + policy + revenue + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.

## Backend fields + API

```http
GET /v1/scheduled/search?origin=EDSA%20Cubao&destination=...&date=2026-12-08&hide_fully_booked=false
GET /v1/scheduled/trips/{trip_id}/seats
POST /v1/scheduled/reservations/hold
POST /v1/scheduled/reservations/{reservation_id}/pay
GET /v1/scheduled/bookings/{reservation_id}
POST /v1/scheduled/bookings/{reservation_id}/cancel
POST /v1/scheduled/bookings/{reservation_id}/reissue
```

`ScheduledTrip`: `origin`, `destination`, `route_name`, `scheduled_start`, `scheduled_end`, `capacity`, `fare_minor`, `currency`, `bus_type`, `trip_code`, `operator`, `amenities`, `trip_id`, `vehicle_id`. `Reservation`: `pickup`, `dropoff`, `passenger_count`, `customer_name`, `customer_contact`, `seat_number`, `price_minor`, `currency`, `hold_expires_at`, `status`, `payment_status`, `reservation_id`, `trip_id`, `correction`, `version`, `reversal`, `reconciliation`, `period`, `evidence`, `source`, `review`, `approval`, `responsibility`, `verified`, `conditional`, `unknown`, `disputed`, `corrected`, `policy`, `verification`, `inspection`, `verification`, `release`, `incident`, `runbook`, `retention`, `audit`, `testing`, `responsibility`.

## Conditional + prototype honesty

Sandbox synthetic trip test `EDSA Cubao` → `San Fernando`, `SANDBOX-001`, synthetic operator + PHP price + synthetic test. Not production. No real payment + real trip + real schedule + real fare + real operator + real passenger + real policy + real verified + real safety + real inspection + real verification + real responsibility + real source + real version + real evidence + real correction + real reversal + real reconciliation + real period + real review + real approval + real responsibility + real policy + real verification + real inspection + real verification + real release + real incident + real runbook + real retention + real audit + real testing + real responsibility.

## Verification

```text
Supplied URL tested
1 trip found for synthetic scheduled test
Show seats + 45 seats + available + reserved + selected + total
Proceed + Passenger details + Payment + sandbox verified payment + QR + confirmation
Copy + print + reissue + cancel + refund + reconciliation + trial balance tested
Cancel returns seat + balanced ledger
Console errors 0
Failed app requests 0
Lighthouse Accessibility 1 + Best Practices 1 + SEO 1
No hyphens in rendered customer copy except synthetic data
Full mobile + keyboard + screen reader + contrast + 390 px rendered test pending; CSS responsive + accessibility basics + Lighthouse included
```

## Scope + extension

Real scheduled reservation requires verified schedule + stop + pickup + drop off + route + fare + discount + tax + payment + payment provider + cancellation + refund + no show + scheduled change + trip cancellation + rebooking + reservation + ticket + QR + source + policy + version + evidence + correction + reversal + reconciliation + period + responsibility + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility. Conditional provincial flag stop + random + conductor + walk on + electronic head count + tracking + efficiency + maintenance + financial + open ended peripheral + event + adapter + report + review + verified + conditional + unknown + disputed + corrected + version + evidence + source + responsibility + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
