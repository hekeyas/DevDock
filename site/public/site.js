const $ = (selector) => document.querySelector(selector);
const repo = "https://github.com/hekeyas/DevDock";
const nodes = {
  map: [
    "项目脉络图",
    "Workflow",
    "violet",
    "导入仓库后，DevDock 从源码归纳功能和关联。你可以核对出处，也可以补上遗漏的关系。",
  ],
  local: [
    "本地仓库",
    "Repo",
    "blue",
    "打开电脑上的项目，查看文件和提交记录，或生成项目脉络图。",
  ],
  index: [
    "源码索引",
    "Search",
    "green",
    "找到功能背后的定义和调用位置，为图谱里的连线提供依据。",
  ],
  source: [
    "源码定位",
    "FileCode",
    "blue",
    "顺着功能之间的连线，查看相关代码在哪个文件、哪一行。",
  ],
  agent: [
    "项目 Agent",
    "SparkleFill",
    "violet",
    "选中图里的函数或文件，问 AI 这段代码做了什么，或请它提出修改方案。",
  ],
  repo: [
    "GitHub 仓库",
    "RepoClone",
    "blue",
    "登录 GitHub，找到你有权访问的仓库，选一个本地目录存放代码。",
  ],
  git: [
    "Git 历史",
    "GitBranch",
    "gold",
    "查看每次提交改了什么，再对照工作区里还没提交的改动。",
  ],
  edit: [
    "代码编辑器",
    "Code",
    "green",
    "在浏览器里编辑本地文件，用内置终端运行项目或执行测试。",
  ],
  patch: [
    "补丁审阅",
    "FileDiff",
    "green",
    "逐个文件对照 AI 建议增删的代码。点击「应用修改」后，改动才会写入工作区。",
  ],
};
const edges = [
  ["local", "map", "查看结构"],
  ["index", "map", "提取关系"],
  ["map", "source", "跳到代码"],
  ["map", "agent", "解读代码"],
  ["repo", "local", "克隆项目"],
  ["local", "index", "分析文件"],
  ["local", "git", "查看提交"],
  ["source", "edit", "打开文件"],
  ["agent", "patch", "起草修改"],
  ["edit", "agent", "选中文件"],
  ["patch", "git", "核对改动"],
  ["git", "edit", "查看文件"],
];
const menu = $("#nodes");
Object.entries(nodes).forEach(([id, [label]]) =>
  menu.add(new Option(label, id)),
);
let current = "map",
  trail = [];
function card(id, tag) {
  const [name, icon, color] = nodes[id];
  const el = document.createElement(tag ? "button" : "div");
  el.className = "node";
  el.dataset.tint = color;
  el.innerHTML =
    '<span class="tile"><svg aria-hidden="true" class="icon"><use href="./icons.svg#' +
    icon +
    '"/></svg></span><span>' +
    name +
    (tag ? "<small>" + tag + "</small>" : "") +
    "</span>";
  if (tag) {
    el.setAttribute("aria-label", name + "，" + tag);
    el.onclick = () => select(id);
  }
  return el;
}
function select(id, remember = true) {
  if (remember && current !== id) trail = [...trail.slice(-24), current];
  current = id;
  menu.value = id;
  $("#back").disabled = !trail.length;
  $("#reset").disabled = id === "map" && !trail.length;
  $("#node-title").textContent = nodes[id][0];
  $("#node-text").textContent = nodes[id][3];
  $("#center").replaceChildren(card(id));
  for (const left of [true, false]) {
    const col = $(left ? "#upstream" : "#downstream");
    const list = edges.filter((e) => e[left ? 1 : 0] === id);
    col.replaceChildren(...list.map((e) => card(e[left ? 0 : 1], e[2])));
    if (!list.length) {
      const no = document.createElement("span");
      no.className = "empty";
      no.textContent = left ? "从这里开始" : "到此结束";
      col.append(no);
    }
  }
  draw();
}
function draw() {
  const svg = $(".lines"),
    box = svg.getBoundingClientRect();
  const center = $("#center .node").getBoundingClientRect();
  // Convert scaled screen coordinates back to the chart's local SVG units.
  const relX = (x) =>
      Math.round(((x - box.left) * svg.clientWidth) / box.width),
    relY = (y) => Math.round(((y - box.top) * svg.clientHeight) / box.height);
  svg.replaceChildren();
  for (const left of [true, false]) {
    const all = document.querySelectorAll(
      left ? "#upstream .node" : "#downstream .node",
    );
    all.forEach((n, i) => {
      const rect = n.getBoundingClientRect();
      const x1 = relX(left ? rect.right : center.right),
        x2 = relX(left ? center.left : rect.left) - 1;
      const y = relY(rect.top + rect.height / 2),
        cy =
          relY(center.top + center.height / 2) +
          (i - (all.length - 1) / 2) * 15;
      const y1 = left ? y : cy,
        y2 = left ? cy : y;
      const middle = (x1 + x2) / 2;
      const line = document.createElementNS(
        "http://www.w3.org/2000/svg",
        "path",
      );
      line.setAttribute(
        "d",
        `M${x1} ${y1} C${middle} ${y1},${middle} ${y2},${x2 - 2} ${y2} M${x2 - 6} ${y2 - 3}L${x2 - 1} ${y2}l-5 3`,
      );
      line.setAttribute("stroke", "#9d97d6");
      line.setAttribute("stroke-width", "1.55");
      line.setAttribute("fill", "none");
      line.setAttribute("stroke-linecap", "round");
      svg.append(line);
    });
  }
}
// README links can open one of the example features directly.
const initialFeature =
  new URLSearchParams(location.search).get("feature") ?? "map";
