import 'package:flutter/material.dart';

import 'api.dart';

const brand = Color(0xFFF97316);
const dark = Color(0xFF111827);
const muted = Color(0xFF6B7280);
const green = Color(0xFF15803D);
const red = Color(0xFFB91C1C);

ThemeData buildTheme() {
  final scheme = ColorScheme.fromSeed(seedColor: brand, primary: const Color(0xFFC2410C), surface: Colors.white);
  return ThemeData(
    colorScheme: scheme,
    fontFamily: 'Cairo',
    scaffoldBackgroundColor: const Color(0xFFF3F4F6),
    appBarTheme: const AppBarTheme(
      backgroundColor: dark,
      foregroundColor: Colors.white,
      titleTextStyle: TextStyle(fontFamily: 'Cairo', fontSize: 19, fontWeight: FontWeight.w700, color: Colors.white),
    ),
    cardTheme: CardThemeData(
      color: Colors.white,
      elevation: 0,
      margin: const EdgeInsets.only(bottom: 12),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(64, 50),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        textStyle: const TextStyle(fontFamily: 'Cairo', fontSize: 16, fontWeight: FontWeight.w700),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(filled: true, fillColor: Colors.white, border: OutlineInputBorder(borderRadius: BorderRadius.circular(14))),
  );
}

/// Gives every screen the API without passing it around.
class ApiScope extends InheritedWidget {
  const ApiScope({super.key, required this.api, required super.child});

  final Api api;

  static Api of(BuildContext context) => context.getInheritedWidgetOfExactType<ApiScope>()!.api;

  @override
  bool updateShouldNotify(ApiScope old) => api != old.api;
}

String money(Object? amount) {
  final digits = '${(amount as num).round()}';
  return '${digits.replaceAllMapped(RegExp(r'\B(?=(\d{3})+$)'), (_) => ',')} ل.س';
}

/// 2026-12-17 -> 17/12/2026
String day(Object? iso) => '$iso'.split('-').reversed.join('/');

void say(BuildContext context, Object text, {bool error = false}) => ScaffoldMessenger.of(context)
  ..hideCurrentSnackBar()
  ..showSnackBar(SnackBar(content: Text('$text'), backgroundColor: error ? red : dark));

/// The admin picks Bootstrap icon names; these are the ones with a twin here.
IconData featureIcon(Object? name) => switch (name) {
  'lightning-charge' => Icons.fitness_center,
  'people' => Icons.groups,
  'thermometer-half' || 'droplet' => Icons.hot_tub,
  'water' => Icons.pool,
  'mortarboard' => Icons.school,
  'person-check' => Icons.sports,
  _ => Icons.check_circle,
};

/// Loads once, shows progress or the error with a retry, and refreshes by pulling down.
class Loader<T> extends StatefulWidget {
  const Loader({super.key, required this.load, required this.builder});

  final Future<T> Function() load;
  final List<Widget> Function(BuildContext context, T data, Future<void> Function() reload) builder;

  @override
  State<Loader<T>> createState() => _LoaderState<T>();
}

class _LoaderState<T> extends State<Loader<T>> {
  T? _data;
  Object? _error;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    try {
      final data = await widget.load();
      if (mounted) setState(() { _data = data; _error = null; });
    } catch (e) {
      if (!mounted) return;
      if (_data != null) {
        say(context, e, error: true); // keep what is on screen
      } else {
        setState(() => _error = e);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = _data;
    if (data != null) {
      return RefreshIndicator(
        onRefresh: _reload,
        child: ListView(padding: const EdgeInsets.all(16), children: widget.builder(context, data, _reload)),
      );
    }
    if (_error == null) return const Center(child: CircularProgressIndicator());
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          const Icon(Icons.cloud_off, size: 48, color: muted),
          const SizedBox(height: 12),
          Text('$_error', textAlign: TextAlign.center),
          const SizedBox(height: 16),
          FilledButton(onPressed: () { setState(() => _error = null); _reload(); }, child: const Text('حاول مجدداً')),
        ]),
      ),
    );
  }
}

class Section extends StatelessWidget {
  const Section({super.key, required this.child, this.title, this.color, this.trailing});

  final String? title;
  final Widget child;
  final Color? color;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) => Card(
    color: color,
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (title != null) ...[
          Row(children: [Expanded(child: Text(title!, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16))), ?trailing]),
          const SizedBox(height: 10),
        ],
        child,
      ]),
    ),
  );
}

class Pill extends StatelessWidget {
  const Pill(this.text, {super.key, this.color = muted});

  final String text;
  final Color color;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
    decoration: BoxDecoration(color: color.withValues(alpha: .12), borderRadius: BorderRadius.circular(20)),
    child: Text(text, style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w700)),
  );
}

/// A button that shows progress while its action runs, and its error after.
class BusyButton extends StatefulWidget {
  const BusyButton({super.key, required this.label, required this.action, this.icon, this.outlined = false});

  final String label;
  final IconData? icon;
  final bool outlined;
  final Future<void> Function() action;

  @override
  State<BusyButton> createState() => _BusyButtonState();
}

class _BusyButtonState extends State<BusyButton> {
  bool _busy = false;

  Future<void> _run() async {
    setState(() => _busy = true);
    try {
      await widget.action();
    } catch (e) {
      if (mounted) say(context, e, error: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final child = _busy
        ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5))
        : Row(mainAxisSize: MainAxisSize.min, children: [
            if (widget.icon != null) ...[Icon(widget.icon, size: 20), const SizedBox(width: 8)],
            Flexible(child: Text(widget.label, textAlign: TextAlign.center)),
          ]);
    return widget.outlined
        ? OutlinedButton(onPressed: _busy ? null : _run, style: OutlinedButton.styleFrom(minimumSize: const Size(64, 46)), child: child)
        : FilledButton(onPressed: _busy ? null : _run, child: child);
  }
}
