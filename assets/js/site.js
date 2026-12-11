/* Menu, News "view more", Projects carousel. No dependencies. */
(function () {
  "use strict";

  /* ---------- Menu ---------- */
  var toggle = document.querySelector(".nav-toggle");
  var menu = document.getElementById("site-menu");
  if (toggle && menu) {
    var setOpen = function (open, focusToggle) {
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      menu.hidden = !open;
      if (!open && focusToggle) toggle.focus();
    };
    toggle.addEventListener("click", function (e) {
      e.stopPropagation();
      setOpen(menu.hidden);
      if (!menu.hidden) { var first = menu.querySelector("a"); if (first) first.focus(); }
    });
    document.addEventListener("click", function (e) {
      if (!menu.hidden && !menu.contains(e.target)) setOpen(false);
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !menu.hidden) setOpen(false, true);
    });
    menu.addEventListener("focusout", function (e) {
      if (!menu.hidden && e.relatedTarget && !menu.contains(e.relatedTarget) && e.relatedTarget !== toggle) setOpen(false);
    });
  }

  /* ---------- News: view more ---------- */
  var moreBtn = document.querySelector(".news-more-btn");
  var moreWrap = document.getElementById("news-more-list");
  if (moreBtn && moreWrap) {
    moreBtn.addEventListener("click", function () {
      var open = moreBtn.getAttribute("aria-expanded") === "true";
      if (!open) {
        moreWrap.hidden = false;
        var h = moreWrap.scrollHeight;
        moreWrap.style.height = "0px";
        requestAnimationFrame(function () { moreWrap.style.height = h + "px"; });
        moreWrap.addEventListener("transitionend", function done() {
          moreWrap.style.height = ""; moreWrap.removeEventListener("transitionend", done);
        });
      } else {
        moreWrap.style.height = moreWrap.scrollHeight + "px";
        requestAnimationFrame(function () { moreWrap.style.height = "0px"; });
        moreWrap.addEventListener("transitionend", function done() {
          moreWrap.hidden = true; moreWrap.style.height = ""; moreWrap.removeEventListener("transitionend", done);
        });
      }
      moreBtn.setAttribute("aria-expanded", open ? "false" : "true");
    });
  }

  /* ---------- Carousel ---------- */
  var root = document.querySelector(".carousel");
  if (!root) return;
  var track = root.querySelector(".carousel-track");
  var viewport = root.querySelector(".carousel-viewport");
  var originals = Array.prototype.slice.call(track.children);
  var n = originals.length;
  if (n === 0) return;
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var interval = parseInt(root.getAttribute("data-interval"), 10) || 3000;

  // Loop clones (one copy before, one after). Clones are decorative only.
  function cloneAll() {
    return originals.map(function (el) {
      var c = el.cloneNode(true);
      c.setAttribute("aria-hidden", "true");
      c.classList.add("is-clone");
      c.querySelectorAll("img").forEach(function (im) { im.loading = "eager"; });
      return c;
    });
  }
  cloneAll().reverse().forEach(function (c) { track.insertBefore(c, track.firstChild); });
  cloneAll().forEach(function (c) { track.appendChild(c); });
  var slides = Array.prototype.slice.call(track.children);
  var index = n; // first original

  function position(animate) {
    if (!animate) track.classList.add("no-anim");
    var s = slides[index];
    var x = viewport.clientWidth / 2 - (s.offsetLeft + s.offsetWidth / 2);
    track.style.transform = "translateX(" + Math.round(x) + "px)";
    slides.forEach(function (el, i) {
      var active = i === index;
      el.classList.toggle("is-active", active);
      if (!el.classList.contains("is-clone")) el.setAttribute("aria-current", active ? "true" : "false");
    });
    if (!animate) { void track.offsetWidth; track.classList.remove("no-anim"); }
  }
  function go(delta) {
    index += delta;
    position(!reduce);
    if (reduce) normalize();
  }
  function normalize() {
    if (index >= 2 * n) { index -= n; position(false); }
    else if (index < n) { index += n; position(false); }
  }
  track.addEventListener("transitionend", function (e) { if (e.target === track) normalize(); });

  var timer = null;
  var paused = reduce;
  var toggleBtn = root.querySelector(".c-toggle");
  function start() { stop(); if (!paused) timer = setInterval(function () { go(1); }, interval); }
  function stop() { if (timer) { clearInterval(timer); timer = null; } }
  function setPaused(p) {
    paused = p;
    toggleBtn.setAttribute("aria-pressed", p ? "true" : "false");
    toggleBtn.setAttribute("aria-label", p ? (toggleBtn.dataset.labelPlay || "Play automatic slide show") : (toggleBtn.dataset.labelPause || "Pause automatic slide show"));
    start();
  }
  root.querySelector(".c-prev").addEventListener("click", function () { go(-1); start(); });
  root.querySelector(".c-next").addEventListener("click", function () { go(1); start(); });
  toggleBtn.addEventListener("click", function () { setPaused(!paused); });
  root.addEventListener("keydown", function (e) {
    if (e.key === "ArrowLeft") { go(-1); start(); }
    if (e.key === "ArrowRight") { go(1); start(); }
  });
  document.addEventListener("visibilitychange", function () { if (document.hidden) stop(); else start(); });

  var ready = function () { position(false); setPaused(paused); };
  window.addEventListener("resize", function () { position(false); });
  if (document.readyState === "complete") ready(); else window.addEventListener("load", ready);
  // 画像の読込前でも幅を確定させる（img に width/height 属性あり）
  position(false);
})();
