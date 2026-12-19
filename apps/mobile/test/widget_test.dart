import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:bus_fleet_prototype/main.dart';

void main() {
  testWidgets('home shows the three customer modes and honest placeholder output', (tester) async {
    await tester.pumpWidget(const BusFleetApp());

    expect(find.text('Fleet Sandbox'), findsOneWidget);
    for (final label in ['Customer', 'Map', 'Track']) {
      expect(find.text(label), findsOneWidget);
    }
    expect(find.textContaining('unknown is not zero'), findsOneWidget);
    expect(find.byType(NavigationBar), findsOneWidget);
    expect(find.text('Conductor'), findsNothing);
    expect(find.text('Maintenance'), findsNothing);
  });

  testWidgets('customer tab shows the booking flow search form', (tester) async {
    await tester.pumpWidget(const BusFleetApp());

    expect(find.text('Book a bus ticket'), findsOneWidget);
    expect(find.text('From'), findsOneWidget);
    expect(find.text('To'), findsOneWidget);
    expect(find.text('Search trips'), findsOneWidget);
    expect(find.text('EDSA Cubao'), findsOneWidget);
  });

  testWidgets('switching to the Track tab shows the bus number field', (tester) async {
    await tester.pumpWidget(const BusFleetApp());

    await tester.tap(find.text('Track'));
    await tester.pumpAndSettle();

    expect(find.text('Find bus + live + last + stale + accuracy + occupancy + route'), findsOneWidget);
    expect(find.byType(TextField), findsOneWidget);
  });

  testWidgets('no API call is made on startup', (tester) async {
    await tester.pumpWidget(const BusFleetApp());
    await tester.pump();

    // Nothing should be loading until a button is tapped.
    expect(find.byType(LinearProgressIndicator), findsNothing);
  });
}
