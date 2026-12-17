"""رسوم متحركة بسيطة لطريقة التمرين: هيكل بخطوط ينتقل بين وضعيتين (بداية ونهاية).

كل وضعية: الورك، ميل الجذع (0 = واقف، موجب = للأمام)، القدمان، واليد. الركبة والكوع يُحسبان.
"""
from math import cos, radians, sin, sqrt

from django.utils.safestring import mark_safe

THIGH = SHIN = 35
ARM = 24
TORSO = 45

# props: bar = بار في اليد، db = دمبل، shoulder = بار على الكتف، fixed = بار ثابت، bench = مقعد، mat = أرض
FIGURES = {
    "squat": ("سكوات", "shoulder", [
        dict(hip=(100, 76), lean=3, feet=[(100, 145)], hand="shoulder"),
        dict(hip=(78, 116), lean=40, feet=[(100, 145)], hand="shoulder")]),
    "deadlift": ("ديدليفت", "bar", [
        dict(hip=(79, 95), lean=62, feet=[(100, 145)], hand=(113, 121)),
        dict(hip=(100, 76), lean=0, feet=[(100, 145)], hand=(106, 78))]),
    "bench": ("بنش برس", "bar bench", [
        dict(hip=(115, 98), lean=-90, feet=[(150, 145)], hand=(70, 51), elbow=-1),
        dict(hip=(115, 98), lean=-90, feet=[(150, 145)], hand=(79, 82), elbow=-1)]),
    "press": ("ضغط كتف", "bar", [
        dict(hip=(100, 76), lean=0, feet=[(100, 145)], hand=(114, 28)),
        dict(hip=(100, 76), lean=0, feet=[(100, 145)], hand=(103, -16))]),
    "row": ("تجديف", "bar", [
        dict(hip=(82, 86), lean=62, feet=[(100, 145)], hand=(120, 112), elbow=1),
        dict(hip=(82, 86), lean=62, feet=[(100, 145)], hand=(106, 88), elbow=1)]),
    "curl": ("بايسبس", "db", [
        dict(hip=(100, 76), lean=0, feet=[(100, 145)], hand=(104, 78), elbow=1),
        dict(hip=(100, 76), lean=0, feet=[(100, 145)], hand=(119, 39), elbow=1)]),
    "pullup": ("عقلة", "fixed", [
        dict(hip=(100, 79), lean=0, feet=[(92, 146)], hand=(106, -12)),
        dict(hip=(98, 53), lean=3, feet=[(80, 112)], hand=(106, -12))]),
    "pushup": ("ضغط", "mat", [
        dict(hip=(99, 115), lean=66.7, feet=[(35, 143)], hand=(142, 144), elbow=1),
        dict(hip=(104, 135), lean=84, feet=[(35, 143)], hand=(142, 144), elbow=1)]),
    "lunge": ("طعن", "", [
        dict(hip=(100, 77), lean=0, feet=[(108, 145), (92, 145)], hand=(102, 78)),
        dict(hip=(96, 108), lean=2, feet=[(124, 145), (56, 143)], hand=(99, 108))]),
    "plank": ("بلانك", "mat", [
        dict(hip=(103, 128), lean=78, feet=[(35, 143)], hand=(170, 144), elbow=1),
        dict(hip=(103, 125), lean=80, feet=[(35, 143)], hand=(170, 144), elbow=1)]),
    "crunch": ("كرانش", "mat", [
        dict(hip=(100, 138), lean=-90, feet=[(145, 143)], hand="head"),
        dict(hip=(100, 138), lean=-52, feet=[(145, 143)], hand="head")]),
}
CHOICES = [(key, value[0]) for key, value in FIGURES.items()]


