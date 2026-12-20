<!-- 模板：落地时替换全部 <...> 为真实值，删去不适用段落、未采用栈行与本注释，不留占位符 -->
# <项目名>

<用一句话说明项目用途、核心模块和边界。> 接手先核对当前请求、阶段、范围、分支、暂存区与本地改动。

## 工作流边界

- 阶段：`<择一：Day-0 | Baseline | Mature>`
- 范围：`<择一：Repo-Scoped | Package-Scoped>`
- 路径：`<择一：维护/低侵入模式 | 全权主导模式>`
- 工作目录：`<真实工作目录路径>`
- 维护/低侵入模式约束（仅该模式保留）：只查增量、冻结旧债；修改老逻辑前先补 1–3 个表征测试，不顺手重构无关文件。
- 退役清理：退役的文档与脚本随替代变更原子删除（历史留 Git），不在现行目录保留快照或归档副本。

## 按需查阅

- `<仅保留项目实际存在的文档路径，不存在则删除本节>`

## 从声明工作目录验证

- 保留项目实际采用的命令，删除未采用的技术栈行，优先复用现有原生 runner。
- Python：`uv run --locked ruff check .`、`uv run --locked ty check`；测试 `pytest -x -q --tb=short`（或 `python -m unittest -f`）。
- TypeScript/Node：`pnpm exec oxlint .`、`pnpm run typecheck`；测试 `vitest run --bail=1 --reporter=dot`（或 `node --test`）。
- Go：`go test -failfast ./...`。
- Docs-Ops：`<沿用项目已有链接或文档检查命令>`。
- 暂存检查：`prek run --files <实际改动路径>`（仅在启用 prek 时保留）。

## 临时工作区（启用 `.scratch/` 时保留）

临时探索放 `.scratch/`（已在 `<.gitignore 或 .git/info/exclude>` 忽略；语言和格式扫描排除它，凭据与密钥扫描仍覆盖它；闲置超 14 天由 workstation 自动移入 `D:\_quarantine` 保留 14 天后清除）。收尾先把已证实结论提纯 3–5 行进 `DECISIONS.md` 或 1 行进本文件，再清空 `.scratch/`。

## 授权边界

保护其他任务改动和原始数据；凭据与会话留在仓外。提交、推送、部署、重启、外部写入与真实数据变更分别核对授权。