select(Object.hasOwn(nodes, initialFeature) ? initialFeature : "map", false);
new ResizeObserver(draw).observe($(".chart"));
document.fonts.ready.then(draw);
menu.onchange = () => select(menu.value);
$("#back").onclick = () => {
  if (trail.length) select(trail.pop(), false);
};
$("#reset").onclick = () => {
  trail = [];
  select("map", false);
};
const toggle = $(".menu");
function mobile(on) {
  toggle.setAttribute("aria-expanded", String(on));
  $(".bar nav").classList.toggle("visible", on);
}
toggle.onclick = () => mobile(toggle.getAttribute("aria-expanded") !== "true");
$(".bar nav").onclick = () => mobile(false);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") mobile(false);
});

// Replay the three sample deliveries locally. R17 is delivered twice and R18
// belongs to a separate return for the same order and SKU.
const deliveries = [
  { time: "10:02", order: "8042", line: "R17" },
  { time: "10:03", order: "8042", line: "R17" },
  { time: "15:26", order: "8042", line: "R18" },
];
const rules = document.querySelectorAll("[data-rule]");
function replay(rule) {
  const seen = new Set();
  let units = 0;
  for (const button of rules)
    button.setAttribute("aria-pressed", String(button.dataset.rule === rule));
  const rows = deliveries.map((delivery) => {
    const key = delivery[rule];
    const skip = rule !== "none" && seen.has(key);
    seen.add(key);
    if (!skip) units++;
    const row = document.createElement("p");
    row.innerHTML = `<code>${delivery.time}</code><b>明细 ${delivery.line}</b><span>${skip ? "跳过" : "入账"}</span><strong>${skip ? "—" : "+1"}</strong>`;
    row.classList.toggle("skipped", skip);
    return row;
  });
  $("#ledger").replaceChildren(...rows);
  $("#total").textContent = `入库 ${units} 件`;
  $("#balance").textContent = ["漏记 R18", "与签收数量一致", "重复记入 R17"][
    units - 1
  ];
  $("#balance").classList.toggle("good", units === 2);
}
for (const button of rules) button.onclick = () => replay(button.dataset.rule);
replay("order");

// Native scrolling drives all three scenes. In compact layouts or with reduced
// motion, the same content stays in the document with its normal controls.
const views = Array.from(document.querySelectorAll("[data-view]"));
const screens = document.querySelectorAll(".screen");
function showView(btn) {
  if (btn.getAttribute("aria-pressed") === "true") return;
  for (const b of views) b.setAttribute("aria-pressed", String(b === btn));
  for (const screen of screens) screen.hidden = screen.id !== btn.dataset.view;
}

const motion = matchMedia("(prefers-reduced-motion: no-preference)");
const hero = $("#play"),
  highlights = $("#highlights"),
  example = $("#features");
const intro = $(".intro"),
  deck = $(".deck"),
  cue = $(".scroll-cue");
