import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:geolocator/geolocator.dart';
import 'package:latlong2/latlong.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api_service.dart';

/// Customer-facing live bus map, scoped to one selected route so it stays readable.
///
/// Only buses with a recorded GPS fix are drawn; a bus without one is reported as
/// unknown instead of being placed at an invented point. The customer's own position
/// is shown only after the device grants location permission.
class BusMapPage extends StatefulWidget {
  const BusMapPage({super.key, required this.api});

  final ApiService api;

  @override
  State<BusMapPage> createState() => _BusMapPageState();
}

class _BusMapPageState extends State<BusMapPage> {
  static const _defaultCenter = LatLng(14.6, 121.0); // Philippines
  static const _distance = Distance();
  // Labelled assumption only: used when the bus has no recorded speed.
  static const double _assumedAverageMps = 40 * 1000 / 3600;
  final MapController _map = MapController();
  List<Map<String, dynamic>> _routes = [];
  String? _routeId;
  Map<String, dynamic>? _live;
  LatLng? _myPosition;
  String _locationNote = '';
  bool _locating = false;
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

  Future<void> _locateMe() async {
    setState(() {
      _locationNote = 'Reading device location…';
      _locating = true;
    });
    try {
      if (!await Geolocator.isLocationServiceEnabled()) {
        setState(() => _locationNote = 'Location services are off; no position is shown.');
        return;
      }
      var permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
      }
      if (permission == LocationPermission.denied || permission == LocationPermission.deniedForever) {
        setState(() => _locationNote = 'Location permission denied; no position is shown.');
        return;
      }
      Position? position;
      var stale = false;
      try {
        position = await Geolocator.getCurrentPosition().timeout(const Duration(seconds: 15));
      } catch (_) {
        position = await Geolocator.getLastKnownPosition();
        stale = position != null;
        if (position == null) rethrow;
      }
      if (!mounted) return;
      setState(() {
        _myPosition = LatLng(position!.latitude, position.longitude);
        _locationNote = stale ? 'Showing the last known position; a fresh GPS fix was not available.' : '';
      });
      _fitToBuses();
    } catch (error) {
      if (mounted) {
        setState(() => _locationNote = 'Could not read your location (${error.toString().split(':').first}).');
      }
    } finally {
      if (mounted) setState(() => _locating = false);
    }
  }

  String _clean(Object error) => error.toString().replaceFirst('Exception: ', '');

  /// God's Eye View (self-hosted 3D globe) lives on the same host as the API,
  /// port 4173. On a physical phone the API base is a LAN IP, so this keeps
  /// working there too as long as GEV is bound beyond loopback.
  Uri _globeUrl() {
    final api = Uri.parse(widget.api.baseUrl);
    return api.replace(port: 4173, path: '/');
  }

  Future<void> _openGlobe() async {
    final url = _globeUrl();
    try {
      final ok = await launchUrl(url, mode: LaunchMode.externalApplication);
      if (!ok && mounted) {
        setState(() => _locationNote = 'Could not open the 3D globe at $url — is it running?');
      }
    } catch (_) {
      if (mounted) {
        setState(() => _locationNote = 'Could not open the 3D globe at $url — is it running?');
      }
    }
  }

  List<Map<String, dynamic>> get _locatedBuses {
    final buses = (_live?['buses'] as List?) ?? [];
    return buses
        .cast<Map>()
        .where((bus) => bus['location'] != null)
        .map((bus) => bus.cast<String, dynamic>())
        .toList();
  }

  LatLng _busPoint(Map<String, dynamic> bus) {
    final location = bus['location'] as Map;
    return LatLng((location['latitude'] as num).toDouble(), (location['longitude'] as num).toDouble());
  }

  double? _distanceTo(Map<String, dynamic> bus) {
    final me = _myPosition;
    if (me == null || bus['location'] == null) return null;
    return _distance(me, _busPoint(bus));
  }

  String _formatDistance(double meters) {
    if (meters < 1000) return '${meters.round()} m';
    return '${(meters / 1000).toStringAsFixed(1)} km';
  }

  Map<String, dynamic>? _nearestLocatedBus() {
    if (_myPosition == null) return null;
    Map<String, dynamic>? nearest;
    double? best;
    for (final bus in _locatedBuses) {
      final meters = _distanceTo(bus);
      if (meters == null) continue;
      if (best == null || meters < best) {
        best = meters;
        nearest = bus;
      }
    }
    return nearest;
  }

  String _etaLabel(Map<String, dynamic> bus) {
    final meters = _distanceTo(bus);
    if (meters == null) return 'ETA not recorded';
    final speed = ((bus['location'] as Map)['speed_meters_per_second'] as num?)?.toDouble();
    final routeAverage = (_live?['historical_average_speed_mps'] as num?)?.toDouble();
    final double mps;
    final String basis;
    if (speed != null && speed > 1) {
      mps = speed;
      basis = '${(speed * 3.6).round()} km/h recorded speed';
    } else if (routeAverage != null && routeAverage > 1) {
      mps = routeAverage;
      basis = '${(routeAverage * 3.6).round()} km/h route average';
    } else {
      mps = _assumedAverageMps;
      basis = '40 km/h assumed average';
    }
    final minutes = meters / mps / 60;
    final eta = minutes < 1
        ? '<1 min'
        : minutes < 120
            ? '${minutes.round()} min'
            : '${(minutes / 60).toStringAsFixed(1)} h';
    return 'ETA ≈ $eta ($basis)';
  }

  void _fitToBuses() {
    final points = _locatedBuses.map(_busPoint).toList();
    if (_myPosition != null) points.add(_myPosition!);
    if (points.isEmpty) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || points.isEmpty) return;
      _map.fitCamera(CameraFit.coordinates(
        coordinates: points,
        padding: const EdgeInsets.fromLTRB(48, 170, 48, 280),
        maxZoom: 15,
      ));
    });
  }

  @override
  Widget build(BuildContext context) {
    final live = _live;
    final busCount = (live?['bus_count'] as num?)?.toInt() ?? 0;
    final located = (live?['located_count'] as num?)?.toInt() ?? 0;
    final unknowns = (live?['unknowns'] as List?) ?? [];
    final me = _myPosition;
    final buses = _locatedBuses;
    final nearest = _nearestLocatedBus();
    final markers = <Marker>[
      for (final bus in buses)
        Marker(
          point: _busPoint(bus),
          width: 46,
          height: 46,
          child: Tooltip(
            message: '${bus['bus_number'] ?? bus['vehicle_id']} · ${bus['route_name'] ?? ''}',
            child: const Icon(Icons.directions_bus, size: 40, color: Color(0xFF175CD3)),
          ),
        ),
      if (me != null)
        Marker(
          point: me,
          width: 34,
          height: 34,
          child: const Tooltip(
            message: 'Your location',
            child: Icon(Icons.my_location, size: 30, color: Color(0xFFD92D20)),
          ),
        ),
    ];

    return Stack(
      children: [
        Positioned.fill(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(10),
            child: FlutterMap(
              mapController: _map,
              options: MapOptions(
                initialCenter: _defaultCenter,
                initialZoom: 6,
                onMapReady: _fitToBuses,
              ),
              children: [
                // Esri World Street Map: keyless, hotlink-friendly with
                // attribution (OSM servers 403-block some clients; CARTO
                // now requires an API key).
                TileLayer(
                  urlTemplate: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
                  userAgentPackageName: 'com.sandbox.bus_fleet_prototype',
                ),
                if (me != null)
                  PolylineLayer(
                    polylines: [
                      for (final bus in buses)
                        Polyline(points: [me, _busPoint(bus)], strokeWidth: 1.5, color: const Color(0x66000000)),
                    ],
                  ),
                MarkerLayer(markers: markers),
                SimpleAttributionLayer.singleLink(text: 'Tiles © Esri — Source: Esri, HERE, Garmin, OpenStreetMap contributors'),
              ],
            ),
          ),
        ),
        Positioned(
          top: 8,
          left: 8,
          right: 8,
          child: _panel(
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                DropdownButtonHideUnderline(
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
                if (_error.isNotEmpty)
                  Text(_error, style: TextStyle(color: Theme.of(context).colorScheme.error, fontSize: 12)),
                Text(
                  live == null
                      ? 'Select a route to see its buses.'
                      : '$busCount bus${busCount == 1 ? '' : 'es'} on this route · $located with a live location'
                          '${unknowns.isNotEmpty ? ' · ${unknowns.length} without a recorded location' : ''}',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ],
            ),
          ),
        ),
        Positioned(
          right: 12,
          bottom: 216,
          child: Column(
            children: [
              FloatingActionButton.small(
                heroTag: 'locate',
                tooltip: me == null ? 'Show my location' : 'Update my location',
                onPressed: _loading || _locating ? null : _locateMe,
                child: _locating
                    ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                    : Icon(me == null ? Icons.my_location : Icons.gps_fixed),
              ),
              const SizedBox(height: 8),
              FloatingActionButton.small(
                heroTag: 'refresh',
                tooltip: 'Refresh live buses',
                onPressed: _loading ? null : _loadLive,
                child: const Icon(Icons.refresh),
              ),
              const SizedBox(height: 8),
              FloatingActionButton.small(
                heroTag: 'globe',
                tooltip: 'View fleet on the 3D globe',
                onPressed: _openGlobe,
                child: const Icon(Icons.public),
              ),
            ],
          ),
        ),
        Positioned(
          left: 8,
          right: 8,
          bottom: 8,
          child: _panel(
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                if (me != null && nearest != null)
                  Container(
                    margin: const EdgeInsets.only(bottom: 6),
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: const Color(0xFFEFF6FF),
                      borderRadius: BorderRadius.circular(8),
                      border: Border.all(color: const Color(0xFFB2C9F7)),
                    ),
                    child: Text(
                      'Nearest bus · ${nearest['bus_number'] ?? nearest['vehicle_id']} · '
                      '${_formatDistance(_distanceTo(nearest)!)} away · ${_etaLabel(nearest)}',
                      style: const TextStyle(fontSize: 13, color: Color(0xFF101828)),
                    ),
                  ),
                if (me != null)
                  SizedBox(
                    height: 40,
                    child: ListView(
                      scrollDirection: Axis.horizontal,
                      children: [
                        for (final bus in {for (final bus in buses) bus['vehicle_id']: bus}.values)
                          Padding(
                            padding: const EdgeInsets.only(right: 6),
                            child: Chip(
                              visualDensity: VisualDensity.compact,
                              label: Text(
                                '${bus['bus_number'] ?? bus['vehicle_id']} · ${_distanceTo(bus) == null ? 'distance not recorded' : _formatDistance(_distanceTo(bus)!)} away',
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                if (_locationNote.isNotEmpty)
                  Text(_locationNote, style: TextStyle(color: Theme.of(context).colorScheme.error, fontSize: 12)),
                Text(
                  'Bus positions are recorded GPS only; a bus without a fix is not placed on the map. '
                  'ETA is a straight-line estimate, not a promise. Your position is only used on this device view.',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _panel(Widget child) => Container(
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(12),
          boxShadow: const [BoxShadow(color: Color(0x22000000), blurRadius: 12, offset: Offset(0, 4))],
        ),
        child: child,
      );
}
