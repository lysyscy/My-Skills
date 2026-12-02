import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


RENDERER = Path(__file__).resolve().parents[1] / "scripts/render_report.py"


class ReportResultsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.batch_path = self.root / "batch.json"
        self.results_path = self.root / "results.json"
        self.report_path = self.root / "report.html"
        item = {
            "id": "APP-1",
            "target": "示例",
            "current": "1.0",
            "candidate": "1.1",
            "risk": "隔离验证",
            "action": "更新示例",
            "ready": True,
            "safe": True,
            "details": {"依据": "上游发布"},
        }
        self.batch = {
            "schema": 1,
            "batch": "2026-11-27",
            "caption": "批前检查",
            "groups": [{"name": "工具", "items": [item, dict(item, id="APP-2")]}],
            "pending": [],
            "current": [],
            "paused": [],
        }
        self.results = {
            "schema": 1,
            "batch": self.batch["batch"],
            "items": {
                "APP-1": {"status": "pushed", "summary": "远端已回读"},
                "APP-2": {"status": "local", "summary": "一份 </script> <样例> 已生成"},
            },
            "decisions": [],
            "operations": [],
        }
        self.write_json(self.batch_path, self.batch)

    def write_json(self, file, value):
        file.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def render(self, *options):
        return subprocess.run(
            [sys.executable, str(RENDERER), str(self.batch_path), str(self.report_path), *map(str, options)],
            capture_output=True, encoding="utf-8", timeout=15,
        )

    def payload(self, name):
        page = self.report_path.read_text(encoding="utf-8")
        return json.loads(re.search(
            rf'<script id="{name}" type="application/json">(.*?)</script>', page, re.S,
        ).group(1))

    def test_preserves_original_plan_and_reports_all_results(self):
        self.write_json(self.results_path, self.results)
        run = self.render("--results", self.results_path)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.payload("report-data"), self.batch)
        self.assertEqual(self.payload("result-data"), self.results)

    def test_rejects_missing_unknown_or_duplicate_candidate_results(self):
        items = self.results["items"]
        cases = [
            ({"APP-1": items["APP-1"]}, "missing keys"),
            (dict(items, OTHER=items["APP-1"]), "unknown keys"),
            (dict(items, **{"APP-1": {"status": "unclear", "summary": "待查"}}), "status is unknown"),
        ]
        for selections, error in cases:
            with self.subTest(error=error):
                self.write_json(self.results_path, dict(self.results, items=selections))
                run = self.render("--results", self.results_path)
                self.assertEqual(run.returncode, 2)
                self.assertIn(error, run.stderr)
                self.assertFalse(self.report_path.exists())
        duplicate = json.dumps(self.results).replace('"APP-2"', '"APP-1"')
        self.results_path.write_text(duplicate, encoding="utf-8")
        run = self.render("--results", self.results_path)
        self.assertEqual(run.returncode, 2)
        self.assertIn("duplicate JSON key", run.stderr)
        self.assertFalse(self.report_path.exists())

    def test_updates_same_report_only_when_explicit_and_leaves_bad_inputs_intact(self):
        self.assertEqual(self.render().returncode, 0)
        old = self.report_path.read_bytes()
        self.write_json(self.results_path, self.results)
        self.assertEqual(self.render("--results", self.results_path).returncode, 2)
        self.assertEqual(self.render("--update-existing").returncode, 2)
        self.assertEqual(self.report_path.read_bytes(), old)
        run = self.render("--results", self.results_path, "--update-existing")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.payload("result-data"), self.results)
        updated = self.report_path.read_bytes()
        self.write_json(self.results_path, dict(self.results, items={}))
        self.assertEqual(self.render("--results", self.results_path, "--update-existing").returncode, 2)
        self.assertEqual(self.report_path.read_bytes(), updated)
        self.write_json(self.results_path, self.results)
        self.write_json(self.batch_path, dict(self.batch, caption="另一份计划"))
        run = self.render("--results", self.results_path, "--update-existing")
        self.assertEqual(run.returncode, 2)
        self.assertIn("same original batch plan", run.stderr)
        self.assertEqual(self.report_path.read_bytes(), updated)

    def test_partial_completion_keeps_the_plan_and_surfaces_unverified_steps(self):
        restart = "进程仍为 1.0。重启后核对实际加载版本。"
        deploy = "生产部署未验证。部署后核对运行版本及健康检查。"
        exclusion = "用户明确将 <旧版插件> 移出本批。"
        self.batch = {
            "schema": 2,
            "batch": self.batch["batch"],
            "caption": "更新前核对",
            "groups": [{"name": "工具与项目", "items": [
                {
                    "id": "APP-1", "target": "桌面客户端", "current": "1.0", "candidate": "1.1", "ready": True,
                    "details": {"安装入口": "官方安装器"},
                    "actions": [{"when": "now", "work": "安装 1.1", "verify": "核对磁盘与进程版本"}],
                },
                {
                    "id": "APP-2", "target": "工作台依赖", "current": "2.0", "candidate": "2.1", "ready": True,
                    "details": {"验证基准": "main 分支"},
                    "actions": [{"when": "after-authorization", "work": "部署生产", "verify": "核对运行版本"}],
                },
            ]}],
            "decisions": [], "operations": [], "notices": [], "followups": [], "current": [], "paused": [],
        }
        self.results["items"] = {
            "APP-1": {"status": "installed", "summary": "磁盘已安装 1.1", "pending": restart},
            "APP-2": {"status": "pushed", "summary": "远端 main 已回读提交 1273abc", "pending": deploy},
            "APP-3": {"status": "skipped", "summary": "按本批范围排除", "exclusion_reason": exclusion},
        }
        items = self.batch["groups"][0]["items"]
        items.append(dict(items[0], id="APP-3", target="旧版插件"))
        self.write_json(self.batch_path, self.batch)
        run = self.render()
        self.assertEqual(run.returncode, 0, run.stderr)
        original_plan = self.payload("report-data")
        original_input = self.batch_path.read_bytes()

        self.write_json(self.results_path, self.results)
        run = self.render("--results", self.results_path, "--update-existing")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.batch_path.read_bytes(), original_input)
        self.assertEqual(self.payload("report-data"), original_plan)

        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is required to run the generated report JavaScript")
        page = self.report_path.read_text(encoding="utf-8")
        markup = page.split('<script id="report-data"', 1)[0]
        header = re.search(r"<header>(.*?)</header>", markup, re.S).group(1)
        header_ids = re.findall(r'\bid="([^"]+)"', header)
        ids = re.findall(r'\bid="([^"]+)"', markup)
        script = re.findall(r"<script>(.*?)</script>", page, re.S)[0]
        for_report = """
            function element() {
              return {
                textContent: '', children: [], dataset: {},
                classList: {add() {}, toggle() {}},
                append(child) { this.children.push(child); },
                setAttribute() {}, addEventListener() {},
              };
            }
            const elements = Object.fromEntries(IDS.map(id => [id, element()]));
            const document = {getElementById: id => elements[id], createElement: element};
            elements['report-data'] = {textContent: PLAN};
            elements['result-data'] = {textContent: RESULTS};
        """.replace("IDS", json.dumps(ids)).replace(
            "PLAN", json.dumps(json.dumps(self.payload("report-data"))),
        ).replace("RESULTS", json.dumps(json.dumps(self.payload("result-data"))))
        readback = """
            function text(value) {
              if (typeof value === 'string') return value;
              if (value.hidden) return '';
              return value.textContent + value.children.map(text).join(' ');
            }
            console.log(JSON.stringify({
              header: HEADER_IDS.map(id => text(elements[id])).join(' '),
              table: text(elements['report-content']),
            }));
        """.replace("HEADER_IDS", json.dumps(header_ids))
        run = subprocess.run(
            [node, "-"], input=for_report + script + readback,
            capture_output=True, encoding="utf-8", check=False, timeout=15,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        displayed = json.loads(run.stdout)
        for text in ("还有 2 项待处理", "桌面客户端", restart, "工作台依赖", deploy):
            self.assertIn(text, displayed["header"])
        self.assertNotIn("本批已收尾", displayed["header"])
        self.assertNotIn(exclusion, displayed["header"])
        for text in ("已安装到磁盘", "磁盘已安装 1.1", restart, "已推送", "远端 main 已回读提交 1273abc", deploy):
            self.assertIn(text, displayed["table"])
        self.assertIn(f"排除依据 · {exclusion}", displayed["table"])


if __name__ == "__main__":
    unittest.main()
