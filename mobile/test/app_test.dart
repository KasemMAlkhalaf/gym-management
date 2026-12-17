import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:gym_pro/api.dart';
import 'package:gym_pro/main.dart';
import 'package:gym_pro/ui.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// The gym server's contract (gym/api.py), in memory.
class FakeGym {
  FakeGym({String? token}) : store = MemoryTokenStore(token);

  final MemoryTokenStore store;
  final calls = <String>[];
  Json? event;
  Json? mandate;
  bool approved = false, down = false, subscribed = true;
  int tokensMade = 0;

  late final api = Api(baseUrl: 'http://gym.test', tokens: store, client: MockClient(_handle));

  static const sauna = {'id': 1, 'name': 'الساونا', 'icon': 'thermometer-half', 'description': ''};
  static const plus = {'id': 1, 'name': 'بلس', 'days': 30, 'price': 250000, 'description': '', 'features': [sauna]};
  static const vip = {'id': 2, 'name': 'VIP', 'days': 30, 'price': 400000, 'description': '', 'features': [sauna]};
  Json? get sub => !subscribed ? null : {'id': 5, 'plan': plus, 'start': '2026-12-01', 'end': '2026-12-30', 'current': true, 'days_left': 14, 'price': 250000, 'balance': 50000};

  http.Response _json(Object? data, [int status = 200]) => http.Response.bytes(utf8.encode(jsonEncode(status >= 400 ? {'error': data} : {'data': data})), status);

  Future<http.Response> _handle(http.Request r) async {
    final path = r.url.path.replaceFirst('/api/v1/', '');
    calls.add('${r.method} $path ${r.body}'.trim());
    if (down) throw http.ClientException('down');
    if (path == 'login') {
      return jsonDecode(r.body)['password'] == 'good'
          ? _json({'token': 'tok', 'member': {}})
          : _json({'code': 'invalid_credentials', 'message': 'رقم الهاتف أو كلمة المرور غير صحيحة.'}, 401);
    }
    if (path == 'branches') {
      return _json([{'id': 1, 'name': 'فرع المزة', 'address': 'دمشق', 'phone': '0112345601'}, {'id': 2, 'name': 'فرع المالكي', 'address': '', 'phone': ''}]);
    }
    if (path == 'register') {
      final body = jsonDecode(r.body) as Json;
      if (body['phone'] == '0999000011') {
        return _json({'code': 'phone_taken', 'message': 'هذا الرقم مسجّل في النادي.'}, 409);
      }
      return _json({'token': 'tok', 'member': {'id': 2, 'name': body['name'], 'phone': body['phone'], 'branch': 'فرع المالكي'}});
    }
    if (path == 'forgot') {
      return _json({'message': 'وصل طلبك.', 'branches': [{'id': 1, 'name': 'فرع المزة', 'address': 'دمشق', 'phone': '0112345601'}]});
    }
    if (r.headers['Authorization'] != 'Bearer tok') return _json({'code': 'unauthenticated', 'message': 'يجب تسجيل الدخول.'}, 401);
    const names = ['السبت', 'الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة'];
    final charge = {'id': 9, 'kind': 'charge', 'plan': 'VIP', 'amount': 400000, 'link': 'teryaqpay://pay/pi_1', 'error': '', 'end': null};
    final auto = {'id': 3, 'kind': 'mandate', 'plan': 'بلس', 'amount': 250000, 'link': 'teryaqpay://mandate/mnd_1', 'error': ''};
    switch (path) {
      case 'home':
        return _json({
          'member': {'id': 1, 'name': 'رامي', 'phone': '09'}, 'subscription': sub, 'inside_since': event == null ? null : '17:30', 'last_event': 0,
          'week': {'start': '2026-12-12', 'end': '2026-12-18', 'total': '1 س 30 د', 'count': 1, 'back': int.parse(r.url.queryParameters['week'] ?? '0'), 'days': [
            for (final (i, n) in names.indexed)
              {'name': n, 'date': '2026-12-${12 + i}', 'minutes': i == 1 ? 90 : 0, 'text': i == 1 ? '1 س 30 د' : '0 د', 'today': i == 5, 'future': i > 5,
               'visits': [if (i == 1) {'in': '17:30', 'out': '19:00', 'open': false}]},
          ]},
        });
      case 'qr':
        return _json({'event': event, 'token': r.url.queryParameters['new'] == '1' ? 'code-${++tokensMade}' : null, 'refresh_seconds': 20});
      case 'subscription':
        return _json({'current': sub, 'history': [?sub], 'plans': [plus, vip], 'next_start': '2026-12-31', 'bank_enabled': true});
      case 'payments':
        return _json({'payments': [{'id': 1, 'date': '2026-12-01', 'amount': 200000, 'method': 'cash', 'method_label': 'نقداً', 'plan': 'بلس', 'note': ''}],
          'total': 200000, 'mandate': mandate, 'stopped': null, 'failed': [], 'bank_enabled': true});
      case 'pay':
        return _json({...charge, 'status': 'pending', 'status_label': ''});
      case 'charges/9':
        return _json({...charge, 'status': approved ? 'succeeded' : 'pending', 'status_label': '', 'end': approved ? '2027-01-29' : null});
      case 'autopay':
        return _json({...auto, 'status': 'pending', 'status_label': ''});
      case 'autopay/3':
        if (approved) mandate = {...auto, 'status': 'active', 'status_label': 'مفعّل'};
        return _json(mandate ?? {...auto, 'status': 'pending', 'status_label': ''});
      case 'autopay/3/stop':
        mandate = null;
        return _json({...auto, 'status': 'ended', 'status_label': 'متوقف'});
      case 'courses':
        return _json([
          {'id': 1, 'title': 'أساسيات القوة', 'description': '', 'level': 'مبتدئ', 'trainer': null, 'unlocked': true, 'needs': null, 'count': 1},
          {'id': 2, 'title': 'متقدم', 'description': '', 'level': 'متقدم', 'trainer': null, 'unlocked': false, 'needs': 'الكورسات المتقدمة', 'count': 3},
        ]);
      case 'courses/1':
        const pose = {'head': [100, 14], 'torso': [[100, 31], [100, 76]], 'arm': [[100, 31], [95, 50], [104, 78]], 'legs': [[[100, 76], [105, 110], [100, 145], [111, 147]]]};
        return _json({'exercises': [{'id': 1, 'name': 'سكوات', 'muscles': 'الفخذ', 'equipment': 'بار', 'sets': 3, 'reps': '8-10', 'rest': 90,
          'steps': ['قف مستقيماً', 'انزل ببطء'], 'mistakes': ['رفع الكعبين'], 'breathing': '', 'video': '', 'figure': {'props': ['shoulder'], 'poses': [pose, pose]}}]});
    }
    return _json({'code': 'not_found', 'message': path}, 404);
  }
}

