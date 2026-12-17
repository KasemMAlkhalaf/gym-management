import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:qr_flutter/qr_flutter.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'ui.dart';

/// Starts a payment or an automatic-payment request, then waits for the bank.
Future<void> _openBank(BuildContext context, String path, Json body, Future<void> Function() reload) async {
  final row = await ApiScope.of(context).post(path, body);
  if (!context.mounted) return;
  await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => WaitingScreen(row: row)));
  await reload();
}

// ------------------------------------------------------------ my subscription

class SubscriptionTab extends StatelessWidget {
  const SubscriptionTab({super.key});

  @override
  Widget build(BuildContext context) => Loader<Json>(
    load: () => ApiScope.of(context).get('subscription'),
    builder: (context, d, reload) {
      final current = d['current'] as Json?;
      final history = (d['history'] as List).cast<Json>();
      final bank = d['bank_enabled'] == true;
      return [
        if (current != null)
          _Current(current, renewal: history.where((s) => '${s['start']}'.compareTo('${current['end']}') > 0).firstOrNull)
        else const Section(child: Text('لا يوجد اشتراك ساري. اختر باقة من الأسفل.', textAlign: TextAlign.center)),
        for (final s in history.where((s) => (s['balance'] as num) > 0))
          Section(
            title: 'متبقٍ عليك ${money(s['balance'])}',
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Text('من اشتراك ${s['plan']['name']} (${day(s['start'])})', style: const TextStyle(color: muted)),
              if (bank) ...[
                const SizedBox(height: 10),
                BusyButton(label: 'سدّد عبر ترياق بنك', icon: Icons.account_balance_wallet, action: () => _openBank(context, 'pay', {'subscription': s['id']}, reload)),
              ],
            ]),
          ),
        const Padding(padding: EdgeInsets.symmetric(vertical: 8), child: Text('باقات النادي', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800))),
        if (!bank) const Padding(padding: EdgeInsets.only(bottom: 10), child: Text('للاشتراك راجع استقبال النادي.', style: TextStyle(color: muted))),
        for (final p in (d['plans'] as List).cast<Json>())
          _PlanCard(
            plan: p,
            mine: current != null && current['plan']['id'] == p['id'],
            renews: current != null,
            onBuy: !bank ? null : () async {
              final sure = await showDialog<bool>(
                context: context,
                builder: (context) => AlertDialog(
                  title: Text('اشتراك ${p['name']}'),
                  content: Text('${money(p['price'])} لمدة ${p['days']} يوماً، يبدأ ${day(d['next_start'])}.'),
                  actions: [
                    TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('رجوع')),
                    FilledButton(key: const ValueKey('confirm'), onPressed: () => Navigator.pop(context, true), child: const Text('متابعة للدفع')),
                  ],
                ),
              );
              if (sure == true && context.mounted) await _openBank(context, 'pay', {'plan': p['id']}, reload);
            },
          ),
        Section(
          title: 'اشتراكاتي السابقة',
          child: Column(children: [
            for (final s in history)
              ListTile(
                contentPadding: EdgeInsets.zero,
                dense: true,
                title: Text('${s['plan']['name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                subtitle: Text('من ${day(s['start'])} إلى ${day(s['end'])}'),
                trailing: s['current'] == true ? const Pill('ساري', color: green) : Text(money(s['price'])),
              ),
            if (history.isEmpty) const Text('لا يوجد بعد.', style: TextStyle(color: muted)),
          ]),
        ),
      ];
    },
  );
}

class _Features extends StatelessWidget {
  const _Features(this.plan, {this.light = false});

  final Json plan;
  final bool light;

  @override
  Widget build(BuildContext context) => Column(children: [
    for (final f in (plan['features'] as List).cast<Json>())
      Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(children: [
          Icon(featureIcon(f['icon']), size: 20, color: light ? brand : green),
          const SizedBox(width: 10),
          Expanded(child: Text('${f['name']}', style: TextStyle(color: light ? Colors.white : dark))),
        ]),
      ),
  ]);
}

class _Current extends StatelessWidget {
  const _Current(this.sub, {this.renewal});

  final Json sub;

  /// Already bought, starting after this one.
  final Json? renewal;

  @override
  Widget build(BuildContext context) {
    final plan = sub['plan'] as Json;
    final left = sub['days_left'] as int;
    final total = DateTime.parse('${sub['end']}').difference(DateTime.parse('${sub['start']}')).inDays + 1;
    return Section(
      color: dark,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('اشتراكك الحالي', style: TextStyle(color: Colors.white70)),
        Text('${plan['name']}', style: const TextStyle(color: Colors.white, fontSize: 26, fontWeight: FontWeight.w800)),
        const SizedBox(height: 10),
        ClipRRect(
          borderRadius: BorderRadius.circular(8),
          child: LinearProgressIndicator(value: (left / total).clamp(0, 1), minHeight: 8, color: brand, backgroundColor: Colors.white24),
        ),
        const SizedBox(height: 6),
        Text('باقٍ $left يوم · ينتهي ${day(sub['end'])}', style: const TextStyle(color: Colors.white70)),
        if (renewal != null) Text('بعده ${renewal!['plan']['name']} حتى ${day(renewal!['end'])}', style: const TextStyle(color: brand, fontWeight: FontWeight.w700)),
        const SizedBox(height: 12),
        const Text('يفتح لك:', style: TextStyle(color: Colors.white70, fontSize: 13)),
        _Features(plan, light: true),
      ]),
    );
  }
}

