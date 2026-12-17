import 'dart:ui' show lerpDouble;

import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'ui.dart';

class CoursesTab extends StatelessWidget {
  const CoursesTab({super.key});

  @override
  Widget build(BuildContext context) => Loader<List<Json>>(
    load: () => ApiScope.of(context).list('courses'),
    builder: (context, courses, reload) => [
      for (final c in courses)
        Card(
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            key: ValueKey('course-${c['id']}'),
            onTap: c['unlocked'] == true
                ? () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => CourseScreen(id: c['id'] as int, title: '${c['title']}')))
                : () => say(context, c['needs'] == null ? 'يفتح هذا الكورس عند تفعيل اشتراكك.' : 'يحتاج هذا الكورس باقة فيها: ${c['needs']}.'),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Row(children: [
                CircleAvatar(
                  radius: 26,
                  backgroundColor: c['unlocked'] == true ? brand : const Color(0xFFE5E7EB),
                  child: Icon(c['unlocked'] == true ? Icons.play_arrow : Icons.lock, color: c['unlocked'] == true ? Colors.white : muted),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('${c['title']}', style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800)),
                    Text('${c['description']}', style: const TextStyle(color: muted, fontSize: 13)),
                    const SizedBox(height: 8),
                    Wrap(spacing: 6, runSpacing: 6, children: [
                      Pill('${c['level']}'),
                      Pill('${c['count']} تمارين'),
                      if (c['trainer'] != null) Pill('${c['trainer']}'),
                    ]),
                  ]),
                ),
              ]),
            ),
          ),
        ),
      if (courses.isEmpty) const Center(child: Padding(padding: EdgeInsets.all(40), child: Text('لا توجد كورسات بعد.'))),
    ],
  );
}

class CourseScreen extends StatelessWidget {
  const CourseScreen({super.key, required this.id, required this.title});

  final int id;
  final String title;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(title)),
    body: Loader<Json>(
      load: () => ApiScope.of(context).get('courses/$id'),
      builder: (context, course, _) => [
        for (final (i, e) in (course['exercises'] as List).cast<Json>().indexed)
          Card(
            child: ListTile(
              key: ValueKey('exercise-${e['id']}'),
              contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              leading: CircleAvatar(backgroundColor: dark, foregroundColor: Colors.white, child: Text('${i + 1}')),
              title: Text('${e['name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
              subtitle: Text('${e['sets']} جولات × ${e['reps']}\n${e['muscles']}'),
              trailing: const Icon(Icons.chevron_left),
              onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => ExerciseScreen(exercise: e))),
            ),
          ),
      ],
    ),
  );
}

class ExerciseScreen extends StatelessWidget {
  const ExerciseScreen({super.key, required this.exercise});

  final Json exercise;

  @override
  Widget build(BuildContext context) {
    final e = exercise;
    final figure = e['figure'] as Json?;
    return Scaffold(
      appBar: AppBar(title: Text('${e['name']}')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        if (figure != null) Section(child: ExerciseFigure(figure: figure, label: 'حركة تمرين ${e['name']}')),
        Section(
          child: Row(children: [
            for (final (label, value) in [('الجولات', e['sets']), ('التكرارات', e['reps']), ('الراحة', '${e['rest']} ث')])
              Expanded(
                child: Column(children: [
                  Text('$value', textAlign: TextAlign.center, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: Color(0xFFC2410C))),
                  Text(label, style: const TextStyle(color: muted, fontSize: 12)),
                ]),
              ),
          ]),
        ),
        Section(
          title: 'طريقة الأداء',
          child: Column(children: [
            for (final (i, s) in (e['steps'] as List).indexed)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  CircleAvatar(radius: 13, backgroundColor: brand, child: Text('${i + 1}', style: const TextStyle(color: dark, fontSize: 13, fontWeight: FontWeight.w800))),
                  const SizedBox(width: 10),
                  Expanded(child: Text('$s')),
                ]),
              ),
          ]),
        ),
        if ('${e['breathing']}'.isNotEmpty) Section(title: 'التنفّس', child: Text('${e['breathing']}')),
        if ((e['mistakes'] as List).isNotEmpty)
          Section(
            title: 'أخطاء شائعة',
            child: Column(children: [
              for (final s in e['mistakes'] as List)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Row(children: [const Icon(Icons.close, color: red, size: 20), const SizedBox(width: 8), Expanded(child: Text('$s'))]),
                ),
            ]),
          ),
        Section(
          title: 'العضلات والمعدات',
          child: Text([e['muscles'], e['equipment']].where((v) => '$v'.isNotEmpty).join('\n')),
        ),
        if ('${e['video']}'.isNotEmpty)
          FilledButton.icon(
            onPressed: () => launchUrl(Uri.parse('${e['video']}'), mode: LaunchMode.externalApplication),
            icon: const Icon(Icons.play_circle),
            label: const Text('شاهد الفيديو'),
          ),
      ]),
    );
  }
}