const brush = $("#brush"),
  wipe = $(".wipe"),
  closeup = $(".closeup");
const phrases = $(".phrases"),
  lines = Array.from(phrases.children);
const clamp = (n) => Math.max(0, Math.min(1, n));
const ease = (t) => t * t * (3 - 2 * t);
const motionButton = $("#motion");
let animated = motion.matches;
let header, shiftX, shiftY, zoom, frame, mobileTravel;
const travel = new Map();
const tour = $(".tour");
let lastCover, lastPanel, lastDemo;

function layout() {
  lastCover = lastPanel = lastDemo = undefined;
  header = $(".bar").offsetHeight;
  const room = window.innerHeight - header;
  const wide = matchMedia("(min-width: 921px)").matches;
  for (const section of [hero, highlights, example]) {
    const stage = section.firstElementChild;
    const fits = stage.offsetHeight <= room + 1;
    const pin = animated && fits && (wide || section !== hero);
    section.classList.toggle("pin", pin);
    travel.set(section, pin ? section.offsetHeight - stage.offsetHeight : 0);
  }

  shiftX = (hero.clientWidth - deck.offsetWidth) / 2 - deck.offsetLeft;
  shiftY =
    (hero.firstElementChild.offsetHeight - deck.offsetHeight) / 2 -
    deck.offsetTop;
  zoom = Math.min(1.42, (room - 90) / deck.offsetHeight);
  mobileTravel =
    !wide && animated
      ? Math.max(140, deck.offsetTop + deck.offsetHeight / 2 - room / 2)
      : 0;
  if (!travel.get(hero)) {
    deck.style.removeProperty("transform");
    deck.style.removeProperty("--spread");
    deck.style.removeProperty("--titles");
    intro.style.removeProperty("transform");
    intro.style.removeProperty("opacity");
    intro.inert = false;
    cue.style.removeProperty("opacity");
    cue.inert = false;
  }
  if (!travel.get(highlights)) {
    closeup.style.removeProperty("transform");
    phrases.style.removeProperty("transform");
    for (const line of lines) line.style.removeProperty("opacity");
  }
  render();
}

function fold(t) {
  deck.style.setProperty("--spread", 1 - ease(t));
  deck.style.setProperty("--titles", 1 - clamp(t * 3.5));
}

function cover(t) {
  const open = ease(clamp((t - 0.08) / 0.77));
  const fade = ease(clamp(t / 0.36));
  intro.style.opacity = 1 - fade;
  intro.style.transform = `translateY(${-40 * fade}px)`;
  intro.inert = fade === 1;
  cue.style.opacity = 1 - fade;
  cue.inert = intro.inert;
  fold(clamp(t / 0.75));
  deck.style.transform = `translate(${open * shiftX}px,${open * shiftY}px) scale(${1 + open * (zoom - 1)})`;
}

function panorama(t, distance) {
  // Start painting while the panel enters, then scroll the copy over it.
  const painted = clamp(1 + distance / ((window.innerHeight - header) * 0.84));
  wipe.style.visibility = painted === 1 ? "hidden" : "visible";
  if (painted < 1) {
    brush.setAttribute("stroke-dashoffset", 1 - painted);
    wipe.style.opacity = clamp((1 - painted) * 10);
  }
  const index = clamp((t - 0.08) / 0.84) * (lines.length - 1);
  phrases.style.transform = `translateY(${(((lines.length - 1) / 2 - index) * 100) / lines.length}%)`;
  for (const [i, line] of lines.entries()) {
    const proximity = clamp(1 - Math.abs(index - i));
    line.style.opacity =
      (0.16 + 0.84 * ease(proximity)) * clamp((painted - 0.65) / 0.32);
  }
  closeup.style.transform = `translate(${(t - 0.5) * 10}%, ${(t - 0.5) * 12}%) scale(${1.28 - 0.14 * t})`;
}