class _PlanCard extends StatelessWidget {
  const _PlanCard({required this.plan, required this.mine, required this.renews, required this.onBuy});

  final Json plan;
  final bool mine, renews;
  final Future<void> Function()? onBuy;

  @override
  Widget build(BuildContext context) => Section(
    title: '${plan['name']}',
    trailing: mine ? const Pill('باقتك الآن', color: green) : null,
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text.rich(TextSpan(children: [
        TextSpan(text: money(plan['price']), style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: Color(0xFFC2410C))),
        TextSpan(text: '  / ${plan['days']} يوم', style: const TextStyle(color: muted)),
      ])),
      if ('${plan['description']}'.isNotEmpty) Text('${plan['description']}', style: const TextStyle(color: muted)),
      const SizedBox(height: 6),
      _Features(plan),
      if (onBuy != null && (plan['price'] as num) > 0) ...[
        const SizedBox(height: 10),
        BusyButton(key: ValueKey('buy-${plan['id']}'), label: mine ? 'جدّد' : renews ? 'اختر للتجديد القادم' : 'اشترك', outlined: !mine && renews, action: onBuy!),
      ],
    ]),
  );
}

// ------------------------------------------------------------ payments

class PaymentsTab extends StatelessWidget {
  const PaymentsTab({super.key});

  Future<void> _enable(BuildContext context, Future<void> Function() reload) async {
    final d = await ApiScope.of(context).get('subscription');
    if (!context.mounted) return;
    final current = d['current'] as Json?;
    final plan = await showModalBottomSheet<Json>(
      context: context,
      isScrollControlled: true,
      builder: (context) => SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(20),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('جدّد تلقائياً على باقة:', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
            const SizedBox(height: 6),
            Text(
              current == null
                  ? 'لا يوجد لديك اشتراك ساري، لذلك يتم أول خصم خلال دقائق من موافقتك.'
                  : 'أول خصم في آخر يوم من اشتراكك الحالي (${day(current['end'])}).',
              style: const TextStyle(color: muted),
            ),
            for (final p in (d['plans'] as List).cast<Json>().where((p) => (p['price'] as num) > 0))
              ListTile(
                key: ValueKey('auto-${p['id']}'),
                contentPadding: EdgeInsets.zero,
                title: Text('${p['name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                subtitle: Text('${money(p['price'])} كل ${p['days']} يوماً'),
                trailing: const Icon(Icons.chevron_left),
                onTap: () => Navigator.pop(context, p),
              ),
          ]),
        ),
      ),
    );
    if (plan != null && context.mounted) await _openBank(context, 'autopay', {'plan': plan['id']}, reload);
  }

  @override
  Widget build(BuildContext context) => Loader<Json>(
    load: () => ApiScope.of(context).get('payments'),
    builder: (context, d, reload) {
      final mandate = d['mandate'] as Json?, stopped = d['stopped'] as Json?;
      final rows = (d['payments'] as List).cast<Json>(), failed = (d['failed'] as List).cast<Json>();
      return [
        if (d['bank_enabled'] == true || mandate != null)
          Section(
            title: 'الخصم التلقائي',
            trailing: mandate != null ? const Pill('مفعّل', color: green) : const Pill('متوقف'),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              if (mandate != null) ...[
                Text('يتجدد اشتراك ${mandate['plan']} من محفظتك في ترياق بنك في آخر يوم منه، بحد أقصى ${money(mandate['amount'])}.'),
                if ('${mandate['error']}'.isNotEmpty) Text('آخر محاولة: ${mandate['error']}', style: const TextStyle(color: red)),
                const SizedBox(height: 10),
                BusyButton(
                  key: const ValueKey('stop'),
                  label: 'إيقاف الخصم التلقائي',
                  outlined: true,
                  action: () async {
                    await ApiScope.of(context).post('autopay/${mandate['id']}/stop');
                    await reload();
                  },
                ),
              ] else ...[
                const Text('فعّله مرة واحدة من ترياق بنك ويتجدد اشتراكك وحده. توقفه متى شئت.', style: TextStyle(color: muted)),
                if (stopped != null) Text('${stopped['error']}', style: const TextStyle(color: red)),
                const SizedBox(height: 10),
                BusyButton(key: const ValueKey('enable'), label: 'تفعيل', icon: Icons.autorenew, action: () => _enable(context, reload)),
              ],
              for (final f in failed)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text('لم يتم خصم ${money(f['amount'])} بتاريخ ${day(f['date'])}: ${f['error']}', style: const TextStyle(color: red, fontSize: 12)),
                ),
            ]),
          ),
        Section(
          title: 'سجل الدفعات',
          trailing: Text('المجموع ${money(d['total'])}', style: const TextStyle(color: muted, fontSize: 13)),
          child: Column(children: [
            for (final p in rows)
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: CircleAvatar(
                  backgroundColor: brand.withValues(alpha: .12),
                  child: Icon(p['method'] == 'teryaq' ? Icons.account_balance_wallet : p['method'] == 'card' ? Icons.credit_card : Icons.payments, color: const Color(0xFFC2410C)),
                ),
                title: Text(money(p['amount']), style: const TextStyle(fontWeight: FontWeight.w700)),
                subtitle: Text([day(p['date']), p['method_label'], if ('${p['note']}'.isNotEmpty) p['note'] else ?p['plan']].join(' · ')),
              ),
            if (rows.isEmpty) const Text('لا توجد دفعات بعد.', style: TextStyle(color: muted)),
          ]),
        ),
      ];
    },
  );
}

