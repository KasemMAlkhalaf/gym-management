import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;

typedef Json = Map<String, dynamic>;

/// `--dart-define=API_URL=https://...` wins; otherwise the local Django server.
String apiBaseUrl() {
  const fromEnv = String.fromEnvironment('API_URL');
  if (fromEnv.isNotEmpty) return fromEnv;
  final android = !kIsWeb && defaultTargetPlatform == TargetPlatform.android;
  return 'http://${android ? '10.0.2.2' : '127.0.0.1'}:8000';
}

class ApiException implements Exception {
  const ApiException(this.status, this.code, this.message);

  final int status;
  final String code;
  final String message;

  @override
  String toString() => message;
}

abstract interface class TokenStore {
  Future<String?> read();
  Future<void> write(String? token);
}

class SecureTokenStore implements TokenStore {
  static const _key = 'gym_token';
  final _storage = const FlutterSecureStorage();

  @override
  Future<String?> read() => _storage.read(key: _key);

  @override
  Future<void> write(String? token) => token == null ? _storage.delete(key: _key) : _storage.write(key: _key, value: token);
}

class MemoryTokenStore implements TokenStore {
  MemoryTokenStore([this._token]);

  String? _token;

  @override
  Future<String?> read() async => _token;

  @override
  Future<void> write(String? token) async => _token = token;
}

/// The gym server's /api/v1: {"data": …} or {"error": {code, message}}.
class Api {
  Api({required String baseUrl, required this.tokens, http.Client? client})
    : _base = '${baseUrl.replaceAll(RegExp(r'/+$'), '')}/api/v1',
      _client = client ?? http.Client();

  final String _base;
  final TokenStore tokens;
  final http.Client _client;

  /// Whether a member is signed in; null while the stored token is being read.
  final signedIn = ValueNotifier<bool?>(null);

  Future<void> restore() async {
    try {
      signedIn.value = await tokens.read() != null;
    } catch (_) {
      signedIn.value = false; // unreadable keystore: sign in again
    }
  }

  Future<dynamic> _send(String method, String path, [Json? body]) async {
    final request = http.Request(method, Uri.parse('$_base/$path'))..headers['Accept'] = 'application/json';
    final token = await tokens.read();
    if (token != null) request.headers['Authorization'] = 'Bearer $token';
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }
    final http.Response response;
    try {
      response = await http.Response.fromStream(await _client.send(request)).timeout(const Duration(seconds: 20));
    } catch (_) {
      throw const ApiException(0, 'network', 'تعذّر الاتصال بالنادي. تحقق من الإنترنت ثم حاول مجدداً.');
    }
    Json? json;
    try {
      json = jsonDecode(utf8.decode(response.bodyBytes)) as Json;
    } catch (_) {}
    if (response.statusCode >= 400 || json == null) {
      final error = json?['error'] as Json?;
      if (response.statusCode == 401 && token != null) {
        await tokens.write(null);
        signedIn.value = false;
      }
      throw ApiException(response.statusCode, '${error?['code'] ?? 'http'}', '${error?['message'] ?? 'تعذّر تنفيذ الطلب. حاول مجدداً.'}');
    }
    return json['data'];
  }

  Future<Json> get(String path) async => await _send('GET', path) as Json;
  Future<List<Json>> list(String path) async => (await _send('GET', path) as List).cast<Json>();
  Future<Json> post(String path, [Json body = const {}]) async => await _send('POST', path, body) as Json;

  Future<void> login(String phone, String password) async {
    final data = await post('login', {'phone': phone, 'password': password});
    await tokens.write('${data['token']}');
    signedIn.value = true;
  }

  Future<void> register({required String name, required String phone, required String password, required int branch}) async {
    final data = await post('register', {'name': name, 'phone': phone, 'password': password, 'branch': branch});
    await tokens.write('${data['token']}');
    signedIn.value = true;
  }

  Future<void> logout() async {
    try {
      await post('logout');
    } catch (_) {} // offline: forget the token here anyway
    await tokens.write(null);
    signedIn.value = false;
  }
}
