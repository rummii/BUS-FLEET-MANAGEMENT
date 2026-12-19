import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';

import 'api_service.dart';

/// Customer-facing live bus map, scoped to one selected route so it stays readable.
///
/// Only buses with a recorded GPS fix are drawn; a bus without one is reported as
/// unknown instead of being placed at an invented point.
class BusMapPage extends StatefulWidget {
  const BusMapPage({super.key, required this.api});

  final ApiService api;

  @override
  State<BusMapPage> createState() => _BusMapPageState();
}

class _BusMapPageState extends State<BusMapPage> {
  static const _defaultCenter = LatLng(14.6, 121.0); // Philippines
  final MapController _map = MapController();
  List<Map<String, dynamic>> _routes = [];
  String? _routeId;
  Map<String, dynamic>? _live;
  bool _loading = false;
  String _error = '';

  @override
  void initState() {
    super.initState();
    _loadRoutes();
  }

  Future<void> _loadRoutes() async {
    setState(() {
      _loading = true;
      _error = '';
    });
    try {
      final data = await widget.api.get('/v1/scheduled/trips') as List;
      _routes = data.map((trip) => (trip as Map).cast<String, dynamic>()).toList();
      _routeId ??= _routes.isNotEmpty ? _routes.first['trip_id'].toString() : null;
      await _loadLive();
    } catch (error) {
      _error = _clean(error);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _loadLive() async {
    final id = _routeId;
    if (id == null) return;
    setState(() {
      _loading = true;
      _error = '';
    });
    try {
      final data = await widget.api.get('/v1/scheduled/trips/${Uri.encodeComponent(id)}/live-buses') as Map<String, dynamic>;
      setState(() => _live = data);
      _fitToBuses();
    } catch (error) {
      _error = _clean(error);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  String _clean(Object error) => error.toString().replaceFirst('Exception: ', '');

  List<Map<String, dynamic>> get _locatedBuses {
    final buses = (_live?['buses'] as List?) ?? [];
    return buses
        .cast<Map>()
        .where((bus) => bus['location'] != null)
        .map((bus) => bus.cast<String, dynamic>())
        .toList();
  }

  void _fitToBuses() {
    final points = _locatedBuses
        .map((bus) => LatLng(
              ((bus['location'] as Map)['latitude'] as num).toDouble(),
              ((bus['location'] as Map)['longitude'] as num).toDouble(),
            ))
        .toList();
    if (points.isEmpty) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || points.isEmpty) return;
      if (points.length == 1) {
        _map.move(points.first, 14);
      } else {
        _map.fitCamera(CameraFit.bounds(bounds: LatLngBounds.fromPoints(points), padding: const EdgeInsets.all(64)));
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final live = _live;
    final busCount = (live?['bus_count'] as num?)?.toInt() ?? 0;
    final located = (live?['located_count'] as num?)?.toInt() ?? 0;
    final unknowns = (live?['unknowns'] as List?) ?? [];
    final markers = _locatedBuses.map((bus) {
      final location = bus['location'] as Map;
      final label = '${bus['bus_number'] ?? bus['vehicle_id']} · ${bus['route_name'] ?? ''}';
      return Marker(
        point: LatLng((location['latitude'] as num).toDouble(), (location['longitude'] as num).toDouble()),
        width: 46,
        height: 46,
        child: Tooltip(
          message: label,
          child: const Icon(Icons.directions_bus, size: 40, color: Color(0xFF175CD3)),
        ),
      );
    }).toList();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 12),
          decoration: BoxDecoration(border: Border.all(color: const Color(0xFF8794AA)), borderRadius: BorderRadius.circular(6)),
          child: DropdownButtonHideUnderline(
            child: DropdownButton<String>(
              value: _routeId,
              isExpanded: true,
              hint: const Text('No scheduled routes yet'),
              items: _routes
                  .map((route) => DropdownMenuItem(
                        value: route['trip_id'].toString(),
                        child: Text(
                          '${route['trip_code'] ?? ''} · ${route['origin'] ?? ''} → ${route['destination'] ?? ''}',
                          overflow: TextOverflow.ellipsis,
                        ),
                      ))
                  .toList(),
              onChanged: (value) {
                setState(() => _routeId = value);
                _loadLive();
              },
            ),
          ),
        ),
        const SizedBox(height: 6),
        if (_error.isNotEmpty)
          Text(_error, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        Text(
          live == null
              ? 'Select a route to see its buses.'
              : '$busCount bus${busCount == 1 ? '' : 'es'} on this route · $located with a live location'
                  '${unknowns.isNotEmpty ? ' · ${unknowns.length} without a recorded location' : ''}',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        const SizedBox(height: 6),
        Expanded(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(10),
            child: FlutterMap(
              mapController: _map,
              options: const MapOptions(initialCenter: _defaultCenter, initialZoom: 6),
              children: [
                TileLayer(
                  urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                  userAgentPackageName: 'com.sandbox.bus_fleet_prototype',
                ),
                MarkerLayer(markers: markers),
                SimpleAttributionLayer.singleLink(text: 'OpenStreetMap contributors'),
              ],
            ),
          ),
        ),
        const SizedBox(height: 6),
        Row(
          children: [
            Expanded(
              child: Text(
                'Locations are recorded GPS only; a bus without a fix is not placed on the map.',
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ),
            IconButton(
              onPressed: _loading ? null : _loadLive,
              icon: const Icon(Icons.refresh),
              tooltip: 'Refresh live buses',
            ),
          ],
        ),
      ],
    );
  }
}
