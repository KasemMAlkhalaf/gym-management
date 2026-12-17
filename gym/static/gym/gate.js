(() => {
  const $ = (id) => document.getElementById(id);
  const video = $("video"), canvas = document.createElement("canvas"), ctx = canvas.getContext("2d", { willReadFrequently: true });
  const door = $("door"), csrf = document.querySelector("[name=csrfmiddlewaretoken]").value;
  let stream, busy = false, last = "", lastAt = 0;

  // كل جهاز يتذكر بابه
  const saved = localStorage.getItem("gate-door");
  if ([...door.options].some((o) => o.value === saved)) door.value = saved;
  door.onchange = () => { localStorage.setItem("gate-door", door.value); $("code").focus(); };

  // كاميرات البرامج (OBS، ربط الموبايل...) كثيراً ما تكون الأولى في القائمة ولا تعطي صورة: جرّبها أخيراً
  const VIRTUAL = /virtual|obs|droidcam|iriun|snap camera|manycam/i;
  const ready = $("hint").textContent;
  let opening = false, again;

  const stop = () => { if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null; };

  async function open(constraints) {
    stop();
    const s = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, ...constraints } });
    const track = s.getVideoTracks()[0];
    stream = s;
    video.srcObject = s;
    video.classList.toggle("mirror", track.getSettings().facingMode !== "environment");
    // بعض الكاميرات تُفتح ولا ترسل صورة أبداً
    await Promise.race([video.play(), new Promise((_, no) => setTimeout(() => no(new DOMException("", "NotReadableError")), 6000))]);
    track.onended = () => { if (stream === s) camera(); };
    return track;
  }

  // الأسماء فارغة قبل أن يأذن المستخدم بالكاميرا
  async function cameras() {
    const all = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput" && d.deviceId && d.label);
    const front = (d) => (/front|user|أمامي/i.test(d.label) ? 0 : 1);
    return {
      real: all.filter((d) => !VIRTUAL.test(d.label)).sort((x, y) => front(x) - front(y)),
      virtual: all.filter((d) => VIRTUAL.test(d.label)),
    };
  }

  // next: انتقل إلى الكاميرا التالية بدل الحالية
  async function camera(next = false) {
    if (opening) return;
    opening = true;
    clearTimeout(again);
    $("retry").hidden = true;
    $("hint").textContent = "جارٍ فتح الكاميرا...";
    let error, track = null;
    const attempt = async (c) => { try { track = await open(c); } catch (e) { error = e; track = null; stop(); } return track; };
    const exact = (id) => attempt({ deviceId: { exact: id } });
    try {
      if (!navigator.mediaDevices) throw new DOMException("", "SecurityError");
      const current = stream && stream.getVideoTracks()[0].getSettings().deviceId;
      const chosen = localStorage.getItem("gate-camera");
      let list = await cameras();
      if (!list.real.length && !list.virtual.length) {
        await attempt({ facingMode: "user" }); // يطلب الإذن
        if (!track && error.name === "NotAllowedError") throw error;
        list = await cameras();
        if (track && VIRTUAL.test(track.label)) { stop(); track = null; }
      }
      if (next) {
        const all = [...list.real, ...list.virtual], i = all.findIndex((d) => d.deviceId === current);
        for (const d of [...all.slice(i + 1), ...all.slice(0, i + 1)]) if (await exact(d.deviceId)) break;
        if (track) localStorage.setItem("gate-camera", track.getSettings().deviceId);
      } else if (!track) {
        const order = [...list.real.filter((d) => d.deviceId === chosen), ...list.virtual.filter((d) => d.deviceId === chosen), ...list.real.filter((d) => d.deviceId !== chosen)];
        // قد ترفض الكاميرا لحظة ثم تُفتح
        for (let round = 0; round < 3 && !track && error?.name !== "AbortError"; round++) {
          if (round) await new Promise((r) => setTimeout(r, 1000));
          for (const d of order) if (await exact(d.deviceId)) break;
        }
        if (!order.length) error = new DOMException("", "NotFoundError");
      }
      if (!track) throw error || new DOMException("", "NotFoundError");
      $("hint").textContent = ready;
    } catch (e) {
      $("hint").textContent = {
        NotAllowedError: "المتصفح يمنع الكاميرا. اضغط القفل بجانب عنوان الموقع واسمح بالكاميرا.",
        NotFoundError: "لا توجد كاميرا على هذا الجهاز. وصّل كاميرا أو قارئ USB.",
        NotReadableError: "الكاميرا لا تفتح. أغلق البرامج التي تستعملها ثم أعد المحاولة.",
        AbortError: "الكاميرا لا تستجيب لهذا المتصفح. أعد تشغيله أو جرّب متصفحاً آخر.",
        SecurityError: "الكاميرا تعمل فقط عبر https.",
      }[e.name] || "الكاميرا غير متاحة. أعد المحاولة أو استخدم قارئ USB.";
      $("retry").hidden = false;
      if (!["NotAllowedError", "SecurityError"].includes(e.name)) again = setTimeout(camera, 10000);
    } finally {
      opening = false;
    }
  }
  $("flip").onclick = () => camera(true);
  $("retry").onclick = () => camera();

  async function send(token) {
    // الرمز نفسه يبقى أمام الكاميرا لثوانٍ: أرسله مرة واحدة
    if (busy || !door.value || (token === last && Date.now() - lastAt < 10000)) return;
    busy = true; last = token; lastAt = Date.now();
    let r;
    try {
      const res = await fetch(location.pathname, { method: "POST", headers: { "X-CSRFToken": csrf }, body: new URLSearchParams({ door: door.value, token }) });
      if (!res.ok || res.redirected) throw new Error(res.status);
      r = await res.json();
    } catch {
      last = "";
      r = { action: "deny", message: "تعذّر الاتصال بالخادم." };
    }
    $("result").className = r.action;
    $("mark").textContent = { in: "✓", out: "👋", pass: "✓", repeat: "…", deny: "✕" }[r.action];
    $("who").textContent = r.member || (r.action === "deny" ? "غير مسموح" : "");
    $("message").textContent = r.message;
    $("result").hidden = false;
    setTimeout(() => { $("result").hidden = true; busy = false; $("code").focus(); }, 2500);
  }

  setInterval(() => {
    if (busy || video.readyState < 2) return;
    const scale = Math.min(1, 720 / video.videoWidth);
    canvas.width = video.videoWidth * scale; canvas.height = video.videoHeight * scale;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const hit = jsQR(ctx.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height);
    if (hit && hit.data) send(hit.data);
  }, 200);

  $("usb").onsubmit = (e) => { e.preventDefault(); const v = $("code").value.trim(); $("code").value = ""; if (v) { last = ""; send(v); } };
  document.body.addEventListener("click", (e) => { if (!e.target.closest("header")) $("code").focus(); });
  $("code").focus();
  if (navigator.wakeLock) navigator.wakeLock.request("screen").catch(() => {});
  camera();
})();