Future<void> start(WidgetTester tester, FakeGym gym) async {
  tester.view.physicalSize = const Size(1080, 3600);
  tester.view.devicePixelRatio = 2.6;
  addTearDown(tester.view.reset);
  addTearDown(() => tester.pumpWidget(const SizedBox())); // stops the timers
  await tester.pumpWidget(GymApp(api: gym.api));
  await settle(tester);
}

/// The screens keep polling and animating, so pumpAndSettle would never end.
Future<void> settle(WidgetTester tester, [int seconds = 1]) async {
  for (var i = 0; i < seconds * 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> tap(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.tap(f);
  await settle(tester);
}

void main() {
  test('money and dates', () {
    expect(money(1400000), '1,400,000 ل.س');
    expect(money(500), '500 ل.س');
    expect(day('2026-12-17'), '17/12/2026');
  });

  testWidgets('sign in: a wrong password says so, the right one opens the door code and the week', (tester) async {
    final gym = FakeGym();
    await start(tester, gym);
    await tester.enterText(find.byKey(const ValueKey('phone')), '0999000011');
    await tester.enterText(find.byKey(const ValueKey('password')), 'bad');
    await tap(tester, find.byKey(const ValueKey('login')));
    expect(find.text('رقم الهاتف أو كلمة المرور غير صحيحة.'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('password')), 'good');
    await tap(tester, find.byKey(const ValueKey('login')));
    expect(find.byKey(const ValueKey('qr')), findsOneWidget);
    expect(find.text('السبت'), findsOneWidget);
    expect(find.text('من 17:30 إلى 19:00'), findsOneWidget);
  });

  testWidgets('a new member makes an account with a branch and lands inside', (tester) async {
    final gym = FakeGym();
    await start(tester, gym);
    await tap(tester, find.byKey(const ValueKey('register')));
    await tester.enterText(find.byKey(const ValueKey('reg-name')), 'هبة الخطيب');
    await tester.enterText(find.byKey(const ValueKey('reg-phone')), '0999000011');
    await tester.enterText(find.byKey(const ValueKey('reg-password')), 'strong-pass-5');
    await tester.enterText(find.byKey(const ValueKey('reg-again')), 'strong-pass-6');
    await tap(tester, find.byKey(const ValueKey('create')));
    expect(find.text('كلمتا المرور غير متطابقتين.'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('reg-again')), 'strong-pass-5');
    await tap(tester, find.byKey(const ValueKey('create')));
    expect(find.text('اختر الفرع الأقرب لك.'), findsOneWidget);
    await tap(tester, find.byKey(const ValueKey('reg-branch')));
    await tap(tester, find.text('فرع المالكي').last);
    await tap(tester, find.byKey(const ValueKey('create')));
    expect(find.text('هذا الرقم مسجّل في النادي.'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('reg-phone')), '0944100009');
    await tap(tester, find.byKey(const ValueKey('create')));
    expect(gym.calls, contains('POST register {"name":"هبة الخطيب","phone":"0944100009","password":"strong-pass-5","branch":2}'));
    expect(find.byKey(const ValueKey('qr')), findsOneWidget);
  });

  testWidgets('forgot password sends a request and shows where to go', (tester) async {
    final gym = FakeGym();
    await start(tester, gym);
    await tester.enterText(find.byKey(const ValueKey('phone')), '0999000011');
    await tap(tester, find.byKey(const ValueKey('forgot')));
    expect(find.text('0999000011'), findsWidgets); // the number carries over
    await tap(tester, find.byKey(const ValueKey('send')));
    expect(gym.calls, contains('POST forgot {"phone":"0999000011"}'));
    expect(find.text('وصل طلبك.'), findsOneWidget);
    expect(find.text('0112345601'), findsOneWidget);
    await tap(tester, find.text('رجوع إلى الدخول'));
    expect(find.byKey(const ValueKey('login')), findsOneWidget);
  });

  testWidgets('the code renews, disappears once scanned, and comes back on request', (tester) async {
    final gym = FakeGym(token: 'tok');
    await start(tester, gym);
    expect(gym.tokensMade, 1);
    gym.event = {'id': 7, 'granted': true, 'action': 'in', 'door': 'الباب الرئيسي', 'message': 'أهلاً وسهلاً!'};
    await settle(tester, 4);
    expect(find.text('أهلاً وسهلاً!'), findsOneWidget);
    expect(find.byKey(const ValueKey('qr')), findsNothing);
    expect(find.text('أنت في النادي منذ 17:30'), findsOneWidget);
    final asked = gym.calls.length;
    await settle(tester, 10);
    expect(gym.calls.length, asked); // no code, no polling
    gym.event = null;
    await tap(tester, find.byKey(const ValueKey('again')));
    expect(find.byKey(const ValueKey('qr')), findsOneWidget);
  });

  testWidgets('without a subscription there is no code; offline can be retried', (tester) async {
    final gym = FakeGym(token: 'tok')..subscribed = false..down = true;
    await start(tester, gym);
    expect(find.textContaining('تعذّر الاتصال'), findsOneWidget);
    gym.down = false;
    await tap(tester, find.text('حاول مجدداً'));
    expect(find.text('لا يوجد اشتراك ساري'), findsOneWidget);
    expect(find.byKey(const ValueKey('qr')), findsNothing);
  });

  testWidgets('choose a plan, pay in Teryaq Bank, see it done', (tester) async {
    final gym = FakeGym(token: 'tok');
    await start(tester, gym);
    await tap(tester, find.text('اشتراكي'));
    expect(find.text('متبقٍ عليك 50,000 ل.س'), findsOneWidget);
    expect(find.text('الساونا'), findsWidgets);
    await tap(tester, find.byKey(const ValueKey('buy-2')));
    await tap(tester, find.byKey(const ValueKey('confirm')));
    expect(gym.calls, contains('POST pay {"plan":2}'));
    expect(find.text('افتح ترياق بنك'), findsOneWidget);
    gym.approved = true;
    await settle(tester, 4);
    expect(find.text('تم الدفع، واشتراكك حتى 29/01/2027.'), findsOneWidget);
  });

  testWidgets('turn automatic payment on, then off', (tester) async {
    final gym = FakeGym(token: 'tok');
    await start(tester, gym);
    await tap(tester, find.text('الدفعات'));
    expect(find.text('200,000 ل.س'), findsOneWidget);
    await tap(tester, find.byKey(const ValueKey('enable')));
    expect(find.textContaining('آخر يوم من اشتراكك الحالي (30/12/2026)'), findsOneWidget);
    await tap(tester, find.byKey(const ValueKey('auto-1')));
    gym.approved = true;
    await settle(tester, 4);
    expect(find.text('تم تفعيل الخصم التلقائي.'), findsOneWidget);
    await tap(tester, find.text('تم'));
    expect(find.text('مفعّل'), findsOneWidget);
    await tap(tester, find.byKey(const ValueKey('stop')));
    expect(find.text('متوقف'), findsOneWidget);
  });

  testWidgets('courses: open one shows how to do the exercise, a locked one says what it needs', (tester) async {
    final gym = FakeGym(token: 'tok');
    await start(tester, gym);
    await tap(tester, find.text('الكورسات'));
    await tap(tester, find.byKey(const ValueKey('course-2')));
    expect(find.text('يحتاج هذا الكورس باقة فيها: الكورسات المتقدمة.'), findsOneWidget);
    await tap(tester, find.byKey(const ValueKey('course-1')));
    await tap(tester, find.byKey(const ValueKey('exercise-1')));
    expect(find.text('انزل ببطء'), findsOneWidget);
    expect(find.text('رفع الكعبين'), findsOneWidget);
  });

  testWidgets('a session ended by the server returns to sign-in', (tester) async {
    final gym = FakeGym(token: 'old');
    await start(tester, gym);
    expect(find.byKey(const ValueKey('login')), findsOneWidget);
  });
}
