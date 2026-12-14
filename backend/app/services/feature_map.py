"""Describe visible user tasks and navigation independently of the code graph."""

from collections import defaultdict
from html import unescape
from pathlib import PurePosixPath
import re

TITLE = re.compile(
    r"""<(?:base-page|BasePage)\b[^>]*?\stitle=["']([^"']{2,85})["']"""
    r"|<h1\b[^>]*>\s*([^<>{}]{2,85})\s*</h1>"
    r"|<title>\s*([^<>{}]{2,100})\s*</title>",
    re.I,
)
BUTTON = re.compile(
    r"<(?:[\w-]+-)?button\b[^>]*>\s*([^<>{}]{2,32})\s*</(?:[\w-]+-)?button>", re.I
)
INTRO = re.compile(
    r"""<p\b[^>]*class(?:Name)?=["'][^"']*(?:hero-copy|subtitle|description|intro|summary)[^"']*["'][^>]*>\s*([^<>{}]{6,130})\s*</p>""",
    re.I,
)
GENERIC = {
    "取消",
    "确定",
    "确认",
    "刷新",
    "重试",
    "返回",
    "关闭",
    "下一步",
    "上一步",
    "重置",
    "展开",
    "收起",
    "保存",
    "查询",
    "搜索",
    "删除",
    "编辑",
    "更多",
    "提交",
    "清空",
    "新增",
    "修改",
    "查看",
    "详情",
    "下载",
    "导出",
    "导入",
    "继续",
    "返回首页",
    "返回修改",
}


def clean(text):
    return " ".join(unescape(text).split())


def build(sources, graph):
    pages = {p["path"]: p for p in graph["pages"]}
    labels = {}
    for path, source in sources.items():
        if re.search(
            r"(menu|routes?|navigation|sidebar)", PurePosixPath(path).stem, re.I
        ):
            for match in re.finditer(
                r"""['"](/[^'"\s]+)['"]\s*:\s*['"]([^'"{}\n]{2,40})['"]""", source
            ):
                labels[match[1]] = clean(match[2])
    features = {}
    home = None
    groups = defaultdict(list)
    for path, source in sources.items():
        file = PurePosixPath(path)
        if file.suffix.lower() not in {
            ".html",
            ".htm",
            ".tsx",
            ".jsx",
            ".vue",
        }:
            continue
        if (
            pages
            and file.suffix.lower() in {".html", ".htm"}
            and not any(
                e["kind"] == "页面跳转" and path in (e["source"], e["target"])
                for e in graph["edges"]
            )
        ):
            continue
        if (
            file.suffix in {".vue", ".tsx", ".jsx"}
            and path not in pages
            and "components" in file.parts
        ):
            continue
        # Preserve line offsets but ignore comments and scripts containing markup examples.
        text = re.sub(
            r"<!--.*?-->|<script\b.*?</script>",
            lambda m: "\n" * m[0].count("\n"),
            source,
            flags=re.S | re.I,
        )
        title = TITLE.search(text)
        if not title:
            continue
        name = clean(next(v for v in title.groups() if v))
        if (
            not name
            or "{" in name
            or "$" in name
            or re.fullmatch(r"[\w]+(?:_[\w]+)+", name, re.ASCII)
        ):
            continue
        page = pages.get(path, {})
        route = page.get("route", "")
        if not route and file.suffix == ".vue" and pages and "pages" in file.parts:
            continue
        actions = {}
        for button in BUTTON.finditer(text):
            action = clean(button[1])
            if action not in GENERIC and not action.startswith(
                ("返回", "取消", "关闭")
            ):
                actions.setdefault(action, text.count("\n", 0, button.start()) + 1)
        intro = INTRO.search(text)
        summary = clean(intro[1]) if intro else ""
        # Prefer task-specific controls over dialog and view state controls.
        useful = [
            a
            for a in actions
            if re.search(
                r"录入|分析|批量|发布|上传|导出|下载|推送|推荐|追踪|反馈|承接|分配|申请|邀请|审批|添加|生成|审核|匹配|创建|导入|提交|发起|统计|查询|发送",
                a,
            )
            and not a.endswith(("设置", "账号"))
        ]
        filters = re.findall(
            r"""<(?:el-|a-)?select\b[^>]*?\saria-label=["']([^"'{}]{2,18})["']""",
            text,
            re.I,
        )
        columns = re.findall(
            r"""<(?:el-|a-)?table-column\b[^>]*?\slabel=["']([^"'{}]{2,18})["']""",
            text,
            re.I,
        )
        columns = list(
            dict.fromkeys(c for c in columns if c not in {"操作", "序号", "编号"})
        )
        sentences = [summary.rstrip("。")] if summary else []
        filters = [f.removesuffix("筛选") for f in filters if f != "筛选"]
        if filters:
            sentences.append("可按" + "、".join(dict.fromkeys(filters[:3])) + "筛选")
        if columns and not intro:
            sentences.append(
                "可查看"
                + "、".join(columns[:4])
                + ("等信息" if len(columns) > 4 else "")
            )
        verbs = [
            a.removeprefix("确认并").removeprefix("前往")
            for a in useful
            if not a.endswith(("追踪", "统计"))
        ]
        if verbs:
            sentences.append("支持" + "、".join(verbs[:4]))
        summary = "。".join(sentences) + ("。" if sentences else "")
        area = page.get("area") or str(file.parent)
        item = dict(
            id=path,
            title=name,
            text=summary,
            path=path,
            line=text.count("\n", 0, title.start()) + 1,
            actions=[dict(label=a, path=path, line=n) for a, n in actions.items()],
        )
        features[path] = item
        groups[area].append(path)
        if route == "/" or (
            home is None
            and file.name in {"index.html", "index.htm", "page.tsx", "index.vue"}
        ):
            home = path
    links = {}

    def connect(a, b, path, line):
        if a not in features or b not in features or a == b:
            return
        edge = links.setdefault((a, b), dict(source=a, target=b, evidence=[]))
        ref = dict(path=path, line=line)
        if ref not in edge["evidence"]:
            edge["evidence"].append(ref)

    for site in graph.get("navigation", []):
        connect(site["source"], site["target"], site["path"], site["line"])
    for edge in graph["edges"]:
        if edge["kind"] == "页面跳转":
            connect(edge["source"], edge["target"], edge["path"], edge["line"])
    sections = []
    for area, paths in groups.items():
        first = next((p for p in pages.values() if p["area"] == area), None)
        prefix = "/" + first["route"].strip("/").split("/")[0] if first else ""

        def score(path):
            return (sum(a == path for a, b in links), len(features[path]["actions"]))

        paths.sort(key=score, reverse=True)
        entry = next(
            (
                p["path"]
                for p in pages.values()
                if p["area"] == area and p["route"] == prefix and p["path"] in features
            ),
            None,
        )
        title = labels.get(prefix) or features[entry or paths[0]]["title"]
        sections.append(
            dict(
                title=title,
                items=paths,
                heading=labels.get(prefix)
                or (features[entry]["title"] if entry else ""),
            )
        )
    sections.sort(key=lambda g: sum(a in g["items"] for a, b in links), reverse=True)
    for item in features.values():
        destinations = [features[b]["title"] for a, b in links if a == item["id"]]
        if not item["text"] and destinations:
            item["text"] = "可从这里进入" + "、".join(destinations[:3]) + "。"
    return dict(
        home=home,
        items=list(features.values()),
        groups=sections,
        links=list(links.values()),
    )
