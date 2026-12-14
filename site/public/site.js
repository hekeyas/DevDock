const $ = (selector) => document.querySelector(selector);
const repo = "https://github.com/hekeyas/DevDock";
const nodes = {
  map: [
    "项目脉络图",
    "Workflow",
    "violet",
    "DevDock 从仓库中梳理出调用关系。选中一处调用，就能查看源码或请 AI 解释。",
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
    "找出函数在哪里定义、在哪里被调用，为图谱里的连线提供依据。",
  ],
  source: [
    "源码定位",
    "FileCode",
    "blue",
    "选中图上的一条连线，查看这次调用发生在哪个文件的哪一行。",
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
  const relX = (x) => Math.round(x - box.left),
    relY = (y) => Math.round(y - box.top);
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
        cy = relY(
          center.top + center.height / 2 + (i - (all.length - 1) / 2) * 15,
        );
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
document.querySelectorAll("[data-view]").forEach((btn) => {
  btn.onclick = () => {
    document
      .querySelectorAll("[data-view]")
      .forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
    document
      .querySelectorAll(".screen")
      .forEach((el) => (el.hidden = el.id !== btn.dataset.view));
  };
});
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
