# 本地 Markdown 票库

需长期跟踪的本地规格与实施票放入受 Git 跟踪的 `docs/issues/`（一票一文件 `<NN>-<slug>.md`，从 `01` 编号）或使用 GitHub Issues / `docs/status.md`；仅当次活跃任务的短期草稿可在 `.scratch/<effort>/` 暂存。注意 `.scratch/` 顶层条目闲置超过 14 天会自动移入 `D:\_quarantine`（保留 14 天后清除），不应作为长期票库。

查票使用明确路径或票号。`Blocked by:` 记录前置票的编号或名称；前置票完成后才能接手。实施票在 `Status:` 记录状态，沿用本地分诊值 `needs-triage`、`needs-info`、`ready-for-agent`、`ready-for-human` 和 `wontfix`。分类写在 `Category:`（`bug` 或 `enhancement`）。评论和处理原因追加到 `## Comments`。`wontfix` 保留票文件和原因。

GitHub Issues 和 PR 沿各自入口管理。