// ------------------------------------------------------------ waiting for the bank

/// Sends the member to Teryaq Bank and waits until the gym hears the result.
class WaitingScreen extends StatefulWidget {
  const WaitingScreen({super.key, required this.row});

  final Json row;

  @override
  State<WaitingScreen> createState() => _WaitingScreenState();
}

class _WaitingScreenState extends State<WaitingScreen> {
  late Json _row = widget.row;
  Timer? _timer;
  bool _asking = false;

  bool get _mandate => _row['kind'] == 'mandate';

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(seconds: 3), (_) => _ask());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _ask() async {
    if (_asking) return;
    _asking = true;
    try {
      final row = await ApiScope.of(context).get('${_mandate ? 'autopay' : 'charges'}/${_row['id']}');
      if (!mounted) return;
      setState(() => _row = row);
      if (row['status'] != 'pending') _timer?.cancel();
    } catch (_) {
      // Offline for a moment: the next tick asks again.
    } finally {
      _asking = false;
    }
  }

  Future<void> _open() async {
    var opened = false;
    try {
      opened = await launchUrl(Uri.parse('${_row['link']}'), mode: LaunchMode.externalApplication);
    } catch (_) {}
    if (!opened && mounted) say(context, 'تطبيق ترياق بنك غير مثبت على هذا الهاتف. امسح الرمز من هاتف آخر أو انسخه.', error: true);
  }

  @override
  Widget build(BuildContext context) {
    final status = _row['status'], link = '${_row['link']}';
    final done = status == 'succeeded' || status == 'active';
    return Scaffold(
      appBar: AppBar(title: Text(_mandate ? 'تفعيل الخصم التلقائي' : 'الدفع عبر ترياق بنك')),
      body: ListView(padding: const EdgeInsets.all(20), children: [
        Section(
          child: Column(children: [
            Text('${_row['plan']}', style: const TextStyle(color: muted)),
            Text('${_mandate ? 'حتى ' : ''}${money(_row['amount'])}', style: const TextStyle(fontSize: 30, fontWeight: FontWeight.w800)),
            const SizedBox(height: 12),
            if (status == 'pending') ...[
              QrImageView(data: link, size: 210, semanticsLabel: 'رمز ترياق بنك'),
              const SizedBox(height: 12),
              SizedBox(width: double.infinity, child: FilledButton.icon(onPressed: _open, icon: const Icon(Icons.open_in_new), label: const Text('افتح ترياق بنك'))),
              TextButton.icon(
                onPressed: () { Clipboard.setData(ClipboardData(text: link)); say(context, 'تم نسخ الرمز.'); },
                icon: const Icon(Icons.copy, size: 18),
                label: const Text('نسخ الرمز'),
              ),
              const SizedBox(height: 8),
              Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2)),
                const SizedBox(width: 10),
                Flexible(child: Text(_mandate ? 'ننتظر موافقتك برقمك السري…' : 'ننتظر الدفع…', style: const TextStyle(color: muted))),
              ]),
            ] else ...[
              Icon(done ? Icons.check_circle : Icons.cancel, size: 90, color: done ? green : red),
              const SizedBox(height: 8),
              Text(
                status == 'succeeded'
                    ? 'تم الدفع${_row['end'] != null ? '، واشتراكك حتى ${day(_row['end'])}' : ''}.'
                    : status == 'active' ? 'تم تفعيل الخصم التلقائي.' : 'لم تكتمل العملية (${_row['status_label']}).',
                textAlign: TextAlign.center,
                style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 16),
              SizedBox(width: double.infinity, child: FilledButton(onPressed: () => Navigator.pop(context), child: const Text('تم'))),
            ],
          ]),
        ),
      ]),
    );
  }
}
