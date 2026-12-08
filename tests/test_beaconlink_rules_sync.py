from __future__ import annotations

import importlib.util
import json
import pathlib
import tempfile
import unittest

SCRIPT_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "skills"
    / "beaconlink-rules-sync"
    / "scripts"
    / "sync_rules.py"
)


def load_module():
    spec = importlib.util.spec_from_file_location("beaconlink_sync_rules", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_sample_prefs() -> dict:
    return {
        "flutter.is_logged_in": True,
        "flutter.native_device_id": "DEVICE-123",
        "flutter.split.on": True,
        "flutter.custom_exits": json.dumps(
            [{"id": "exit9999", "name": "美国家宽2", "link": "socks5://secret:pass@1.2.3.4:1080"}],
            ensure_ascii=False,
        ),
        "flutter.ui_snapshot": json.dumps(
            {
                "data": {
                    "nodes": {
                        "nodes": [
                            {"id": 1369, "name": "台北#3", "region": "TW"},
                            {"id": 1367, "name": "悉尼#1", "region": "AU"},
                        ]
                    }
                }
            },
            ensure_ascii=False,
        ),
        "flutter.split.presets": json.dumps(
            [
                {"id": "chatgpt", "name": "ChatGPT", "domains": ["domain:openai.com", "domain:chatgpt.com"]},
                {"id": "gemini", "name": "Gemini", "domains": ["domain:gemini.google.com", "domain:antigravity.google"]},
            ],
            ensure_ascii=False,
        ),
        "flutter.split.services": json.dumps(
            {"chatgpt": {"node": 0, "name": "美国家宽2", "exit": "exit9999"}},
            ensure_ascii=False,
        ),
        "flutter.split.rules": json.dumps(
            [{"id": "aaaa1111", "match": "domain", "value": "google.com", "node": 0, "node_name": "美国家宽2", "exit": "exit9999"}],
            ensure_ascii=False,
        ),
        "flutter.user_rules": json.dumps(
            [{"id": "bbbb2222", "match": "ip", "value": "123.7.182.39/32", "action": "direct"}],
            ensure_ascii=False,
        ),
    }


SAMPLE_BACKUP = """【灯塔加速器规则备份】
代理模式：进程模式
流量分流：已开启

【服务分流】
ChatGPT | 链式代理·美国家宽2
Gemini | 链式代理·美国家宽2

【流量分流：自定义域名】
格式：匹配类型 | 内容 | 节点

域名里包含 | grok | 链式代理·美国家宽2
域名里包含 | binance | 台北#3
域名及子域名 | bybit.com | 悉尼#1

【自定义规则】
格式：匹配类型 | 内容 | 动作

域名里包含 | grok | 代理
IP | 123.7.182.39/32 | 直连
"""


class BeaconLinkRulesSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_module()

    def test_export_hides_credentials_and_formats_sections(self) -> None:
        prefs = make_sample_prefs()
        text = self.mod.render_backup_text(self.mod.prefs_to_bundle(prefs))
        self.assertIn("【灯塔加速器规则备份】", text)
        self.assertIn("ChatGPT | 链式代理·美国家宽2", text)
        self.assertIn("域名及子域名 | google.com | 链式代理·美国家宽2", text)
        self.assertIn("IP | 123.7.182.39/32 | 直连", text)
        self.assertNotIn("secret:pass", text)

    def test_merge_import_preserves_device_state_and_maps_targets(self) -> None:
        prefs = make_sample_prefs()
        bundle = self.mod.parse_backup_text(SAMPLE_BACKUP)
        updated, summary = self.mod.apply_bundle_to_prefs(prefs, bundle, replace=False)

        self.assertEqual(updated["flutter.native_device_id"], "DEVICE-123")
        self.assertEqual(updated["flutter.is_logged_in"], True)
        self.assertEqual(summary["split_total"], 4)
        self.assertEqual(summary["split_added"], 3)
        self.assertEqual(summary["user_total"], 2)
        self.assertEqual(summary["user_added"], 1)

        split_rules = json.loads(updated["flutter.split.rules"])
        by_val = {r["value"]: r for r in split_rules}
        self.assertEqual(by_val["google.com"]["id"], "aaaa1111")
        self.assertEqual(by_val["grok"]["exit"], "exit9999")
        self.assertEqual(by_val["binance"]["node"], 1369)
        self.assertNotIn("exit", by_val["binance"])
        self.assertEqual(by_val["bybit.com"]["node"], 1367)

    def test_diff_outputs_incremental_and_clash_bulk_block(self) -> None:
        prefs = make_sample_prefs()
        baseline = self.mod.prefs_to_bundle(prefs)
        target = self.mod.parse_backup_text(SAMPLE_BACKUP)
        diff_text = self.mod.compute_diff(baseline, target)
        self.assertIn("Gemini: 当前节点 -> 链式代理·美国家宽2", diff_text)
        self.assertIn("+ 新增 | 域名里包含 | grok | 链式代理·美国家宽2", diff_text)
        self.assertIn("- 删除 | 域名及子域名 | google.com | 链式代理·美国家宽2", diff_text)
        self.assertIn("DOMAIN-KEYWORD,grok,PROXY", diff_text)

    def test_cli_import_no_restart_atomic_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            prefs_file = tmp_path / "shared_preferences.json"
            prefs_file.write_text(json.dumps(make_sample_prefs(), ensure_ascii=False), encoding="utf-8")
            backup_txt = tmp_path / "phone.txt"
            backup_txt.write_text(SAMPLE_BACKUP, encoding="utf-8")

            rc = self.mod.main([
                "--prefs", str(prefs_file),
                "import",
                "--input", str(backup_txt),
                "--no-restart",
            ])
            self.assertEqual(rc, 0)
            reloaded = json.loads(prefs_file.read_text(encoding="utf-8"))
            self.assertEqual(len(json.loads(reloaded["flutter.split.rules"])), 4)
            self.assertEqual(len(json.loads(reloaded["flutter.user_rules"])), 2)

    def test_parse_ignores_comment_lines_and_supports_ip_split_rules(self) -> None:
        text = """【灯塔加速器规则备份】
# 顶部分组注释
流量分流：已开启

【服务分流】
# 灯塔自带服务
ChatGPT | 链式代理·美国家宽2

【流量分流：自定义域名】
格式：匹配类型 | 内容 | 节点
# Meta IP 段
IP | 31.13.24.0/21 | 链式代理·美国家宽2
域名及子域名 | meta.com | 链式代理·美国家宽2

【自定义规则】
格式：匹配类型 | 内容 | 动作
# 仅保留直连例外
IP | 123.7.182.39/32 | 直连
"""
        bundle = self.mod.parse_backup_text(text)
        self.assertEqual(bundle["services"], [("ChatGPT", "链式代理·美国家宽2")])
        self.assertEqual(
            bundle["split_rules"],
            [
                ("IP", "31.13.24.0/21", "链式代理·美国家宽2"),
                ("域名及子域名", "meta.com", "链式代理·美国家宽2"),
            ],
        )
        self.assertEqual(bundle["user_rules"], [("IP", "123.7.182.39/32", "直连")])

        prefs = make_sample_prefs()
        updated, summary = self.mod.apply_bundle_to_prefs(prefs, bundle, replace=True)
        self.assertEqual(summary["split_total"], 2)
        self.assertEqual(summary["user_total"], 1)
        split_rules = json.loads(updated["flutter.split.rules"])
        self.assertEqual(split_rules[0]["match"], "ip")
        self.assertEqual(split_rules[0]["value"], "31.13.24.0/21")
        self.assertEqual(split_rules[0]["exit"], "exit9999")


if __name__ == "__main__":
    unittest.main()
