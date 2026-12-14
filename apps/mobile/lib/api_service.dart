import 'dart:convert';
import 'package:http/http.dart' as http;

class ApiService {
  ApiService({required this.baseUrl, this.role = 'customer', this.actor = 'mobile-test'});
  final String baseUrl;
  String role;
  String actor;

  Uri uri(String path) => Uri.parse(baseUrl + path);

  Future<dynamic> get(String path, {String? roleOverride}) async {
    final response = await http.get(uri(path), headers: _headers(roleOverride));
    return _decode(response);
  }

  Future<dynamic> post(String path, Map<String, dynamic> body, {String? roleOverride}) async {
    final response = await http.post(uri(path), headers: _headers(roleOverride), body: jsonEncode(body));
    return _decode(response);
  }

  Future<dynamic> patch(String path, Map<String, dynamic> body, {String? roleOverride}) async {
    final response = await http.patch(uri(path), headers: _headers(roleOverride), body: jsonEncode(body));
    return _decode(response);
  }

  Map<String, String> _headers(String? roleOverride) => {
        'Content-Type': 'application/json',
        'X-Role': roleOverride ?? role,
        'X-Actor': actor,
      };

  dynamic _decode(http.Response response) {
    final decoded = response.body.isEmpty ? null : jsonDecode(response.body);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw Exception('${response.statusCode}: ${decoded ?? response.body}');
    }
    return decoded;
  }
}
