# Flutter mobile scaffold (validated in sandbox)

Validated with Flutter 3.50.3 / Dart 3.14.3: `flutter pub get`, `flutter analyze` (no errors or warnings; info-level deprecation notes about `material.dart`), 4 widget tests passing, and a debug APK built (`flutter build apk --debug`) and run on the sandbox Android emulator. Android platform folder generated with `flutter create . --platforms=android`.

Not release-signed and not app-store packaged. Requires the Android SDK 36 + Java 17+ toolchain.

Run `flutter run` against the sandbox API. On Android emulator, `http://10.0.2.2:8000`; on physical test device, use the test machine LAN address + `BUS_FLEET_API_BASE`. Never point at production. No production secrets in app.

Roles/modes in scaffold: Customer booking (search, trip list, seat map, passenger, sandbox payment, QR ticket), route-scoped live bus map with the customer's position, distance and labelled ETA, and Fleet Tracking by bus number. Conductor and maintenance workflows live in their own web/tablet apps; the customer app does not expose staff functions.

Production requires OIDC + secure token + device registration/revocation + certificate policy + background-location disclosure + consent + push + offline conflict + app store + testing + privacy + safety + payment + accounting + review. Consumer phone does not replace verified sensors + mechanic + accountant + auditor.
