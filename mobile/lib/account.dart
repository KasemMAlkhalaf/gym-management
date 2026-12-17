import 'package:flutter/material.dart';

import 'api.dart';
import 'ui.dart';

/// A new member makes an account: name, mobile, password and the nearest branch.
/// A number the gym already knows is refused here; its owner asks the desk instead.
class RegisterScreen extends StatefulWidget {
  const RegisterScreen({super.key});

  @override
  State<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends State<RegisterScreen> {
  final _name = TextEditingController();
  final _phone = TextEditingController();
  final _password = TextEditingController();
  final _again = TextEditingController();
  int? _branch;
  bool _hide = true;

  @override
  void dispose() {
    for (final c in [_name, _phone, _password, _again]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _send(List<Json> branches) async {
    if (_password.text != _again.text) throw const ApiException(0, 'mismatch', 'كلمتا المرور غير متطابقتين.');
    final branch = _branch ?? (branches.length == 1 ? branches.first['id'] as int : null);
    if (branch == null) throw const ApiException(0, 'branch', 'اختر الفرع الأقرب لك.');
    final api = ApiScope.of(context);
    final navigator = Navigator.of(context);
    await api.register(name: _name.text.trim(), phone: _phone.text.trim(), password: _password.text, branch: branch);
    navigator.popUntil((r) => r.isFirst);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('حساب جديد')),
    body: Loader<List<Json>>(
      load: () => ApiScope.of(context).list('branches'),
      builder: (context, branches, _) => [
        const Text('أنشئ حسابك، ثم اختر باقتك وادفع من التطبيق أو من استقبال النادي.', style: TextStyle(color: muted)),
        const SizedBox(height: 16),
        AutofillGroup(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(
              key: const ValueKey('reg-name'),
              controller: _name,
              textInputAction: TextInputAction.next,
              autofillHints: const [AutofillHints.name],
              decoration: const InputDecoration(labelText: 'الاسم الكامل', prefixIcon: Icon(Icons.person)),
            ),
            const SizedBox(height: 14),
            TextField(
              key: const ValueKey('reg-phone'),
              controller: _phone,
              keyboardType: TextInputType.phone,
              textInputAction: TextInputAction.next,
              autofillHints: const [AutofillHints.telephoneNumber],
              decoration: const InputDecoration(labelText: 'رقم الموبايل', hintText: '09XXXXXXXX', prefixIcon: Icon(Icons.phone)),
            ),
            const SizedBox(height: 14),
            if (branches.length > 1) ...[
              DropdownButtonFormField<int>(
                key: const ValueKey('reg-branch'),
                initialValue: _branch,
                decoration: const InputDecoration(labelText: 'الفرع', prefixIcon: Icon(Icons.location_on)),
                items: [
                  for (final b in branches)
                    DropdownMenuItem(value: b['id'] as int, child: Text('${b['name']}')),
                ],
                onChanged: (v) => setState(() => _branch = v),
              ),
              const SizedBox(height: 14),
            ],
            TextField(
              key: const ValueKey('reg-password'),
              controller: _password,
              obscureText: _hide,
              autofillHints: const [AutofillHints.newPassword],
              decoration: InputDecoration(
                labelText: 'كلمة المرور',
                helperText: '8 أحرف على الأقل، وليست أرقاماً فقط',
                prefixIcon: const Icon(Icons.lock),
                suffixIcon: IconButton(
                  tooltip: _hide ? 'إظهار' : 'إخفاء',
                  icon: Icon(_hide ? Icons.visibility : Icons.visibility_off),
                  onPressed: () => setState(() => _hide = !_hide),
                ),
              ),
            ),
            const SizedBox(height: 14),
            TextField(
              key: const ValueKey('reg-again'),
              controller: _again,
              obscureText: _hide,
              decoration: const InputDecoration(labelText: 'أعد كتابة كلمة المرور', prefixIcon: Icon(Icons.lock_outline)),
            ),
            const SizedBox(height: 20),
            BusyButton(key: const ValueKey('create'), label: 'إنشاء الحساب', action: () => _send(branches)),
          ]),
        ),
      ],
    ),
  );
}

/// Passwords are kept only as a hash, so nobody can read one back: the branch
/// desk checks it is really you and gives you a new one.
class ForgotScreen extends StatefulWidget {
  const ForgotScreen({super.key, this.phone = ''});

  final String phone;

  @override
  State<ForgotScreen> createState() => _ForgotScreenState();
}

class _ForgotScreenState extends State<ForgotScreen> {
  late final _phone = TextEditingController(text: widget.phone);
  Json? _sent;

  @override
  void dispose() {
    _phone.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('نسيت كلمة المرور')),
    body: ListView(padding: const EdgeInsets.all(20), children: [
      if (_sent == null) ...[
        const Text('اكتب رقمك ونرسل طلباً إلى استقبال فرعك. يتأكدون أنه أنت ويعطونك كلمة مرور جديدة.', style: TextStyle(color: muted)),
        const SizedBox(height: 16),
        TextField(
          key: const ValueKey('forgot-phone'),
          controller: _phone,
          keyboardType: TextInputType.phone,
          decoration: const InputDecoration(labelText: 'رقم الموبايل', prefixIcon: Icon(Icons.phone)),
        ),
        const SizedBox(height: 20),
        BusyButton(
          key: const ValueKey('send'),
          label: 'إرسال الطلب',
          action: () async {
            final sent = await ApiScope.of(context).post('forgot', {'phone': _phone.text.trim()});
            setState(() => _sent = sent);
          },
        ),
      ] else ...[
        const Icon(Icons.mark_email_read, color: green, size: 56),
        const SizedBox(height: 10),
        Text('${_sent!['message']}', textAlign: TextAlign.center, style: const TextStyle(fontSize: 16)),
        const SizedBox(height: 18),
        for (final b in (_sent!['branches'] as List).cast<Json>())
          Section(
            child: Row(children: [
              const Icon(Icons.location_on, color: brand),
              const SizedBox(width: 10),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${b['name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                  if ('${b['address']}'.isNotEmpty) Text('${b['address']}', style: const TextStyle(color: muted, fontSize: 13)),
                ]),
              ),
              if ('${b['phone']}'.isNotEmpty)
                Directionality(textDirection: TextDirection.ltr, child: Text('${b['phone']}', style: const TextStyle(fontWeight: FontWeight.w700))),
            ]),
          ),
        const SizedBox(height: 8),
        OutlinedButton(onPressed: () => Navigator.of(context).pop(), child: const Text('رجوع إلى الدخول')),
      ],
    ]),
  );
}
