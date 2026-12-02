// Where the Download buttons point.
// After the first GitHub release, put "your-name/your-repo" in GITHUB_REPO and publish the site again.
// Windows visitors then get the ready installer (OmniGrab-Setup.exe, made by the GitHub workflow) in one click,
// and the Windows install steps switch to "open it and press Next". Mac and Linux keep the zip with their installer.
const GITHUB_REPO = "Razen804/OmniGrab";
const DOWNLOAD_URL = "downloads/OmniGrab.zip";

document.documentElement.classList.add("js");
const ua = navigator.userAgent || "", plat = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || "";
const os = /Mac|iPhone|iPad/.test(plat + ua) ? "mac" : /Linux|X11/.test(plat + ua) && !/Android/.test(ua) ? "lin" : /Win/.test(plat + ua) ? "win" : "";
const setup = GITHUB_REPO && /^[\w.-]+\/[\w.-]+$/.test(GITHUB_REPO) ? `https://github.com/${GITHUB_REPO}/releases/latest/download/OmniGrab-Setup.exe` : "";
if (setup) document.documentElement.classList.add("rel");
document.querySelectorAll("[data-dl]").forEach(a => {
  if (setup && (os === "win" || os === "")) { a.href = setup; a.removeAttribute("download"); }
  else { a.href = DOWNLOAD_URL; a.setAttribute("download", ""); }
});

const sha = document.getElementById("sha");
if (sha) {
  fetch("checksums.txt").then(r => r.ok ? r.text() : Promise.reject()).then(t => { sha.textContent = t.trim(); })
    .catch(() => { sha.textContent = "Checksum not published yet."; });
}

// Sections fade in as they come into view. Without this script everything is simply visible.
const rv = [...document.querySelectorAll(".rv")];
if ("IntersectionObserver" in window) {
  const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }), { rootMargin: "0px 0px -8% 0px" });
  rv.forEach(el => io.observe(el));
} else rv.forEach(el => el.classList.add("in"));
// Cards: a soft light follows the pointer.
document.querySelectorAll(".card").forEach(c => c.addEventListener("pointermove", e => {
  const r = c.getBoundingClientRect();
  c.style.setProperty("--mx", (e.clientX - r.left) + "px"); c.style.setProperty("--my", (e.clientY - r.top) + "px");
}));

// The header gets a line once the page scrolls.
const hdr = document.getElementById("top");
if (hdr) { const f = () => hdr.classList.toggle("scrolled", scrollY > 8); addEventListener("scroll", f, { passive: true }); f(); }

// The visitor's computer: the install tab opens on it and the main button says it.
if (os) {
  const t = document.getElementById("os-" + os);
  if (t) { t.parentElement.querySelectorAll('[role="tab"]').forEach(x => x.setAttribute("aria-selected", x === t)); }
  const name = { win: "Windows", mac: "Mac", lin: "Linux" }[os];
  document.querySelectorAll("[data-os-label]").forEach(el => { el.textContent = "Download free for " + name; });
}

// Tab lists (tools and feature groups): arrow keys move between tabs. Without this script every panel shows.
document.querySelectorAll('[role="tablist"]').forEach(list => {
  const tabs = [...list.querySelectorAll('[role="tab"]')];
  const show = (tab, focus) => {
    tabs.forEach(t => {
      const on = t === tab;
      t.setAttribute("aria-selected", on); t.tabIndex = on ? 0 : -1;
      document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
    });
    if (focus) tab.focus();
  };
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => show(t));
    t.addEventListener("keydown", e => {
      const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (step) { e.preventDefault(); show(tabs[(i + step + tabs.length) % tabs.length], true); }
    });
  });
  show(tabs.find(t => t.getAttribute("aria-selected") === "true") || tabs[0]);
});

// Demo videos load and play only while they are on screen. With reduced motion they stay as still pictures.
const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const vids = [...document.querySelectorAll("video.lazyv")];
if (!still && "IntersectionObserver" in window) {
  const vo = new IntersectionObserver(es => es.forEach(e => {
    const v = e.target;
    if (e.isIntersecting) {
      if (!v.src) v.src = v.dataset.src;
      v.play().catch(() => {});
    } else if (v.src) v.pause();
  }), { threshold: .25 });
  vids.forEach(v => vo.observe(v));
}

// Caption samples: words come in a few at a time and the spoken one lights up, like a real Short.
(() => {
  const caps = [...document.querySelectorAll(".cap[data-text]")];
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  caps.forEach(cap => {
    const words = cap.dataset.text.split(" "), n = +cap.dataset.n || 3, chunks = [];
    for (let i = 0; i < words.length; i += n) chunks.push(words.slice(i, i + n));
    if (still) { cap.textContent = chunks[0].join(" "); return; }
    let c = 0, w = 0, timer = null;
    const show = () => {
      if (w === 0) cap.innerHTML = chunks[c].map(x => `<span>${x}</span>`).join("");
      const sp = cap.children;
      [...sp].forEach((el, k) => { if (k <= w) el.classList.add("in"); el.classList.toggle("on", k === w); });
      w++;
      if (w >= sp.length) { w = 0; c = (c + 1) % chunks.length; timer = setTimeout(show, 620); }
      else timer = setTimeout(show, 330);
    };
    if ("IntersectionObserver" in window) new IntersectionObserver(es => {
      if (es[0].isIntersecting) { if (!timer) show(); } else { clearTimeout(timer); timer = null; }
    }).observe(cap); else show();
  });
})();
