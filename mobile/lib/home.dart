import 'dart:async';

import 'package:flutter/material.dart';
import 'package:qr_flutter/qr_flutter.dart';

import 'api.dart';
import 'ui.dart';

/// The door code on top, and which days the member came this week below.
class HomeTab extends StatefulWidget {
  const HomeTab({super.key});

  @override
  State<HomeTab> createState() => _HomeTabState();
}

class _HomeTabState extends State<HomeTab> {
  int _week = 0;

  @override
  Widget build(BuildContext context) => Loader<Json>(
    load: () => ApiScope.of(context).get('home?week=$_week'),
    builder: (context, d, reload) {
      final sub = d['subscription'] as Json?;
      return [
        Text('أهلاً ${d['member']['name']}', style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
        const SizedBox(height: 4),
        Wrap(spacing: 8, runSpacing: 6, children: [
          if (sub != null) Pill('${sub['plan']['name']} · باقٍ ${sub['days_left']} يوم', color: green) else const Pill('لا يوجد اشتراك ساري', color: red),
          if (d['inside_since'] != null) Pill('أنت في النادي منذ ${d['inside_since']}', color: const Color(0xFFC2410C)),
          if (d['member']['branch'] != null) Pill('${d['member']['branch']}', color: muted),
        ]),
        const SizedBox(height: 14),
        // Leaving needs a code too, even if the subscription ended meanwhile.
        if (sub != null || d['inside_since'] != null)
          DoorCode(lastEvent: d['last_event'] as int, inside: d['inside_since'] != null, onScanned: reload)
        else
          const Section(child: Text('رمز الدخول يظهر هنا عند تفعيل اشتراكك. اختر باقتك من صفحة «اشتراكي».', textAlign: TextAlign.center)),
        WeekCard(
          week: d['week'] as Json,
          onMove: (by) { _week += by; reload(); },
        ),
      ];
    },
  );
}

/// A code that renews itself and works once. It disappears after the door
/// reads it, so standing at the camera doesn't scan the member out again.
class DoorCode extends StatefulWidget {
  const DoorCode({super.key, required this.lastEvent, required this.inside, required this.onScanned});

  final int lastEvent;
  final bool inside;
  final Future<void> Function() onScanned;

  @override
  State<DoorCode> createState() => _DoorCodeState();
}

class _DoorCodeState extends State<DoorCode> with WidgetsBindingObserver {
  late int _since = widget.lastEvent;
  Timer? _timer;
  String? _token;
  DateTime? _made;
  int _refresh = 20;
  Json? _event;
  bool _asking = false, _offline = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _start();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      if (_event == null) _start();
    } else {
      _timer?.cancel();
    }
  }

  void _start() {
    _timer?.cancel();
    _made = null;
    _ask();
    _timer = Timer.periodic(const Duration(seconds: 3), (_) => _ask());
  }

  Future<void> _ask() async {
    if (_asking) return;
    _asking = true;
    final renew = _made == null || DateTime.now().difference(_made!).inSeconds >= _refresh;
    try {
      final d = await ApiScope.of(context).get('qr?since=$_since${renew ? '&new=1' : ''}');
      if (!mounted) return;
      final event = d['event'] as Json?;
      setState(() {
        _offline = false;
        if (d['token'] != null) {
          _token = '${d['token']}';
          _made = DateTime.now();
          _refresh = d['refresh_seconds'] as int;
        }
        if (event != null) {
          _event = event;
          _since = event['id'] as int;
          _token = null;
        }
      });
      if (event != null) {
        _timer?.cancel();
        await widget.onScanned();
      }
    } catch (_) {
      // An old code won't open the door: hide it rather than fail at the gate.
      if (mounted) setState(() { _offline = true; if (renew) _token = null; });
    } finally {
      _asking = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    final event = _event;
    if (event != null) {
      final ok = event['granted'] == true;
      return Section(
        color: ok ? green : red,
        child: Column(children: [
          Icon(ok ? Icons.check_circle : Icons.cancel, color: Colors.white, size: 84),
          const SizedBox(height: 8),
          Text('${event['message']}', textAlign: TextAlign.center, style: const TextStyle(color: Colors.white, fontSize: 18, fontWeight: FontWeight.w700)),
          Text('${event['door']}', style: const TextStyle(color: Colors.white70)),
          const SizedBox(height: 14),
          OutlinedButton(
            key: const ValueKey('again'),
            style: OutlinedButton.styleFrom(foregroundColor: Colors.white, side: const BorderSide(color: Colors.white)),
            onPressed: () { setState(() => _event = null); _start(); },
            child: const Text('أظهر رمزاً جديداً'),
          ),
        ]),
      );
    }
    return Section(
      child: Column(children: [
        Text(widget.inside ? 'امسح الرمز عند باب الساونا أو المسبح، أو عند الخروج' : 'امسح الرمز عند الباب ليفتح', textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w700)),
        const SizedBox(height: 12),
        SizedBox.square(
          dimension: 250,
          child: _token == null
              ? Center(child: _offline ? const Text('لا يوجد اتصال. نحاول مجدداً…', style: TextStyle(color: red)) : const CircularProgressIndicator())
              : QrImageView(key: const ValueKey('qr'), data: _token!, size: 250, backgroundColor: Colors.white, semanticsLabel: 'رمز فتح الباب'),
        ),
        const SizedBox(height: 8),
        const Text('يتجدد تلقائياً ويعمل مرة واحدة', style: TextStyle(color: muted, fontSize: 12)),
      ]),
    );
  }
}

