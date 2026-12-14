from unittest import TestCase

from app.services.feature_map import build


class FeatureMapTest(TestCase):
    def test_visible_tasks_and_navigation_only(self):
        sources = {
            "pages/shop/index.vue": """<script setup>
const internalVariable = '<h1>假标题</h1>'
</script>
<!-- <h1>废弃</h1> -->
<template><BasePage title="订单管理">
<el-select aria-label="订单状态筛选"/>
<el-table-column label="客户名称"/>
<el-button @click="runExport()">导出订单</el-button>
<button>取消</button></BasePage></template>""",
            "pages/shop/detail.vue": "<h1>订单详情</h1>",
            "pages/shop/hidden.vue": '<BasePage :title="computedTitle"/>',
            "menu.ts": "const titles = {'/shop':'商城服务'}",
        }
        main, detail, hidden, _ = sources
        nav = dict(source=main, target=detail, path=main, line=8)
        view = build(
            sources,
            {
                "pages": [
                    dict(path=p, area="pages/shop", route=r)
                    for p, r in zip(
                        [main, detail, hidden],
                        ["/shop", "/shop/detail", "/shop/hidden"],
                    )
                ],
                "navigation": [
                    nav,
                    nav,
                    dict(nav, target=None),
                    dict(nav, source=None),
                ],
                "edges": [dict(source=detail, target=main, kind="导入")],
            },
        )
        self.assertEqual(view["groups"][0]["heading"], "商城服务")
        self.assertEqual(len(view["items"]), 2)
        task = view["items"][0]
        self.assertEqual(task["title"], "订单管理")
        self.assertEqual(
            task["text"], "可按订单状态筛选。可查看客户名称。支持导出订单。"
        )
        self.assertEqual(task["actions"], [dict(label="导出订单", line=8, path=main)])
        self.assertEqual(
            view["links"],
            [dict(source=main, target=detail, evidence=[dict(path=main, line=8)])],
        )

    def test_static_home_and_technical_only_project(self):
        plain = {"pages": [], "edges": []}
        self.assertFalse(build({"main.py": "def internal(): pass"}, plain)["items"])
        view = build(
            {
                "index.html": '<title>个人主页</title><p class="hero-copy">在这里阅读我的博客。</p>'
            },
            plain,
        )
        self.assertEqual(view["home"], "index.html")
        self.assertEqual(view["items"][0]["text"], "在这里阅读我的博客。")
