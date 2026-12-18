import 'package:flutter/material.dart';
import 'package:qr_flutter/qr_flutter.dart';

import 'api_service.dart';

enum _Stage { search, seat, passenger, payment, confirmed }

String _money(int? minor, String currency) {
  if (minor == null) return 'Not recorded';
  return '$currency ${(minor / 100).toStringAsFixed(2)}';
}

String _when(String? iso) {
  if (iso == null || iso.isEmpty) return 'Not recorded';
  final parsed = DateTime.tryParse(iso);
  if (parsed == null) return iso;
  final local = parsed.toLocal();
  String two(int value) => value.toString().padLeft(2, '0');
  return '${local.year}-${two(local.month)}-${two(local.day)} ${two(local.hour)}:${two(local.minute)}';
}

String _text(Object? value) {
  if (value == null || value.toString().isEmpty) return 'Not recorded';
  return value.toString();
}

class CustomerBookingPage extends StatefulWidget {
  const CustomerBookingPage({super.key, required this.api});

  final ApiService api;

  @override
  State<CustomerBookingPage> createState() => _CustomerBookingPageState();
}

class _CustomerBookingPageState extends State<CustomerBookingPage> {
  final _origin = TextEditingController(text: 'EDSA Cubao');
  final _destination = TextEditingController(text: 'San Fernando');
  final _date = TextEditingController();
  final _passengerName = TextEditingController();
  final _passengerContact = TextEditingController();

  _Stage _stage = _Stage.search;
  bool _loading = false;
  String _error = '';
  String _message = '';
  List<Map<String, dynamic>> _trips = [];
  Map<String, dynamic>? _selectedTrip;
  Map<String, dynamic>? _seats;
  int? _selectedSeat;
  Map<String, dynamic>? _reservation;
  Map<String, dynamic>? _confirmation;
  String _paymentReference = '';