def _bend(a, b, length, side):
    """المفصل بين نقطتين (ركبة أو كوع) لعظمين متساويين؛ side يحدد جهة الانثناء."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = sqrt(dx * dx + dy * dy) or 1
    h = sqrt(max(0, length * length - d * d / 4))
    return (a[0] + dx / 2 + side * dy / d * h, a[1] + dy / 2 - side * dx / d * h)


def _pose(p):
    hip, a = p["hip"], radians(p["lean"])
    up = (sin(a), -cos(a))
    shoulder = (hip[0] + TORSO * up[0], hip[1] + TORSO * up[1])
    head = (hip[0] + (TORSO + 16) * up[0], hip[1] + (TORSO + 16) * up[1])
    hand = p["hand"]
    if hand == "shoulder":
        hand = (shoulder[0] + 9, shoulder[1] + 1)
    elif hand == "head":
        hand = (head[0] - 2, head[1] - 10)
    elbow = _bend(shoulder, hand, ARM, p.get("elbow", -1) * -1)
    legs = [[hip, _bend(hip, foot, THIGH, 1), foot, (foot[0] + 11, foot[1] + 2)] for foot in p["feet"]]
    return dict(head=head, torso=[shoulder, hip], arm=[shoulder, elbow, hand], legs=legs, hand=hand, shoulder=shoulder)


def _pts(points):
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in points)


TIMING = 'dur="2.8s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.45;.55;1" keySplines=".4 0 .2 1;0 0 1 1;.4 0 .2 1"'


def _line(a, b, cls):
    pa, pb = _pts(a), _pts(b)
    return (f'<polyline class="{cls}" points="{pa}"><animate attributeName="points" values="{pa};{pb};{pb};{pa}" {TIMING}/></polyline>')


def _circle(a, b, r, cls):
    moves = "".join(f'<animate attributeName="{n}" values="{a[i]:.1f};{b[i]:.1f};{b[i]:.1f};{a[i]:.1f}" {TIMING}/>' for i, n in enumerate(("cx", "cy")))
    return f'<circle class="{cls}" cx="{a[0]:.1f}" cy="{a[1]:.1f}" r="{r}">{moves}</circle>'


def svg(key):
    if key not in FIGURES:
        return ""
    name, props, poses = FIGURES[key]
    a, b = (_pose(p) for p in poses)
    out = ['<line class="ground" x1="10" y1="150" x2="190" y2="150"/>']
    if "bench" in props:
        out.append('<rect class="prop" x="45" y="105" width="80" height="7" rx="3"/><path class="prop-line" d="M58 112V149M112 112V149"/>')
    if "fixed" in props:
        out.append('<path class="prop-line" d="M60 -12H152"/>')
    out += [_line(la, lb, "limb back" if i else "limb") for i, (la, lb) in reversed(list(enumerate(zip(a["legs"], b["legs"]))))]
    out += [_line(a["torso"], b["torso"], "torso"), _circle(a["head"], b["head"], 9, "head")]
    if "shoulder" in props:
        out.append(_circle(a["shoulder"], b["shoulder"], 15, "plate"))
    elif "bar" in props:
        out.append(_circle(a["hand"], b["hand"], 15, "plate"))
    elif "db" in props:
        out.append(_circle(a["hand"], b["hand"], 7, "plate"))
    out.append(_line(a["arm"], b["arm"], "limb arm"))
    return mark_safe(f'<svg class="figure" viewBox="0 -32 200 188" role="img" aria-label="حركة تمرين {name}">{"".join(out)}</svg>')


def frames(key):
    """الوضعيتان كنقاط ليرسمهما التطبيق بنفسه."""
    if key not in FIGURES:
        return None
    _, props, poses = FIGURES[key]

    def flat(points):
        return [[round(x, 1), round(y, 1)] for x, y in points]

    return {"props": props.split(), "poses": [
        {"head": flat([p["head"]])[0], "torso": flat(p["torso"]), "arm": flat(p["arm"]), "legs": [flat(leg) for leg in p["legs"]]}
        for p in map(_pose, poses)]}