/// Moves a stick figure between the start and end positions of an exercise
/// (points come from the server, gym/figures.py).
class ExerciseFigure extends StatefulWidget {
  const ExerciseFigure({super.key, required this.figure, required this.label});

  final Json figure;
  final String label;

  @override
  State<ExerciseFigure> createState() => _ExerciseFigureState();
}

class _ExerciseFigureState extends State<ExerciseFigure> with SingleTickerProviderStateMixin {
  late final _move = AnimationController(vsync: this, duration: const Duration(milliseconds: 1400));

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // People who turn animations off get the end position, still.
    if (MediaQuery.disableAnimationsOf(context)) {
      _move.value = 1;
    } else if (!_move.isAnimating) {
      _move.repeat(reverse: true);
    }
  }

  @override
  void dispose() {
    _move.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Semantics(
    label: widget.label,
    image: true,
    child: AspectRatio(
      aspectRatio: 200 / 188,
      child: CustomPaint(painter: _FigurePainter(widget.figure, CurvedAnimation(parent: _move, curve: Curves.easeInOut))),
    ),
  );
}

class _FigurePainter extends CustomPainter {
  _FigurePainter(this.figure, this.t) : super(repaint: t);

  final Json figure;
  final Animation<double> t;

  Offset _point(Object? a, Object? b) {
    final p = a as List, q = b as List;
    return Offset(lerpDouble(p[0] as num, q[0] as num, t.value)!, lerpDouble(p[1] as num, q[1] as num, t.value)!);
  }

  List<Offset> _points(Object? a, Object? b) => [for (var i = 0; i < (a as List).length; i++) _point(a[i], (b as List)[i])];

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 200);
    canvas.translate(0, 32);

    void line(List<Offset> points, Color color, double width) {
      final path = Path()..moveTo(points.first.dx, points.first.dy);
      for (final p in points.skip(1)) {
        path.lineTo(p.dx, p.dy);
      }
      canvas.drawPath(path, Paint()
        ..color = color
        ..strokeWidth = width
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round);
    }

    void plate(Offset at, double radius) {
      canvas.drawCircle(at, radius, Paint()..color = const Color(0xD994A3B8));
      canvas.drawCircle(at, radius, Paint()..color = const Color(0xFF475569)..style = PaintingStyle.stroke..strokeWidth = 3);
    }

    final props = figure['props'] as List;
    final [a as Json, b as Json] = figure['poses'] as List;
    const steel = Color(0xFF94A3B8);
    line(const [Offset(10, 150), Offset(190, 150)], const Color(0xFFD1D5DB), 3);
    if (props.contains('bench')) {
      line(const [Offset(50, 108), Offset(122, 108)], const Color(0xFFCBD5E1), 7);
      line(const [Offset(58, 112), Offset(58, 149)], steel, 5);
      line(const [Offset(112, 112), Offset(112, 149)], steel, 5);
    }
    if (props.contains('fixed')) line(const [Offset(60, -12), Offset(152, -12)], steel, 5);

    final legs = a['legs'] as List;
    for (var i = legs.length - 1; i >= 0; i--) {
      line(_points(legs[i], (b['legs'] as List)[i]), i == 0 ? const Color(0xFF374151) : const Color(0xFF9CA3AF), 7);
    }
    final torso = _points(a['torso'], b['torso']), arm = _points(a['arm'], b['arm']);
    line(torso, dark, 11);
    canvas.drawCircle(_point(a['head'], b['head']), 9, Paint()..color = dark);
    if (props.contains('shoulder')) plate(torso.first, 15);
    if (props.contains('bar')) plate(arm.last, 15);
    if (props.contains('db')) plate(arm.last, 7);
    line(arm, brand, 7);
  }

  @override
  bool shouldRepaint(_FigurePainter old) => old.figure != figure;
}
