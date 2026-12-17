import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'account.dart';
import 'api.dart';
import 'courses.dart';
import 'home.dart';
import 'money.dart';
import 'ui.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(GymApp(api: Api(baseUrl: apiBaseUrl(), tokens: SecureTokenStore())));
}

class GymApp extends StatefulWidget {
  const GymApp({super.key, required this.api});

  final Api api;

  @override
  State<GymApp> createState() => _GymAppState();
}

class _GymAppState extends State<GymApp> {
  final _navigator = GlobalKey<NavigatorState>();

  @override
  void initState() {
    super.initState();
    widget.api.restore();
    widget.api.signedIn.addListener(() {
      if (widget.api.signedIn.value == false) _navigator.currentState?.popUntil((r) => r.isFirst);
    });
  }

  @override
  Widget build(BuildContext context) => ApiScope(
    api: widget.api,
    child: MaterialApp(
      navigatorKey: _navigator,
      title: 'جيم برو',
      debugShowCheckedModeBanner: false,
      theme: buildTheme(),
      locale: const Locale('ar'),
      supportedLocales: const [Locale('ar')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      home: ValueListenableBuilder(
        valueListenable: widget.api.signedIn,
        builder: (context, signedIn, _) => switch (signedIn) {
          null => const Scaffold(backgroundColor: dark, body: Center(child: CircularProgressIndicator(color: brand))),
          true => const Shell(),
          false => const LoginScreen(),
        },
      ),
    ),
  );
}

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _phone = TextEditingController();
  final _password = TextEditingController();

  @override
  void dispose() {
    _phone.dispose();
    _password.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: dark,
    body: SafeArea(
      child: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 420),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              const Icon(Icons.bolt, color: brand, size: 72),
              const Text('جيم برو', textAlign: TextAlign.center, style: TextStyle(color: Colors.white, fontSize: 32, fontWeight: FontWeight.w800)),
              const Text('مفتاحك إلى النادي', textAlign: TextAlign.center, style: TextStyle(color: Colors.white70)),
              const SizedBox(height: 32),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(20),
                  child: AutofillGroup(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      TextField(
                        key: const ValueKey('phone'),
                        controller: _phone,
                        keyboardType: TextInputType.phone,
                        autofillHints: const [AutofillHints.username],
                        textInputAction: TextInputAction.next,
                        decoration: const InputDecoration(labelText: 'رقم الهاتف', prefixIcon: Icon(Icons.phone)),
                      ),
                      const SizedBox(height: 14),
                      TextField(
                        key: const ValueKey('password'),
                        controller: _password,
                        obscureText: true,
                        autofillHints: const [AutofillHints.password],
                        decoration: const InputDecoration(labelText: 'كلمة المرور', prefixIcon: Icon(Icons.lock)),
                      ),
                      const SizedBox(height: 18),
                      BusyButton(
                        key: const ValueKey('login'),
                        label: 'دخول',
                        action: () => ApiScope.of(context).login(_phone.text.trim(), _password.text),
                      ),
                    ]),
                  ),
                ),
              ),
              TextButton(
                key: const ValueKey('forgot'),
                onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => ForgotScreen(phone: _phone.text.trim()))),
                child: const Text('نسيت كلمة المرور؟', style: TextStyle(color: Colors.white70)),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                key: const ValueKey('register'),
                style: OutlinedButton.styleFrom(foregroundColor: Colors.white, side: const BorderSide(color: Colors.white38), minimumSize: const Size(64, 46)),
                onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const RegisterScreen())),
                icon: const Icon(Icons.person_add),
                label: const Text('ليس لديك حساب؟ أنشئ حساباً'),
              ),
            ]),
          ),
        ),
      ),
    ),
  );
}

class Shell extends StatefulWidget {
  const Shell({super.key});

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(const ['جيم برو', 'اشتراكي', 'الدفعات', 'الكورسات'][_tab]),
      actions: [
        PopupMenuButton<String>(
          tooltip: 'حسابي',
          icon: const Icon(Icons.account_circle),
          onSelected: (v) => v == 'logout'
              ? ApiScope.of(context).logout()
              : Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const PasswordScreen())),
          itemBuilder: (_) => const [
            PopupMenuItem(value: 'password', child: Text('تغيير كلمة المرور')),
            PopupMenuItem(value: 'logout', child: Text('تسجيل الخروج')),
          ],
        ),
      ],
    ),
    // Each tab loads fresh when opened: a scan or a payment changes the others.
    body: switch (_tab) {
      0 => const HomeTab(),
      1 => const SubscriptionTab(),
      2 => const PaymentsTab(),
      _ => const CoursesTab(),
    },
    bottomNavigationBar: NavigationBar(
      selectedIndex: _tab,
      onDestinationSelected: (i) => setState(() => _tab = i),
      destinations: const [
        NavigationDestination(icon: Icon(Icons.qr_code_2), label: 'الدخول'),
        NavigationDestination(icon: Icon(Icons.card_membership), label: 'اشتراكي'),
        NavigationDestination(icon: Icon(Icons.receipt_long), label: 'الدفعات'),
        NavigationDestination(icon: Icon(Icons.fitness_center), label: 'الكورسات'),
      ],
    ),
  );
}

class PasswordScreen extends StatefulWidget {
  const PasswordScreen({super.key});

  @override
  State<PasswordScreen> createState() => _PasswordScreenState();
}

class _PasswordScreenState extends State<PasswordScreen> {
  final _current = TextEditingController();
  final _next = TextEditingController();

  @override
  void dispose() {
    _current.dispose();
    _next.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('تغيير كلمة المرور')),
    body: ListView(padding: const EdgeInsets.all(20), children: [
      TextField(controller: _current, obscureText: true, decoration: const InputDecoration(labelText: 'كلمة المرور الحالية')),
      const SizedBox(height: 14),
      TextField(controller: _next, obscureText: true, decoration: const InputDecoration(labelText: 'كلمة المرور الجديدة', helperText: '8 أحرف على الأقل، وليست أرقاماً فقط')),
      const SizedBox(height: 20),
      BusyButton(
        label: 'حفظ',
        action: () async {
          await ApiScope.of(context).post('password', {'current': _current.text, 'new': _next.text});
          if (!context.mounted) return;
          say(context, 'تم تغيير كلمة المرور.');
          Navigator.of(context).pop();
        },
      ),
    ]),
  );
}
