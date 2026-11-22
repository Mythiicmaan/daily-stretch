// Daily Stretch: small progressive enhancements. Everything works without JS too.
(function () {
  "use strict";

  // ---------------------------------------------------------- 2-frame animation
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function initFrames(root) {
    root.querySelectorAll(".frames.anim").forEach(function (box) {
      if (box.dataset.ready) return;
      box.dataset.ready = "1";
      const frames = box.querySelectorAll(".frame");
      const toggle = box.querySelector(".frames-toggle");
      let i = 0;
      let timer = null;
      function show(n) {
        frames.forEach(function (f, k) { f.classList.toggle("on", k === n); });
      }
      function play() {
        timer = setInterval(function () { i = (i + 1) % frames.length; show(i); }, 1200);
        toggle.textContent = "❚❚";
        toggle.setAttribute("aria-label", "Pause the animation");
        toggle.setAttribute("aria-pressed", "false");
      }
      function pause() {
        clearInterval(timer);
        timer = null;
        toggle.textContent = "▶";
        toggle.setAttribute("aria-label", "Play the animation");
        toggle.setAttribute("aria-pressed", "true");
      }
      toggle.addEventListener("click", function () { timer ? pause() : play(); });
      // Tapping the picture steps through frames by hand.
      box.addEventListener("click", function (e) {
        if (e.target === toggle) return;
        if (timer) pause();
        i = (i + 1) % frames.length;
        show(i);
      });
      if (reduceMotion) { pause(); } else { play(); }
    });
  }

  // ---------------------------------------------------------- optional hold timer
  let audioCtx = null;
  function beep() {
    try {
      if (!audioCtx) return;
      const o = audioCtx.createOscillator();
      const g = audioCtx.createGain();
      o.type = "sine";
      o.frequency.value = 880;
      g.gain.setValueAtTime(0.0001, audioCtx.currentTime);
      g.gain.exponentialRampToValueAtTime(0.25, audioCtx.currentTime + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, audioCtx.currentTime + 0.6);
      o.connect(g).connect(audioCtx.destination);
      o.start();
      o.stop(audioCtx.currentTime + 0.65);
    } catch (e) { /* sound is a nicety */ }
  }

  function initTimers(root) {
    root.querySelectorAll(".timer").forEach(function (box) {
      if (box.dataset.ready) return;
      box.dataset.ready = "1";
      const total = parseInt(box.dataset.seconds, 10) || 30;
      const btn = box.querySelector(".timer-btn");
      const face = box.querySelector(".timer-face");
      const left = box.querySelector(".timer-left");
      let end = 0;
      let tick = null;
      function stop(label) {
        clearInterval(tick);
        tick = null;
        btn.textContent = label;
      }
      function update() {
        const remain = Math.max(0, Math.ceil((end - Date.now()) / 1000));
        left.textContent = remain;
        if (remain <= 0) {
          box.classList.add("done");
          stop("Restart timer");
          left.textContent = "Done";
          if (navigator.vibrate) navigator.vibrate([200, 100, 200]);
          beep();
        }
      }
      btn.addEventListener("click", function () {
        if (tick) { stop("Start " + total + " s timer"); face.hidden = true; return; }
        try {
          const AC = window.AudioContext || window.webkitAudioContext;
          if (AC && !audioCtx) audioCtx = new AC();
          if (audioCtx && audioCtx.state === "suspended") audioCtx.resume();
        } catch (e) { audioCtx = null; }
        box.classList.remove("done");
        face.hidden = false;
        end = Date.now() + total * 1000;
        btn.textContent = "Stop";
        update();
        tick = setInterval(update, 250);
      });
    });
  }

  // ---------------------------------------------------------- keep the screen awake
  let wakeLock = null;
  async function keepAwake() {
    if (!("wakeLock" in navigator) || !document.querySelector("[data-wakelock]")) return;
    try {
      if (!wakeLock) {
        wakeLock = await navigator.wakeLock.request("screen");
        wakeLock.addEventListener("release", function () { wakeLock = null; });
      }
    } catch (e) { wakeLock = null; }
  }
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") keepAwake();
  });

  // ---------------------------------------------------------- wiring
  function init(root) {
    initFrames(root);
    initTimers(root);
    keepAwake();
  }
  document.addEventListener("DOMContentLoaded", function () { init(document); });
  document.addEventListener("htmx:afterSwap", function (e) {
    init(e.target.parentNode || document);
    window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
  });

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {});
    });
  }
})();
