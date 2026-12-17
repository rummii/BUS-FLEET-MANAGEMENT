# Flutter mobile scaffold (validated in sandbox)

Validated with Flutter 3.50.3 / Dart 3.14.3: `flutter pub get`, `flutter analyze` (no errors or warnings; 2 info-level deprecation notes about `material.dart`), 3 widget tests passing, and a debug APK built (`flutter build apk --debug`). Android platform folder generated with `flutter create . --platforms=android`.

Not yet run on a device or emulator, not release-signed, and not app-store packaged. Requires the Android SDK 36 + Java 17+ toolchain.

Run `flutter run` against the sandbox API. On Android emulator, `http://10.0.2.2:8000`; on physical test device, use the test machine LAN address + `BUS_FLEET_API_BASE`. Never point at production. No production secrets in app.

Roles/modes in scaffold: Customer, Conductor, Fleet Tracking, Conditional Scheduled Booking + Payment + QR + Cancel + Reissue, Electronic Head Count + Random Stopover + Revenue + Correction + Remittance, Assistive AI + Efficiency + Cost + Reconciliation + Maintenance + Financial + Fleet + Conditional components + service + inspection + work order + invoice + approval + correction + report, Conditional Scheduled + QR + Tracking + Booking + Payment + Location permissions.

Production requires OIDC + secure token + device registration/revocation + certificate policy + background-location disclosure + consent + push + offline conflict + app store + testing + privacy + safety + payment + accounting + review. Consumer phone does not replace verified sensors + mechanic + accountant + auditor.