  @override
  void dispose() {
    _origin.dispose();
    _destination.dispose();
    _date.dispose();
    _passengerName.dispose();
    _passengerContact.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function() action) async {
    setState(() {
      _loading = true;
      _error = '';
    });
    try {
      await action();
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString().replaceFirst('Exception: ', '').replaceFirst('Exception', '').trim());
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _search() async {
    await _run(() async {
      final query = <String, String>{
        if (_origin.text.trim().isNotEmpty) 'origin': _origin.text.trim(),
        if (_destination.text.trim().isNotEmpty) 'destination': _destination.text.trim(),
        if (_date.text.trim().isNotEmpty) 'date': _date.text.trim(),
        'hide_fully_booked': 'false',
      };
      final result = await widget.api.get('/v1/scheduled/search?${Uri(queryParameters: query).query}') as Map<String, dynamic>;
      final trips = (result['trips'] as List?) ?? [];
      _trips = trips.map((trip) => (trip as Map).cast<String, dynamic>()).toList();
      _selectedTrip = null;
      _seats = null;
      _selectedSeat = null;
      _stage = _Stage.search;
      _message = _trips.isEmpty
          ? 'No trips found; no schedule or price has been invented.'
          : '${_trips.length} trip${_trips.length == 1 ? '' : 's'} found. Schedule, price and seats are server checked.';
    });
  }

  Future<void> _selectTrip(Map<String, dynamic> trip) async {
    await _run(() async {
      final tripId = trip['trip_id'].toString();
      final availability = await widget.api.get('/v1/scheduled/trips/${Uri.encodeComponent(tripId)}/seats') as Map<String, dynamic>;
      _selectedTrip = trip;
      _seats = availability;
      _selectedSeat = null;
      _stage = _Stage.seat;
      _message = '';
    });
  }

  Future<void> _continueToPassenger() async {
    if (_selectedSeat == null) {
      setState(() => _error = 'Pick an available seat first.');
      return;
    }
    setState(() {
      _stage = _Stage.passenger;
      _error = '';
    });
  }

  Future<void> _holdSeat() async {
    final trip = _selectedTrip;
    if (trip == null || _selectedSeat == null) return;
    if (_passengerName.text.trim().isEmpty) {
      setState(() => _error = 'Passenger name is required.');
      return;
    }
    await _run(() async {
      final result = await widget.api.post('/v1/scheduled/reservations/hold', {
        'trip_id': trip['trip_id'],
        'customer_name': _passengerName.text.trim(),
        'customer_contact': _passengerContact.text.trim().isEmpty ? null : _passengerContact.text.trim(),
        'seat_number': _selectedSeat,
        'pickup': trip['origin'],
        'dropoff': trip['destination'],
        'passenger_count': 1,
      }) as Map<String, dynamic>;
      _reservation = result;
      _paymentReference = 'sandbox-mobile-${DateTime.now().microsecondsSinceEpoch}';
      _stage = _Stage.payment;
    });
  }

  Future<void> _pay() async {
    final reservation = _reservation;
    if (reservation == null) return;
    await _run(() async {
      final result = await widget.api.post(
        '/v1/scheduled/reservations/${Uri.encodeComponent(reservation['reservation_id'].toString())}/pay',
        {
          'payment_reference': _paymentReference,
          'idempotency_key': '${reservation['reservation_id']}-mobile-checkout',
          'amount_minor': reservation['price_minor'],
          'currency': reservation['currency'],
        },
      ) as Map<String, dynamic>;
      _confirmation = result;
      _stage = _Stage.confirmed;
    });
  }

  Future<void> _reissue() async {
    final reservationId = _confirmation?['reservation_id'] ?? _reservation?['reservation_id'];
    if (reservationId == null) return;
    await _run(() async {
      _confirmation = await widget.api.post(
        '/v1/scheduled/bookings/${Uri.encodeComponent(reservationId.toString())}/reissue',
        {},
      ) as Map<String, dynamic>;
      _message = 'Ticket reissued by the server.';
    });
  }

  Future<void> _cancel() async {
    final reservationId = _confirmation?['reservation_id'] ?? _reservation?['reservation_id'];
    if (reservationId == null) return;
    await _run(() async {
      await widget.api.post(
        '/v1/scheduled/bookings/${Uri.encodeComponent(reservationId.toString())}/cancel',
        {'reason': 'mobile customer request', 'refund': true},
      );
      _confirmation = null;
      _reservation = null;
      _selectedSeat = null;
      _seats = null;
      _selectedTrip = null;
      _stage = _Stage.search;
      _message = 'Reservation cancelled and refund requested. No ticket remains valid.';
    });
  }

  void _newBooking() {
    setState(() {
      _stage = _Stage.search;
      _selectedTrip = null;
      _seats = null;
      _selectedSeat = null;
      _reservation = null;
      _confirmation = null;
      _error = '';
      _message = '';
    });
  }

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _steps(context),
          if (_error.isNotEmpty) _banner(context, _error, error: true),
          if (_message.isNotEmpty) _banner(context, _message, error: false),
          if (_loading) const Padding(padding: EdgeInsets.symmetric(vertical: 4), child: LinearProgressIndicator()),
          _searchCard(context),
          if (_trips.isNotEmpty && _stage.index <= _Stage.seat.index) ..._trips.map(_tripCard),
          if (_stage == _Stage.seat) _seatCard(context),
          if (_stage == _Stage.passenger) ...[_summaryCard(context), _passengerCard(context)],
          if (_stage == _Stage.payment) ...[_summaryCard(context), _paymentCard(context)],
          if (_stage == _Stage.confirmed) _confirmationCard(context),
          const SizedBox(height: 12),
        ],
      ),
    );
  }

  Widget _steps(BuildContext context) {
    const labels = ['Search', 'Seat', 'Passenger', 'Payment', 'Ticket'];
    final current = switch (_stage) {
      _Stage.search => 0,
      _Stage.seat => 1,
      _Stage.passenger => 2,
      _Stage.payment => 3,
      _Stage.confirmed => 4,
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Wrap(
        spacing: 6,
        runSpacing: 6,
        children: [
          for (var index = 0; index < labels.length; index++)
            Chip(
              label: Text(labels[index]),
              visualDensity: VisualDensity.compact,
              backgroundColor: index == current
                  ? Theme.of(context).colorScheme.primaryContainer
                  : index < current
                      ? Theme.of(context).colorScheme.surfaceContainerHighest
                      : null,
            ),
        ],
      ),
    );
  }

  Widget _banner(BuildContext context, String text, {required bool error}) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: error ? scheme.errorContainer : scheme.secondaryContainer,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(text, style: TextStyle(color: error ? scheme.onErrorContainer : scheme.onSecondaryContainer)),
    );
  }

  Widget _searchCard(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Book a bus ticket', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            Row(children: [
              Expanded(child: TextField(controller: _origin, decoration: const InputDecoration(labelText: 'From', hintText: 'e.g. EDSA Cubao'))),
              const SizedBox(width: 8),
              Expanded(child: TextField(controller: _destination, decoration: const InputDecoration(labelText: 'To', hintText: 'e.g. San Fernando'))),
            ]),
            const SizedBox(height: 8),
            TextField(controller: _date, decoration: const InputDecoration(labelText: 'Trip date (optional)', hintText: 'e.g. 2026-12-20')),
            const SizedBox(height: 8),
            FilledButton.icon(
              onPressed: _loading ? null : _search,
              icon: const Icon(Icons.search),
              label: const Text('Search trips'),
            ),
          ],
        ),
      ),
    );
  }

  Widget _tripCard(Map<String, dynamic> trip) {
    final selected = _selectedTrip?['trip_id'] == trip['trip_id'];
    final fare = (trip['fare_minor'] as num?)?.toInt();
    final currency = _text(trip['currency']);
    return Card(
      shape: selected ? RoundedRectangleBorder(side: BorderSide(color: Theme.of(context).colorScheme.primary, width: 2), borderRadius: BorderRadius.circular(12)) : null,
      child: ListTile(
        leading: Icon(selected ? Icons.directions_bus : Icons.directions_bus_outlined),
        title: Text('${_text(trip['origin'])} → ${_text(trip['destination'])}'),
        subtitle: Text('${_when(trip['scheduled_start'] as String?)} · ${_text(trip['trip_code'])}\n${_text(trip['bus_type'])} · ${_money(fare, currency)}'),
        isThreeLine: true,
        trailing: const Icon(Icons.chevron_right),
        onTap: _loading ? null : () => _selectTrip(trip),
      ),
    );
  }

  Widget _seatCard(BuildContext context) {
    final capacity = (_seats?['capacity'] as num?)?.toInt() ?? 0;
    final unavailable = ((_seats?['unavailable_seats'] as List?) ?? []).map((value) => (value as num).toInt()).toSet();
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Choose a seat', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 4),
            Text('Grey seats are taken or held. ${capacity - unavailable.length} of $capacity available.', style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (var seat = 1; seat <= capacity; seat++)
                  ChoiceChip(
                    label: Text('$seat'),
                    selected: _selectedSeat == seat,
                    onSelected: unavailable.contains(seat)
                        ? null
                        : (selected) => setState(() => _selectedSeat = selected ? seat : null),
                  ),
              ],
            ),
            const SizedBox(height: 8),
            Row(children: [
              TextButton(onPressed: () => setState(() { _stage = _Stage.search; _selectedTrip = null; _seats = null; _selectedSeat = null; }), child: const Text('Back')),
              const Spacer(),
              FilledButton(onPressed: _selectedSeat == null ? null : _continueToPassenger, child: const Text('Continue')),
            ]),
          ],
        ),
      ),
    );
  }

  Widget _summaryCard(BuildContext context) {
    final trip = _selectedTrip;
    if (trip == null) return const SizedBox.shrink();
    final fare = (trip['fare_minor'] as num?)?.toInt();
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('${_text(trip['origin'])} → ${_text(trip['destination'])}', style: Theme.of(context).textTheme.titleMedium),
            Text('${_when(trip['scheduled_start'] as String?)} · ${_text(trip['trip_code'])}'),
            Text('Seat · ${_selectedSeat ?? 'Not recorded'}'),
            Text('Pick up · ${_text(trip['origin'])}'),
            Text('Drop off · ${_text(trip['destination'])}'),
            const Divider(),
            Text('Total fare · ${_money(fare, _text(trip['currency']))}', style: Theme.of(context).textTheme.titleSmall),
          ],
        ),
      ),
    );
  }

  Widget _passengerCard(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Passenger details', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            TextField(controller: _passengerName, decoration: const InputDecoration(labelText: 'Passenger name', hintText: 'e.g. Juan Dela Cruz')),
            const SizedBox(height: 8),
            TextField(controller: _passengerContact, decoration: const InputDecoration(labelText: 'Contact email (test data only)', hintText: 'e.g. juan@example.com')),
            const SizedBox(height: 8),
            Row(children: [
              TextButton(onPressed: () => setState(() => _stage = _Stage.seat), child: const Text('Back')),
              const Spacer(),
              FilledButton(onPressed: _loading ? null : _holdSeat, child: const Text('Hold seat + continue')),
            ]),
          ],
        ),
      ),
    );
  }

  Widget _paymentCard(BuildContext context) {
    final reservation = _reservation;
    if (reservation == null) return const SizedBox.shrink();
    final price = (reservation['price_minor'] as num?)?.toInt();
    final currency = _text(reservation['currency']);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Sandbox payment', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 4),
            Text('No card number, CVV, bank or production payment. The server checks the verified payment, amount, currency, hold and idempotency before issuing a QR ticket.', style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: 8),
            Text('Amount due · ${_money(price, currency)}', style: Theme.of(context).textTheme.titleSmall),
            Text('Reservation · ${_text(reservation['reservation_id'])}', style: Theme.of(context).textTheme.bodySmall),
            Text('Hold expires · ${_text(reservation['hold_expires_at'])}', style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: 8),
            Row(children: [
              TextButton(onPressed: () => setState(() => _stage = _Stage.passenger), child: const Text('Back')),
              const Spacer(),
              FilledButton.icon(
                onPressed: _loading ? null : _pay,
                icon: const Icon(Icons.qr_code),
                label: const Text('Pay sandbox + issue QR ticket'),
              ),
            ]),
          ],
        ),
      ),
    );
  }

  Widget _confirmationCard(BuildContext context) {
    final confirmation = _confirmation;
    if (confirmation == null) return const SizedBox.shrink();
    final ticket = ((confirmation['ticket'] as Map?) ?? {}).cast<String, dynamic>();
    final credential = ticket['credential']?.toString() ?? '';
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Booking confirmed', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 4),
            Text('Server verified sandbox payment and issued a QR ticket. Show this to the conductor; the server verifies it on scan.', style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: 8),
            if (credential.isNotEmpty)
              Center(
                child: Container(
                  color: Colors.white,
                  padding: const EdgeInsets.all(8),
                  child: QrImageView(data: credential, version: QrVersions.auto, size: 220),
                ),
              )
            else
              const Text('No ticket issued; check payment and reconciliation.'),
            const SizedBox(height: 8),
            Text('Ticket · ${_text(ticket['ticket_id'])}', style: Theme.of(context).textTheme.bodySmall),
            Text('Reservation · ${_text(confirmation['reservation_id'])}', style: Theme.of(context).textTheme.bodySmall),
            SelectableText(credential, style: Theme.of(context).textTheme.bodySmall?.copyWith(fontFamily: 'monospace')),
            const SizedBox(height: 8),
            Wrap(spacing: 8, runSpacing: 8, children: [
              OutlinedButton(onPressed: _loading ? null : _reissue, child: const Text('Reissue ticket')),
              OutlinedButton(onPressed: _loading ? null : _cancel, child: const Text('Cancel + refund')),
              FilledButton(onPressed: _newBooking, child: const Text('New booking')),
            ]),
          ],
        ),
      ),
    );
  }
}