class WeekCard extends StatelessWidget {
  const WeekCard({super.key, required this.week, required this.onMove});

  final Json week;
  final void Function(int by) onMove;

  @override
  Widget build(BuildContext context) {
    final back = week['back'] as int;
    return Section(
      title: back == 0 ? 'هذا الأسبوع' : back == 1 ? 'الأسبوع الماضي' : 'قبل $back أسابيع',
      trailing: Row(children: [
        IconButton(tooltip: 'الأسبوع الأقدم', onPressed: () => onMove(1), icon: const Icon(Icons.chevron_left)),
        IconButton(tooltip: 'الأسبوع الأحدث', onPressed: back == 0 ? null : () => onMove(-1), icon: const Icon(Icons.chevron_right)),
      ]),
      child: Column(children: [
        Row(children: [
          Expanded(child: _Total('${week['count']}', 'أيام حضور')),
          Expanded(child: _Total('${week['total']}', 'وقت التمرين')),
        ]),
        const SizedBox(height: 12),
        for (final d in (week['days'] as List).cast<Json>()) _DayRow(d),
      ]),
    );
  }
}

class _Total extends StatelessWidget {
  const _Total(this.value, this.label);

  final String value, label;

  @override
  Widget build(BuildContext context) => Column(children: [
    Text(value, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: Color(0xFFC2410C))),
    Text(label, style: const TextStyle(color: muted, fontSize: 12)),
  ]);
}

class _DayRow extends StatelessWidget {
  const _DayRow(this.d);

  final Json d;

  @override
  Widget build(BuildContext context) {
    final visits = (d['visits'] as List).cast<Json>();
    final came = visits.isNotEmpty, today = d['today'] == true;
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 9, horizontal: 8),
      decoration: BoxDecoration(
        color: today ? brand.withValues(alpha: .08) : null,
        borderRadius: BorderRadius.circular(10),
      ),
      child: Row(children: [
        Icon(
          came ? Icons.check_circle : d['future'] == true || today ? Icons.circle_outlined : Icons.remove_circle_outline,
          color: came ? green : const Color(0xFFD1D5DB),
          size: 22,
        ),
        const SizedBox(width: 10),
        SizedBox(
          width: 74,
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${d['name']}', style: TextStyle(fontWeight: today ? FontWeight.w800 : FontWeight.w600)),
            Text('${d['date']}'.substring(5).split('-').reversed.join('/'), style: const TextStyle(color: muted, fontSize: 11)),
          ]),
        ),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final v in visits)
              Text(
                v['out'] != null ? 'من ${v['in']} إلى ${v['out']}' : v['open'] == true ? 'من ${v['in']} · في النادي الآن' : 'من ${v['in']} · لم يُسجَّل الخروج',
                style: const TextStyle(fontSize: 13, color: muted),
              ),
          ]),
        ),
        if (came) Text('${d['text']}', style: const TextStyle(fontWeight: FontWeight.w700)),
      ]),
    );
  }
}