function render() {
  frame = 0;
  if (!animated) return;
  const distance = header - hero.getBoundingClientRect().top;
  const panel = header - highlights.getBoundingClientRect().top;
  const demo = header - example.getBoundingClientRect().top;
  const length = travel.get(hero) || mobileTravel;
  const t = length && clamp(distance / length);
  if (length && t !== lastCover) {
    lastCover = t;
    if (mobileTravel) {
      fold(t);
      deck.style.transform = `scale(${0.96 + ease(t) * 0.08})`;
    } else cover(t);
  }
  const position = Math.max(
    -window.innerHeight,
    Math.min(panel, travel.get(highlights)),
  );
  if (travel.get(highlights) && position !== lastPanel) {
    lastPanel = position;
    panorama(clamp(position / travel.get(highlights)), position);
  }
  const progress = travel.get(example) && clamp(demo / travel.get(example));
  if (travel.get(example) && progress !== lastDemo) {
    lastDemo = progress;
    const step = Math.min(
      Math.floor(progress * views.length),
      views.length - 1,
    );
    showView(views[step]);
    tour.style.setProperty("--elapsed", progress * views.length - step);
    tour.style.setProperty("--progress", progress);
  }
}
function requestRender() {
  if (!frame) frame = requestAnimationFrame(render);
}
views.forEach((btn, i) => {
  btn.onclick = () => {
    const length = travel.get(example);
    if (length) {
      const start =
        window.scrollY + example.getBoundingClientRect().top - header;
      window.scrollTo({
        top: start + (length * i) / views.length + 1,
        behavior: "instant",
      });
    }
    showView(btn);
  };
});
window.addEventListener("scroll", requestRender, { passive: true });
window.addEventListener("resize", layout);

// Keep the current section in view when switching between the two page lengths.
function setMotion(enabled) {
  const anchor = [...document.querySelectorAll("main > section")]
    .reverse()
    .find((el) => el.getBoundingClientRect().top <= window.innerHeight / 2);
  const top = anchor?.getBoundingClientRect().top;
  const wasPinned = anchor?.classList.contains("pin");
  const active = views.findIndex(
    (b) => b.getAttribute("aria-pressed") === "true",
  );
  animated = enabled;
  document.documentElement.classList.toggle("motion", enabled);
  motionButton.setAttribute("aria-pressed", String(enabled));
  motionButton.title = enabled ? "关闭滚动动效" : "开启滚动动效";
  layout();
  if (anchor && top !== undefined) {
    let visibleTop = wasPinned ? Math.max(header, top) : top;
    if (anchor === example && travel.get(example)) {
      visibleTop = header - (active * travel.get(example)) / views.length - 1;
    }
    window.scrollBy({
      top: anchor.getBoundingClientRect().top - visibleTop,
      behavior: "instant",
    });
    render();
  }
}
motionButton.hidden = false;
motionButton.onclick = () => setMotion(!animated);
motion.addEventListener("change", (e) => setMotion(e.matches));
const sizes = new ResizeObserver(layout);
for (const el of [$(".top"), $("#features .section"), phrases])
  sizes.observe(el);
setMotion(animated);

// A README deep link should land on the expanded chart, never midway through
// the intro. Let the browser finish its initial fragment jump before centering.
function focusGraph() {
  if (location.hash !== "#graph") return;
  const offset = travel.get(hero) || mobileTravel;
  if (!offset) return;
  window.scrollTo({
    top: window.scrollY + hero.getBoundingClientRect().top - header + offset,
    behavior: "instant",
  });
  render();
}
window.addEventListener("load", () => requestAnimationFrame(focusGraph));
window.addEventListener("hashchange", focusGraph);

let timer;
const manual = $("#manual");
$("#manual button").onclick = () => manual.close();
document.querySelectorAll("[data-copy]").forEach((btn) => {
  btn.onclick = async () => {
    const text =
      btn.dataset.copy === "repo" ? repo : $("#commands").textContent;
    try {
      if (navigator.clipboard) await navigator.clipboard.writeText(text);
      else {
        const area = document.createElement("textarea");
        area.value = text;
        area.className = "buffer";
        document.body.append(area);
        try {
          area.select();
          if (!document.execCommand("copy")) throw Error("copy unavailable");
        } finally {
          area.remove();
          btn.focus();
        }
      }
      const toast = $(".toast");
      toast.textContent =
        btn.dataset.copy === "repo" ? "已复制仓库地址" : "已复制安装和启动命令";
      toast.hidden = false;
      clearTimeout(timer);
      timer = setTimeout(() => (toast.hidden = true), 2000);
    } catch {
      const field = $("#manual textarea");
      field.value = text;
      manual.showModal();
      field.select();
    }
  };
});
