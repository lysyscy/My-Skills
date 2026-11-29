"""Export, merge-import, diff, and archive BeaconLink (灯塔加速器) rules.

Uses only the Python standard library so the skill stays self-contained.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import uuid
from typing import Any

MATCH_ZH_TO_JSON = {
    "域名及子域名": "domain",
    "域名里包含": "keyword",
    "仅该域名": "exact",
    "IP": "ip",
}
MATCH_JSON_TO_ZH = {v: k for k, v in MATCH_ZH_TO_JSON.items()}

ACTION_ZH_TO_JSON = {
    "代理": "proxy",
    "直连": "direct",
    "拦截": "block",
}
ACTION_JSON_TO_ZH = {v: k for k, v in ACTION_ZH_TO_JSON.items()}

CLASH_MATCH_MAP = {
    "domain": "DOMAIN-SUFFIX",
    "keyword": "DOMAIN-KEYWORD",
    "exact": "DOMAIN",
    "ip": "IP-CIDR",
}
CLASH_ACTION_MAP = {
    "proxy": "PROXY",
    "direct": "DIRECT",
    "block": "REJECT",
}

CHAIN_PREFIX = "链式代理·"
CURRENT_NODE_LABEL = "当前节点"


def default_prefs_path() -> pathlib.Path:
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        return pathlib.Path(appdata) / "BeaconLink" / "BeaconLink" / "shared_preferences.json"
    return pathlib.Path.home() / "AppData" / "Roaming" / "BeaconLink" / "BeaconLink" / "shared_preferences.json"


def default_dengta_exe() -> pathlib.Path | None:
    candidates = [
        pathlib.Path(r"D:\software\BeaconLink\dengta.exe"),
        pathlib.Path(r"C:\Program Files\BeaconLink\dengta.exe"),
        pathlib.Path(r"C:\Program Files (x86)\BeaconLink\dengta.exe"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def load_prefs(path: pathlib.Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_prefs_atomic(path: pathlib.Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def extract_preset_maps(prefs: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """Return (id_to_name, name_to_id) for split.presets."""
    presets = json.loads(prefs.get("flutter.split.presets", "[]"))
    id_to_name: dict[str, str] = {}
    name_to_id: dict[str, str] = {}
    for item in presets:
        pid = item.get("id")
        name = item.get("name")
        if isinstance(pid, str) and isinstance(name, str):
            id_to_name[pid] = name
            name_to_id[name.lower()] = pid
            name_to_id[pid.lower()] = pid
    return id_to_name, name_to_id


def extract_exit_map(prefs: dict[str, Any]) -> dict[str, str]:
    """Return {exit_name: exit_id} without exposing credentials."""
    exits = json.loads(prefs.get("flutter.custom_exits", "[]"))
    result: dict[str, str] = {}
    for item in exits:
        name = item.get("name")
        eid = item.get("id")
        if isinstance(name, str) and isinstance(eid, str):
            result[name] = eid
    return result


def extract_node_map(prefs: dict[str, Any]) -> dict[str, int]:
    """Return {node_name: node_id} from ui_snapshot and existing split.rules."""
    nodes: dict[str, int] = {}
    raw_ui = prefs.get("flutter.ui_snapshot")
    if isinstance(raw_ui, str) and raw_ui:
        try:
            ui = json.loads(raw_ui)
            _collect_nodes(ui, nodes)
        except json.JSONDecodeError:
            pass
    for rule in json.loads(prefs.get("flutter.split.rules", "[]")):
        nid = rule.get("node")
        name = rule.get("node_name")
        if isinstance(nid, int) and nid > 0 and isinstance(name, str) and name not in nodes:
            nodes[name] = nid
    return nodes


def _collect_nodes(obj: Any, out: dict[str, int]) -> None:
    if isinstance(obj, list):
        for item in obj:
            _collect_nodes(item, out)
    elif isinstance(obj, dict):
        nid = obj.get("id")
        name = obj.get("name")
        if isinstance(nid, int) and isinstance(name, str) and ("region" in obj or "country" in obj or "pool_type" in obj or "host" in obj or "#" in name):
            out[name] = nid
        for val in obj.values():
            if isinstance(val, (dict, list)):
                _collect_nodes(val, out)


def format_target_label(node: int, node_name: str, exit_id: str | None) -> str:
    if exit_id:
        return f"{CHAIN_PREFIX}{node_name}"
    if node_name:
        return node_name
    return CURRENT_NODE_LABEL


def prefs_to_bundle(prefs: dict[str, Any]) -> dict[str, Any]:
    id_to_name, _ = extract_preset_maps(prefs)
    split_on = bool(prefs.get("flutter.split.on", True))
    services_raw: dict[str, Any] = json.loads(prefs.get("flutter.split.services", "{}"))
    services: list[tuple[str, str]] = []
    for sid, cfg in services_raw.items():
        display = id_to_name.get(sid, sid)
        label = format_target_label(cfg.get("node", 0), cfg.get("name", ""), cfg.get("exit"))
        services.append((display, label))

    split_rules_raw = json.loads(prefs.get("flutter.split.rules", "[]"))
    split_rules: list[tuple[str, str, str]] = []
    for r in split_rules_raw:
        match_zh = MATCH_JSON_TO_ZH.get(r.get("match", ""), r.get("match", ""))
        label = format_target_label(r.get("node", 0), r.get("node_name", ""), r.get("exit"))
        split_rules.append((match_zh, r.get("value", ""), label))

    user_rules_raw = json.loads(prefs.get("flutter.user_rules", "[]"))
    user_rules: list[tuple[str, str, str]] = []
    for r in user_rules_raw:
        match_zh = MATCH_JSON_TO_ZH.get(r.get("match", ""), r.get("match", ""))
        action_zh = ACTION_JSON_TO_ZH.get(r.get("action", ""), r.get("action", ""))
        user_rules.append((match_zh, r.get("value", ""), action_zh))

    return {
        "split_on": split_on,
        "services": services,
        "split_rules": split_rules,
        "user_rules": user_rules,
    }


def render_backup_text(bundle: dict[str, Any]) -> str:
    lines = [
        "【灯塔加速器规则备份】",
        f"流量分流：{'已开启' if bundle['split_on'] else '已关闭'}",
        "",
        "【服务分流】",
    ]
    for svc_name, target in bundle["services"]:
        lines.append(f"{svc_name} | {target}")

    lines.extend([
        "",
        "【流量分流：自定义域名】",
        "格式：匹配类型 | 内容 | 节点",
        "",
    ])
    for match_zh, value, target in bundle["split_rules"]:
        lines.append(f"{match_zh} | {value} | {target}")

    lines.extend([
        "",
        "【自定义规则】",
        "格式：匹配类型 | 内容 | 动作",
        "",
    ])
    for match_zh, value, action_zh in bundle["user_rules"]:
        lines.append(f"{match_zh} | {value} | {action_zh}")

    return "\n".join(lines) + "\n"


def parse_backup_text(text: str) -> dict[str, Any]:
    split_on: bool | None = None
    services: list[tuple[str, str]] = []
    split_rules: list[tuple[str, str, str]] = []
    user_rules: list[tuple[str, str, str]] = []

    section = "header"
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("【服务分流】"):
            section = "services"
            continue
        if line.startswith("【流量分流"):
            section = "split_rules"
            continue
        if line.startswith("【自定义规则】"):
            section = "user_rules"
            continue
        if line.startswith("【") or line.startswith("格式：") or line.startswith("代理模式"):
            continue
        if line.startswith("流量分流：") or line.startswith("流量分流:"):
            val = line.split("：", 1)[-1].split(":", 1)[-1].strip()
            split_on = val in ("已开启", "开启", "开", "true", "True", "1")
            continue

        parts = [p.strip() for p in line.split("|")]
        if section == "services" and len(parts) == 2:
            services.append((parts[0], parts[1]))
        elif section == "split_rules" and len(parts) == 3:
            split_rules.append((parts[0], parts[1], parts[2]))
        elif section == "user_rules" and len(parts) == 3:
            user_rules.append((parts[0], parts[1], parts[2]))

    return {
        "split_on": True if split_on is None else split_on,
        "services": services,
        "split_rules": split_rules,
        "user_rules": user_rules,
    }


def resolve_target(target_label: str, exit_map: dict[str, str], node_map: dict[str, int]) -> tuple[int, str, str | None]:
    if target_label.startswith(CHAIN_PREFIX):
        exit_name = target_label[len(CHAIN_PREFIX):].strip()
        if exit_name not in exit_map:
            raise ValueError(f"Unknown custom exit '{exit_name}'. Available exits: {sorted(exit_map)}")
        return 0, exit_name, exit_map[exit_name]

    if target_label in exit_map:
        return 0, target_label, exit_map[target_label]
    if target_label in node_map:
        return node_map[target_label], target_label, None
    raise ValueError(f"Unknown target node/exit '{target_label}'. Known exits: {sorted(exit_map)}")


def apply_bundle_to_prefs(
    prefs: dict[str, Any],
    bundle: dict[str, Any],
    *,
    replace: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    updated = dict(prefs)
    _, name_to_id = extract_preset_maps(prefs)
    exit_map = extract_exit_map(prefs)
    node_map = extract_node_map(prefs)

    updated["flutter.split.on"] = bool(bundle["split_on"])

    existing_services: dict[str, Any] = {} if replace else json.loads(prefs.get("flutter.split.services", "{}"))
    svc_changes = 0
    for svc_label, target_label in bundle["services"]:
        sid = name_to_id.get(svc_label.lower(), svc_label.lower())
        if target_label == CURRENT_NODE_LABEL:
            if replace and sid in existing_services:
                existing_services.pop(sid, None)
                svc_changes += 1
            continue
        node_id, target_name, exit_id = resolve_target(target_label, exit_map, node_map)
        entry: dict[str, Any] = {"node": node_id, "name": target_name}
        if exit_id:
            entry["exit"] = exit_id
        if existing_services.get(sid) != entry:
            existing_services[sid] = entry
            svc_changes += 1

    old_split = json.loads(prefs.get("flutter.split.rules", "[]"))
    old_split_ids = {(r["match"], r["value"].lower()): r["id"] for r in old_split}
    merged_split: list[dict[str, Any]] = [] if replace else list(old_split)
    split_index = {(r["match"], r["value"].lower()): i for i, r in enumerate(merged_split)}

    split_added = 0
    split_updated = 0
    for match_zh, value, target_label in bundle["split_rules"]:
        match_key = MATCH_ZH_TO_JSON.get(match_zh)
        if not match_key:
            raise ValueError(f"Unsupported split rule match type: {match_zh}")
        node_id, target_name, exit_id = resolve_target(target_label, exit_map, node_map)
        key = (match_key, value.lower())
        entry = {
            "id": old_split_ids.get(key, uuid.uuid4().hex[:8]),
            "match": match_key,
            "value": value,
            "node": node_id,
            "node_name": target_name,
        }
        if exit_id:
            entry["exit"] = exit_id
        if key in split_index:
            idx = split_index[key]
            if merged_split[idx] != entry:
                merged_split[idx] = entry
                split_updated += 1
        else:
            split_index[key] = len(merged_split)
            merged_split.append(entry)
            split_added += 1

    old_user = json.loads(prefs.get("flutter.user_rules", "[]"))
    old_user_ids = {(r["match"], r["value"].lower()): r["id"] for r in old_user}
    merged_user: list[dict[str, Any]] = [] if replace else list(old_user)
    user_index = {(r["match"], r["value"].lower()): i for i, r in enumerate(merged_user)}

    user_added = 0
    user_updated = 0
    for match_zh, value, action_zh in bundle["user_rules"]:
        match_key = MATCH_ZH_TO_JSON.get(match_zh)
        action_key = ACTION_ZH_TO_JSON.get(action_zh)
        if not match_key:
            raise ValueError(f"Unsupported user rule match type: {match_zh}")
        if not action_key:
            raise ValueError(f"Unsupported user rule action: {action_zh}")
        key = (match_key, value.lower())
        entry = {
            "id": old_user_ids.get(key, uuid.uuid4().hex[:8]),
            "match": match_key,
            "value": value,
            "action": action_key,
        }
        if key in user_index:
            idx = user_index[key]
            if merged_user[idx] != entry:
                merged_user[idx] = entry
                user_updated += 1
        else:
            user_index[key] = len(merged_user)
            merged_user.append(entry)
            user_added += 1

    updated["flutter.split.services"] = json.dumps(existing_services, ensure_ascii=False, separators=(",", ":"))
    updated["flutter.split.rules"] = json.dumps(merged_split, ensure_ascii=False, separators=(",", ":"))
    updated["flutter.user_rules"] = json.dumps(merged_user, ensure_ascii=False, separators=(",", ":"))

    summary = {
        "mode": "replace" if replace else "merge",
        "services_total": len(existing_services),
        "services_changed": svc_changes,
        "split_total": len(merged_split),
        "split_added": split_added,
        "split_updated": split_updated,
        "user_total": len(merged_user),
        "user_added": user_added,
        "user_updated": user_updated,
    }
    return updated, summary


def compute_diff(baseline: dict[str, Any], current: dict[str, Any]) -> str:
    base_svc = {k: v for k, v in baseline["services"] if v != CURRENT_NODE_LABEL}
    curr_svc = {k: v for k, v in current["services"] if v != CURRENT_NODE_LABEL}

    svc_lines: list[str] = []
    for k in sorted(set(base_svc) | set(curr_svc)):
        bv = base_svc.get(k, CURRENT_NODE_LABEL)
        cv = curr_svc.get(k, CURRENT_NODE_LABEL)
        if bv != cv:
            svc_lines.append(f"- {k}: {bv} -> {cv}")

    base_split = {(m, v.lower()): (m, v, t) for m, v, t in baseline["split_rules"]}
    curr_split = {(m, v.lower()): (m, v, t) for m, v, t in current["split_rules"]}
    split_add = [curr_split[k] for k in curr_split if k not in base_split]
    split_del = [base_split[k] for k in base_split if k not in curr_split]
    split_chg = [
        (base_split[k], curr_split[k])
        for k in curr_split
        if k in base_split and base_split[k][2] != curr_split[k][2]
    ]

    base_user = {(m, v.lower()): (m, v, a) for m, v, a in baseline["user_rules"]}
    curr_user = {(m, v.lower()): (m, v, a) for m, v, a in current["user_rules"]}
    user_add = [curr_user[k] for k in curr_user if k not in base_user]
    user_del = [base_user[k] for k in base_user if k not in curr_user]
    user_chg = [
        (base_user[k], curr_user[k])
        for k in curr_user
        if k in base_user and base_user[k][2] != curr_user[k][2]
    ]

    out = ["【增量同步清单（目标端需执行的变更）】", ""]
    out.append("## 1. 服务分流变更")
    out.extend(svc_lines or ["（无变更）"])

    out.extend(["", "## 2. 流量分流变更（给手机端逐条增量操作）"])
    if not (split_add or split_del or split_chg):
        out.append("（无变更）")
    else:
        for m, v, t in split_add:
            out.append(f"+ 新增 | {m} | {v} | {t}")
        for (_, v, old_t), (m, _, new_t) in split_chg:
            out.append(f"~ 修改 | {m} | {v} | {old_t} -> {new_t}")
        for m, v, t in split_del:
            out.append(f"- 删除 | {m} | {v} | {t}")

    out.extend(["", "## 3. 自定义规则变更"])
    if not (user_add or user_del or user_chg):
        out.append("（无变更）")
    else:
        for m, v, a in user_add:
            out.append(f"+ 新增 | {m} | {v} | {a}")
        for (_, v, old_a), (m, _, new_a) in user_chg:
            out.append(f"~ 修改 | {m} | {v} | {old_a} -> {new_a}")
        for m, v, a in user_del:
            out.append(f"- 删除 | {m} | {v} | {a}")

    clash_lines: list[str] = []
    for m, v, a in user_add + [new for _, new in user_chg]:
        mk = MATCH_ZH_TO_JSON.get(m, m)
        ak = ACTION_ZH_TO_JSON.get(a, a)
        clash_m = CLASH_MATCH_MAP.get(mk)
        clash_a = CLASH_ACTION_MAP.get(ak)
        if clash_m and clash_a:
            clash_lines.append(f"{clash_m},{v},{clash_a}")
    if clash_lines:
        out.extend(["", "## 4. 自定义规则批量导入文本（可直接粘贴进灯塔批量导入）", "```text"])
        out.extend(clash_lines)
        out.append("```")

    return "\n".join(out) + "\n"


def render_presets_markdown(prefs: dict[str, Any], *, all_presets: bool = False) -> str:
    presets = json.loads(prefs.get("flutter.split.presets", "[]"))
    active_services = json.loads(prefs.get("flutter.split.services", "{}"))
    lines = [
        "# 灯塔加速器内置服务分流预设备份",
        "",
        "记录灯塔内置服务分流域名列表，方便日后更换机场或客户端时直接迁移。",
        "",
    ]
    for item in presets:
        pid = item.get("id")
        if not all_presets and pid not in active_services:
            continue
        target = active_services.get(pid, {}).get("name", CURRENT_NODE_LABEL)
        domains = item.get("domains", [])
        lines.append(f"## {item.get('name', pid)} (`{pid}`) → {target}（共 {len(domains)} 条）")
        lines.append("")
        lines.append("```text")
        lines.extend(domains)
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def stop_dengta() -> None:
    if sys.platform != "win32":
        return
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", "Stop-Process -Name dengta -Force -ErrorAction SilentlyContinue"],
        check=False,
    )
    time.sleep(1.5)


def start_dengta(exe_path: pathlib.Path | None) -> None:
    if sys.platform != "win32" or exe_path is None or not exe_path.exists():
        return
    detached = getattr(subprocess, "DETACHED_PROCESS", 0)
    new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(exe_path)], creationflags=detached | new_group)


def cmd_export(args: argparse.Namespace) -> int:
    prefs = load_prefs(pathlib.Path(args.prefs))
    text = render_backup_text(prefs_to_bundle(prefs))
    if args.out:
        pathlib.Path(args.out).write_text(text, encoding="utf-8")
    if args.save_snapshot:
        snap = pathlib.Path(args.save_snapshot)
        snap.parent.mkdir(parents=True, exist_ok=True)
        snap.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 0


def default_bundled_rules_path() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parents[1] / "references" / "rules.txt"


def cmd_import(args: argparse.Namespace) -> int:
    prefs_path = pathlib.Path(args.prefs)
    if args.input == "-":
        raw_text = sys.stdin.read()
    elif args.input:
        raw_text = pathlib.Path(args.input).read_text(encoding="utf-8")
    else:
        bundled = default_bundled_rules_path()
        raw_text = bundled.read_text(encoding="utf-8") if bundled.exists() else sys.stdin.read()
    bundle = parse_backup_text(raw_text)

    if args.dry_run:
        prefs = load_prefs(prefs_path)
        _, summary = apply_bundle_to_prefs(prefs, bundle, replace=args.replace)
        print(json.dumps({"dry_run": True, **summary}, ensure_ascii=False, indent=2))
        return 0

    if args.backup:
        backup_path = pathlib.Path(args.backup)
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(prefs_path, backup_path)

    if not args.no_restart:
        stop_dengta()

    prefs = load_prefs(prefs_path)
    updated, summary = apply_bundle_to_prefs(prefs, bundle, replace=args.replace)
    save_prefs_atomic(prefs_path, updated)

    if not args.no_restart:
        exe = pathlib.Path(args.exe) if args.exe else default_dengta_exe()
        start_dengta(exe)
        time.sleep(2.5)

    reloaded = load_prefs(prefs_path)
    verified = {
        "split_rules_on_disk": len(json.loads(reloaded.get("flutter.split.rules", "[]"))),
        "user_rules_on_disk": len(json.loads(reloaded.get("flutter.user_rules", "[]"))),
        "split_services_on_disk": len(json.loads(reloaded.get("flutter.split.services", "{}"))),
    }
    print(json.dumps({"dry_run": False, **summary, **verified}, ensure_ascii=False, indent=2))
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    baseline = parse_backup_text(pathlib.Path(args.baseline).read_text(encoding="utf-8"))
    if args.target:
        current = parse_backup_text(pathlib.Path(args.target).read_text(encoding="utf-8"))
    else:
        current = prefs_to_bundle(load_prefs(pathlib.Path(args.prefs)))
    sys.stdout.write(compute_diff(baseline, current))
    return 0


def cmd_export_presets(args: argparse.Namespace) -> int:
    prefs = load_prefs(pathlib.Path(args.prefs))
    md = render_presets_markdown(prefs, all_presets=args.all)
    if args.out:
        out_path = pathlib.Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
    sys.stdout.write(md)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="BeaconLink (灯塔加速器) rules sync tool")
    parser.add_argument("--prefs", default=str(default_prefs_path()), help="Path to shared_preferences.json")
    sub = parser.add_subparsers(dest="command", required=True)

    p_exp = sub.add_parser("export", help="Export rules in 【灯塔加速器规则备份】 format")
    p_exp.add_argument("--out", help="Optional output file path")
    p_exp.add_argument("--save-snapshot", help="Optional snapshot file path for future diffs")
    p_exp.set_defaults(func=cmd_export)

    p_imp = sub.add_parser("import", help="Merge or replace rules from 【灯塔加速器规则备份】 text")
    p_imp.add_argument("--input", help="Input backup text file (reads stdin if omitted)")
    p_imp.add_argument("--replace", action="store_true", help="Replace existing rules instead of merging")
    p_imp.add_argument("--dry-run", action="store_true", help="Preview changes without modifying files")
    p_imp.add_argument("--backup", help="Optional backup path for original shared_preferences.json")
    p_imp.add_argument("--no-restart", action="store_true", help="Skip stopping/restarting dengta.exe")
    p_imp.add_argument("--exe", help="Optional path to dengta.exe")
    p_imp.set_defaults(func=cmd_import)

    p_diff = sub.add_parser("diff", help="Compute incremental diff from a baseline backup")
    p_diff.add_argument("--baseline", required=True, help="Baseline backup text file (e.g. phone backup)")
    p_diff.add_argument("--target", help="Target backup text file (defaults to local shared_preferences.json)")
    p_diff.set_defaults(func=cmd_diff)

    p_pre = sub.add_parser("export-presets", help="Export built-in split.presets domains to Markdown")
    p_pre.add_argument("--all", action="store_true", help="Export all presets, not just active services")
    p_pre.add_argument("--out", help="Optional output Markdown path")
    p_pre.set_defaults(func=cmd_export_presets)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
