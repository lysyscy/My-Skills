---
name: 灯塔规则同步
description: Export, merge-import, diff, and archive BeaconLink (灯塔加速器) rules across Windows and Android.
disable-model-invocation: true
---

Sync BeaconLink (灯塔加速器) `split.services`, `split.rules`, and `user_rules` through the bundled canonical rule baseline [rules.txt](references/rules.txt) (with built-in service presets archived in [builtin-presets.md](references/builtin-presets.md)). All automation runs via [sync_rules.py](scripts/sync_rules.py) using Python standard library only.

## Branch selection

Pick the branch matching the user's request:

1. **Export from Windows** → run `python scripts/sync_rules.py export` (pass `--out references/rules.txt` to refresh the bundled baseline) and return the text block verbatim.
2. **Import / deploy into Windows** → preview first, then apply with process stop/restart. When the user omits a custom text block, default to the bundled [rules.txt](references/rules.txt).
3. **Sync to mobile (Android wireless-debugging Shizuku / dsh-go)** → when a mobile agent handles syncing, hand over the full target rule list (`references/rules.txt` plus the Clash-style `user_rules` bulk block) directly instead of guessing phone state; run `diff` only when the user supplies a phone backup text or saved snapshot. Read [format-and-mobile.md](references/format-and-mobile.md) for mobile entry constraints and smart-mode rule boundaries.
4. **Archive built-in presets** → run `python scripts/sync_rules.py export-presets --out references/builtin-presets.md` to refresh [builtin-presets.md](references/builtin-presets.md).

## Windows import procedure

1. Save the user's `【灯塔加速器规则备份】` text to a temporary file or pipe via stdin, then preview changes:
   ```bash
   python scripts/sync_rules.py import --input <backup.txt> --dry-run
   ```
   Verify every target node name and custom exit name resolves against the local `shared_preferences.json`. If a custom exit name is missing locally, stop and ask the user to create that exit in BeaconLink first instead of writing a broken `exit` ID.
2. Apply the update directly without creating any backup of `shared_preferences.json` (use `--replace` to overwrite with the target list instead of merging):
   ```bash
   python scripts/sync_rules.py import --input <backup.txt>
   ```
   The script stops `dengta.exe` before writing, updates only rule keys (`flutter.split.on`, `flutter.split.services`, `flutter.split.rules`, `flutter.user_rules`), leaves login state, `native_device_id`, `ui_snapshot`, `custom_exits`, and proxy mode untouched, writes atomically, and relaunches `dengta.exe`.
3. Verify the post-relaunch rule counts reported by the script match the expected counts.
4. Remind the user to toggle **断开 → 重连** (or flip the 「流量分流」 switch once) in the BeaconLink window so the background `NekoCore` daemon recompiles `userrules/*.json`.

## Completion criteria

- **Export**: exact `【灯塔加速器规则备份】` block produced with no credentials (`custom_exits` passwords never printed).
- **Windows import**: no backup file created, all targets resolved, post-relaunch `shared_preferences.json` counts verified, and the reconnect reminder stated.
- **Mobile sync**: full target list (plus Clash-style `user_rules` bulk block) provided directly when syncing via mobile agent; or net additions/deletions/target changes only when `diff` was run against a user-supplied phone backup.
