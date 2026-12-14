import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.services import agent_progress, project_map
from app.services.agent_tools import Tool, Toolset


class FrontendRelationsTest(unittest.TestCase):
    def test_declared_route_indirect_request_and_global_guard_are_separate(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            files = {
                ".gitignore": "src/typed-router.d.ts\n",
                "vite.config.ts": """import VueRouter from 'unplugin-vue-router/vite'
VueRouter({dts: 'src/typed-router.d.ts',routesFolder: {src:'src/pages', exclude:['**/components/**']}})""",
                "src/typed-router.d.ts": "interface Routes {\n '/shop/[id]': RouteRecordInfo<'/shop/[id]','/shop/:id',never,never>\n}",
                "src/pages/shop/[id].vue": """<script setup>\nimport {load} from '../../api'\nload()\n</script><template><p>Shop</p></template>""",
                "src/pages/shop/components/Card.vue": "<template><button>Card</button></template>",
                "src/api.ts": """import request from './request'
export function load(){return request.get('/shop')}
export function unused(){return request.delete('/unused')}""",
                "src/request.ts": "import axios from 'axios'\nconst request=axios.create({baseURL:'/api'})\nexport default request",
                "src/main.ts": "import request from './request'\nrequest.post('/sign-in')",
            }
            for p, s in files.items():
                dest = root / p
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_text(s)
            graph = project_map.build(root)
            self.assertEqual([p["route"] for p in graph["pages"]], ["/shop/:id"])
            page = graph["pages"][0]
            self.assertTrue(page["confirmed"])
            self.assertEqual(
                page["evidence"], {"path": "src/typed-router.d.ts", "line": 2}
            )
            self.assertEqual(
                [(r["endpoint"], r["via"]) for r in page["requests"]],
                [("GET /api/shop", ["src/api.ts"])],
            )
            self.assertEqual(
                graph["global_requests"][0]["endpoint"], "POST /api/sign-in"
            )
            self.assertTrue(
                any(e["source"] == page["area"] for e in graph["module_edges"])
            )

    def test_route_navigation_tracks_components_parameters_guards_and_unknowns(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            home, detail = "src/pages/index.vue", "src/pages/items/[id].vue"
            card = "src/components/Card.vue"
            files = {
                "vite.config.ts": "import VueRouter from 'unplugin-vue-router/vite'",
                "typed-router.d.ts": """type Routes = {
                 '/items/[id]': RouteRecordInfo<'/items/[id]', '/items/:id', never,never> }""",
                home: """<script setup>import Card from '../components/Card.vue'</script>
<template><Card/></template>""",
                card: """<template>
<button @click="router.push(`/items/${item.id}`)">Open</button>
<RouterLink :to="{name: '/items/[id]'}">Named</RouterLink>
</template>""",
                detail: """<script setup>
router.push(unknown)
router.back()
router.replace({query: {detail: 1}})
</script>
<template><router-link to="/">Home</router-link></template>""",
                "src/main.ts": """router.beforeEach((to, from, next) => next('/'))
router.beforeEach(to => { if (!to.meta.ok) return '/items/42' })
function other(next) {next('/')}""",
            }
            for path, content in files.items():
                dest = root / path
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_text(content)
            sites = project_map.build(root)["navigation"]
            self.assertCountEqual(
                [
                    (n["source"], n["target"], n["kind"], n["path"], n["line"])
                    for n in sites
                ],
                [
                    (home, detail, "push", card, 2),
                    (home, detail, "link", card, 3),
                    (detail, home, "link", detail, 6),
                    (detail, None, "push", detail, 2),
                    (detail, None, "back", detail, 3),
                    (detail, detail, "replace", detail, 4),
                    (None, home, "guard", "src/main.ts", 1),
                    (None, detail, "guard", "src/main.ts", 2),
                ],
            )

    def test_progress_records_real_tool_completion_and_failure(self):
        from uuid import uuid4

        key = str(uuid4())
        with self.assertRaises(ValueError):
            with agent_progress.track(key):
                Toolset(
                    {"read_source": Tool("", lambda path: "private file contents")}
                ).dispatch("read_source", "main.ts")
                running = agent_progress.status(key)
                self.assertEqual(running["state"], "running")
                self.assertIn("main.ts", running["events"][-1]["message"])
                self.assertNotIn("private file contents", str(running))
                raise ValueError()
        self.assertEqual(agent_progress.status(key)["state"], "failed")
