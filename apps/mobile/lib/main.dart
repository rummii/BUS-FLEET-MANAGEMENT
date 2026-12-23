import 'dart:convert';

import 'package:flutter/material.dart';

import 'api_service.dart';
import 'bus_map.dart';
import 'customer_booking.dart';

void main() => runApp(const BusFleetApp());

/// Customer-facing sandbox app: booking, route-scoped live map and bus lookup.
///
/// Conductor and maintenance workflows live in their own web/tablet apps; a
/// customer app must not expose staff functions.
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
  final _busNumber = TextEditingController();

  @override
  void dispose() {
    _busNumber.dispose();
    super.dispose();
  }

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
    final pages = [CustomerBookingPage(api: api), BusMapPage(api: api), trackingPage()];
    return Scaffold(
      appBar: AppBar(title: const Text('Fleet Sandbox')),
      body: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(children: [
          Expanded(child: pages[tab]),
          if (output.isNotEmpty) ...[
            const Divider(),
            SizedBox(
              height: 120,
              child: SingleChildScrollView(
                child: SelectableText(output, style: const TextStyle(fontFamily: 'monospace')),
              ),
            ),
          ],
          if (loading) const LinearProgressIndicator(),
        ]),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: tab,
        onDestinationSelected: (value) => setState(() => tab = value),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.person), label: 'Customer'),
          NavigationDestination(icon: Icon(Icons.map), label: 'Map'),
          NavigationDestination(icon: Icon(Icons.location_on), label: 'Track'),
        ],
      ),
    );
  }

  Widget trackingPage() => Column(children: [
        TextField(
          controller: _busNumber,
          decoration: const InputDecoration(labelText: 'Bus number', hintText: 'e.g. PROV-001 or BF-101'),
          onSubmitted: (value) async {
            await run(() => api.get('/v1/buses/${Uri.encodeComponent(value)}/location'));
          },
        ),
        button('Find bus + live + last + stale + accuracy + occupancy + route', () async {
          await run(() => api.get('/v1/buses/${Uri.encodeComponent(_busNumber.text)}/location'));
        }),
      ]);

  Widget button(String label, Future<void> Function() onPressed) =>
      Padding(padding: const EdgeInsets.all(4), child: ElevatedButton(onPressed: onPressed, child: Text(label)));
}
