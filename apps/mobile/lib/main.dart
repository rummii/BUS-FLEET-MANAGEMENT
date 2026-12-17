import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:geolocator/geolocator.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:qr_flutter/qr_flutter.dart';
import 'api_service.dart';

void main() => runApp(const BusFleetApp());

class BusFleetApp extends StatelessWidget {
  const BusFleetApp({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'Bus Fleet Prototype Sandbox',
        theme: ThemeData(useMaterial3: true, colorSchemeSeed: Colors.blue),
        home: const HomePage(),
      );
}

class HomePage extends StatefulWidget {
  const HomePage({super.key});
  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  final api = ApiService(
    baseUrl: const String.fromEnvironment('BUS_FLEET_API_BASE', defaultValue: 'http://127.0.0.1:8000'),
  );
  int tab = 0;
  bool loading = false;
  String output = 'No verified data; unknown is not zero. Sandbox only.';
  String? savedQr;
  String? reservationId;
  String? tripId;
  String? vehicleId;
  String? stopoverId;
  final _busNumber = TextEditingController();

  void show(Object? value) {
    if (!mounted) return;
    setState(() => output = const JsonEncoder.withIndent('  ').convert(value));
  }

  Future<void> run(Future<dynamic> Function() action) async {
    setState(() => loading = true);
    try {
      show(await action());
    } catch (error) {
      show({'error': error.toString(), 'human_review_required': true, 'no_invented_data': true});
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final pages = [customerPage(), conductorPage(), trackingPage(), maintenancePage()];
    return Scaffold(
      appBar: AppBar(title: const Text('Fleet Sandbox')),
      body: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(children: [
          Expanded(child: pages[tab]),
          const Divider(),
          Expanded(
            child: SingleChildScrollView(
              child: SelectableText(output, style: const TextStyle(fontFamily: 'monospace')),
            ),
          ),
          if (loading) const LinearProgressIndicator(),
        ]),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: tab,
        onDestinationSelected: (value) => setState(() => tab = value),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.person), label: 'Customer'),
          NavigationDestination(icon: Icon(Icons.business_center), label: 'Conductor'),
          NavigationDestination(icon: Icon(Icons.location_on), label: 'Track'),
          NavigationDestination(icon: Icon(Icons.build), label: 'Maintenance'),
        ],
      ),
    );
  }

  Widget customerPage() => SingleChildScrollView(child: Column(children: [
        button('Load scheduled trips', () async { api.role='customer'; await run(() => api.get('/v1/scheduled/trips')); }),
        button('Load provincial trips', () async { api.role='customer'; await run(() => api.get('/v1/trips')); }),
        button('Load my bookings', () async { api.role='customer'; await run(() => api.get('/v1/scheduled/bookings')); }),
        button('Pay latest reservation sandbox', () async {
          if (reservationId == null) return show({'info': 'Create reservation on web or conductor; reservation id unknown.'});
          setState(() => loading = true);
          try {
            final result = await api.post('/v1/scheduled/reservations/$reservationId/pay', {'payment_reference': 'sandbox-${DateTime.now().microsecondsSinceEpoch}', 'idempotency_key': '$reservationId-checkout'}) as Map<String, dynamic>;
            final ticket = result['ticket'] as Map<String, dynamic>?;
            if (ticket?['credential'] != null && mounted) setState(() => savedQr = ticket!['credential'].toString());
            show(result);
          } catch (error) { show({'error': error.toString(), 'no_ticket_without_verified_payment': true}); } finally { if (mounted) setState(() => loading = false); }
        }),
        button('Cancel latest reservation', () async {
          if (reservationId == null) return show({'info': 'No reservation id known; nothing invented.'});
          await run(() => api.post('/v1/scheduled/bookings/$reservationId/cancel', {'reason': 'mobile customer request', 'refund': true}));
        }),
        button('Reissue latest ticket', () async { if (reservationId != null) await run(() => api.post('/v1/scheduled/bookings/$reservationId/reissue', {})); }),
        if (savedQr != null) SizedBox(width: 240, height: 240, child: QrImageView(data: savedQr!)),
      ]));

  Widget conductorPage() => SingleChildScrollView(child: Column(children: [
        button('Start test trip', () async {
          api.role='conductor';
          final vehicle = await api.post('/v1/vehicles', {'bus_number': 'MOBILE-001', 'capacity': 30}, roleOverride:'fleet_manager') as Map<String,dynamic>;
          vehicleId=vehicle['vehicle_id']?.toString();
          final trip = await api.post('/v1/trips', {'vehicle_id': vehicleId, 'conductor_id': 'mobile-conductor'}) as Map<String,dynamic>;
          tripId=trip['trip_id']?.toString();
          show(trip);
        }),
        button('Send GPS + trip location', () async {
          if (tripId == null || vehicleId == null) return show({'error': 'trip + vehicle unknown; start trip first.'});
          if (!await Geolocator.isLocationServiceEnabled()) return show({'error': 'location disabled', 'no_location_invented': true});
          var permission=await Geolocator.checkPermission();
          if (permission==LocationPermission.denied) permission=await Geolocator.requestPermission();
          if (permission==LocationPermission.denied || permission==LocationPermission.deniedForever) return show({'error': 'location permission denied', 'no_location_invented': true});
          final p=await Geolocator.getCurrentPosition();
          await run(() => api.post('/v1/device/location', {'vehicle_id': vehicleId, 'trip_id': tripId, 'latitude': p.latitude, 'longitude': p.longitude, 'accuracy_meters': p.accuracy, 'speed_meters_per_second': p.speed, 'heading_degrees': p.heading, 'timestamp': p.timestamp.toUtc().toIso8601String(), 'event_id': 'mobile-${DateTime.now().microsecondsSinceEpoch}', 'source': 'android_phone'}));
        }),
        button('Add +1 boarding random stopover', () async { await addStopover(boarding:1, paying:1); }),
        button('Add +1 alighting random stopover', () async { await addStopover(alighting:1); }),
        button('Add paying revenue stopover', () async { await addStopover(boarding:1, paying:1, revenueMinor:100); }),
        button('Scan QR + validate server', () async {
          final navigator=Navigator.of(context);
          final result=await navigator.push(MaterialPageRoute(builder: (_) => const ScannerPage()));
          if (result is String && result.isNotEmpty) await run(() => api.post('/v1/ticket-scans', {'credential': result, 'scan_event_id': 'scan-${DateTime.now().microsecondsSinceEpoch}', 'trip_id': tripId, 'scan_type': 'check_in', 'scan_timestamp': DateTime.now().toUtc().toIso8601String()}));
        }),
        button('Correct last stopover revenue', () async {
          if (stopoverId==null) return show({'error':'stopover id unknown'});
          await run(() => api.post('/v1/stopovers/$stopoverId/correct', {'field_name':'revenue_minor','corrected_value':100,'reason':'conductor correction + evidence + verification; original preserved','evidence_ids':[]}));
        }),
        button('Show reconciliation + efficiency + conditional cost', () async { if (tripId != null) await run(() async { return {'reconciliation': await api.get('/v1/trips/$tripId/reconciliation'), 'efficiency': await api.get('/v1/efficiency/trips/$tripId'), 'cost': await api.get('/v1/trips/$tripId/cost')}; }); }),
        button('Prepare assistive AI + evidence + review', () async { if (tripId != null) await run(() => api.post('/v1/trips/$tripId/ai-report', {})); }),
      ]));

  Future<void> addStopover({int boarding=0, int alighting=0, int paying=0, int revenueMinor=0}) async {
    if (tripId==null) return show({'error':'trip id unknown; no invented stopover'});
    api.role='conductor';
    try { show(await api.post('/v1/trips/$tripId/stopovers', {'start_time': DateTime.now().toUtc().toIso8601String(), 'boarding': boarding, 'alighting': alighting, 'paying': paying, 'revenue_minor': revenueMinor > 0 ? revenueMinor : null, 'source':'conductor'}) as Map<String,dynamic>); } catch(e){ show({'error':e.toString()}); }
  }

  Widget trackingPage() => Column(children: [
        TextField(controller: _busNumber, decoration: const InputDecoration(labelText: 'Bus number', hintText: 'e.g. PROV-001 or BF-101'), onSubmitted: (value) async { await run(() => api.get('/v1/buses/${Uri.encodeComponent(value)}/location')); }),
        button('Find bus + live + last + stale + accuracy + occupancy + route', () async { await run(() => api.get('/v1/buses/${Uri.encodeComponent(_busNumber.text)}/location')); }),
      ]);

  Widget maintenancePage() => SingleChildScrollView(child: Column(children: [
        button('Separate tablet service roster + tire + brake + mechanical', () async { api.role='mechanic'; await run(() => api.get('/v1/maintenance/service-roster')); }),
        button('Conditional inspection + correction + work order', () async { api.role='mechanic'; await run(() => api.get('/v1/maintenance/work-orders')); }),
        button('Financial + invoice + payment + approval + reconciliation', () async { api.role='finance'; await run(() => api.get('/v1/financial-controls')); }),
        button('Assistive AI + evidence + conditional + report + review', () async { api.role='mechanic'; await run(() => api.post('/v1/maintenance/ai-report', {})); }),
      ]));

  Widget button(String label, Future<void> Function() onPressed) => Padding(padding:const EdgeInsets.all(4), child: ElevatedButton(onPressed:onPressed, child:Text(label)));
}

class ScannerPage extends StatefulWidget { const ScannerPage({super.key}); @override State<ScannerPage> createState()=>_ScannerPageState(); }
class _ScannerPageState extends State<ScannerPage> { bool returned=false; @override Widget build(BuildContext context)=>Scaffold(appBar:AppBar(title:const Text('QR scan; server verifies')), body:MobileScanner(onDetect:(capture){ final value=capture.barcodes.isEmpty?null:capture.barcodes.first.rawValue; if(value!=null && !returned){ returned=true; Navigator.of(context).pop(value); } })); }
