---
name: setup-solo-workflow
description: 为个人项目建立或补齐轻量开发工作流。先检测现状，再按阶段、范围、技术栈和接管程度选择最小配置。
disable-model-invocation: true
---

# 接入个人开发工作流

目标是以可回滚、可复跑的最小改动建立真实入口。先从仓根读取工作树、暂存区、`AGENTS.md`、README、包清单、锁文件、CI、钩子和现有测试命令。只合并缺项，保留本地适配和其他任务改动，复用已有等效检查。只读请求只输出发现与建议，不写入文件。全局安装、替换已有 Git 钩子、修改宿主或 `workstation/`、提交和推送分别需要单独授权。

## 阶段、范围与路径

非致命治理项均提供推荐默认与可选档位，不做一刀切。

- **Day-0**（空或早期目录）：默认只写包含真实项目事实的精简 `AGENTS.md`，不生成静态检查、`.pre-commit-config.yaml`、占位测试、虚构 `docs/` 链接、`.gitattributes` 或强制 `.scratch/`，并写明代码、清单或测试出现后的重跑升级条件。用户明确要求首日行尾、凭据或临时区治理时，可按需加入对应基础配置。
- **Baseline**：已能开发和测试，补齐忽略、提交前检查和清晰验证入口。
- **Mature**：已有稳定 CI、类型检查和发布约定，只补缺口，不重排现行流程。
- **Repo-Scoped**：规则服务整个仓库，配置放仓根。
- **Package-Scoped**（如 `workstation/tools/pstack-models`）：复用 monorepo 根仓的 `AGENTS.md`、`.gitattributes`、`.pre-commit-config.yaml` 和根 `.scratch/` 治理。禁止复制根级治理段、根级配置或在根仓已管理临时区时新建包级 `.scratch/`。只写精简包级 `AGENTS.md` 声明工作目录、真实命令和根入口指针，并仅在缺失且实际使用时补充包级工具配置。
- 半路项目默认 **维护/低侵入模式**（冻结历史旧债、只查增量，改老逻辑前先补 1–3 个表征测试，不顺手重构无关文件）；仅在用户完全负责且明确要求一次性全仓收敛时选用 **全权主导模式**。

## 栈与适配

始终先落 **Base**（根入口、工作目录、分支与授权边界、最小 Smoke Testing，按阶段启用 `.scratch/` 忽略与基础检查），再叠加实际采用的 Stack Pack。单仓或单包可组合多个栈（如 Go + TypeScript/Node/SolidJS，或 `backend/` Python + `apps/frontend/` TypeScript）。模板默认从仓根执行，多子目录或多包项目必须同步调整工作目录、`--project`/`--dir`、`files` 正则和 CI 命令，并删除未采用的钩子。优先复用项目现有原生测试命令，不强制安装未使用的 `oxlint`、`vitest`，也不盲目迁移 Biome 或强制上 `Taskfile.yml`。未知技术栈降级为 **Base + Local Hook Adapter**，把项目现有 build/test/lint 命令接成 `repo: local` hooks。

- **Python**：`uv run --locked ruff check .` 与 `uv run --locked ty check`；补齐缺失开发依赖可用 `uv add --dev ruff ty` 并按最低 Python 版本调整规则。维护/低侵入模式棘轮：Ruff 用 `uv run --locked ruff check --add-noqa`，ty 用 `uv run --locked ty check --exclude "legacy/**"` 或 `uv run --locked ty check --baseline ty-baseline.json --update-baseline`。
- **TypeScript/Node**：全量默认 hook 为 `entry: pnpm exec oxlint .` + `pass_filenames: false`（由 `.oxlintrc.json` 的 `ignorePatterns` 排除 `.scratch/`），类型检查复用 `pnpm run typecheck` 或等效脚本；补齐开发依赖可用 `pnpm add -D oxlint oxlint-tsgolint`。维护/低侵入模式将 hook 改为 `entry: pnpm exec oxlint` 并省略 `pass_filenames: false`（或按需运行 `pnpm exec oxlint src/app.ts`），若遗留类型债阻塞单文件检查则关闭 `typeAware`。核对 `tsconfig`，非 React 项目移除 `.oxlintrc.json` 中的 `react`、`jsx-a11y` 插件和规则。
- **Go**：默认 `go test -failfast ./...`，格式与静态检查复用项目已有入口。维护/低侵入模式增量棘轮明确使用 `golangci-lint`（`.golangci.yml` 开启 `issues.new: true`）；标准 `go test`/`go vet` 无 `issues.new` 选项。
- **Docs-Ops**：在仓库已有测试或 CI 入口中校验全仓相对链接可达、活跃入口到文档/脚本的可达性，以及禁止本机绝对路径链接；以 `.gitignore` 和 `git ls-files` 作为目录真源，不靠手工目录清单或归档快照维护，也不凭空引入发布系统。
- **测试命令背压**：默认采用遇错即停与紧凑输出形态（`pytest -x -q --tb=short`、`python -m unittest -f`、`vitest run --bail=1 --reporter=dot`、`node --test`、`go test -failfast ./...`）。以上为各 runner 默认形态，已有原生测试入口按对应工具的 fail-fast 参数适配。

## 文件与治理

用 [项目入口模板](templates/AGENTS.example.md) 合并根目录或目标包 `AGENTS.md`，落地时将全部 `<...>` 占位符替换为真实路径与可执行命令，删去不适用段落、HTML 注释、不存在的文档链接与未采用技术栈行，不留占位符，控制在 60 行内。按需合并 [Git 属性模板](templates/gitattributes.example)（保留二进制、生成文件与特殊编码约定，避免整仓重写）、[提交检查模板](templates/pre-commit-config.example.yaml)、[Python 配置](templates/ruff-pyproject.example.toml) 和 [Oxlint 配置](templates/oxlintrc.example.json)，只采用已安装且实际使用的工具。

所有项目统一使用仓根 `.scratch/` 作为唯一本地临时工作区。不默认生成 `CLAUDE.md`，保持单一 `AGENTS.md`。启用 `.scratch/` 时将 `/.scratch/` 写入 `.gitignore` 或 `.git/info/exclude`，语言和格式扫描排除 `.scratch/`、构建输出与缓存，凭据文件与密钥内容检查（`block-env`、`betterleaks`）不得排除 `.scratch/`。日常探索结论先提纯 3–5 行进 `DECISIONS.md` 或 1 行进 `AGENTS.md`，再清空 `.scratch/`；Repo-Scoped 项目启用 `.scratch/` 并获用户确认后，默认同步登记到 `D:/dev/tooling/workstation/components/artifact-cleanup/config.json` 的 `scratch_dirs`（`stale_days: 14`，超 14 天闲置自动移入 `D:\_quarantine` 保留 14 天后清除）。

保持幂等：只合并缺项、保护本地适配与他任务改动、复用已有等效检查，二次重跑应零差异；当重跑触发条件出现时再安全增量升档。

## 验证与 Readiness Check

运行最小真实 Smoke Testing（至少覆盖入口可读、依赖可解析与一条核心测试或文档检查），记录命令、工作目录与结果。

采用 `.pre-commit-config.yaml` 时复用已有 `prek`（uv 管理项目可 `uv add --dev prek`，以下命令加 `uv run --locked` 前缀）：

1. 执行 `prek validate-config .pre-commit-config.yaml`。
2. 先检查 `git config --get core.hooksPath` 与已有钩子，获授权后再执行 `prek install`。
3. 在隔离 Git 副本实测空 `.env.local` 与 `.scratch/.env` 被 `block-env` 拦截、`.env.example` 放行，`.scratch/` 中的合成密钥被 `betterleaks` 拦截；离线或未安装时如实标未执行。
4. 按实际技术栈运行静态检查与快速测试；采用完整 hooks 时在干净隔离副本检查 `prek run --all-files` 的自动修复差异。

完成前输出透明的中文 **Readiness Check 接入回执**：

- **接入结果**：阶段、范围、路径。
- **项目事实**：检测到了什么、依据是什么、哪些项因无事实依据未安装。
- **已落盘**：每项写清防什么坑、已用什么活体测试或回读确认生效、想进一步了解看哪里。
- **已验证**：逐项写清通过、失败及原因、未执行及原因（未执行不得算通过）。
- **未启用及升档条件**：说明当前未启用的护栏与未来升档触发条件。
- **等待用户授权项**（如有）：如全局安装、替换既有 Git 钩子、登记 `workstation/`。
- **下次重跑触发条件**：新增 `pyproject.toml`/`package.json`/`go.mod`、新增锁文件、新增 monorepo 子包、测试或 CI 命令变化、Day-0 项目启用 `.scratch/`、或命中下方任一 `workstation/` 登记条件。

`workstation/` 登记须先在回执中列出登记项与依据，获用户确认后再修改 `workstation/`，不复制依赖清单：

- `scratch_dirs`（默认联动，过期自动隔离）：Repo-Scoped 项目启用仓根 `.scratch/` 并获用户确认后，默认同步登记到 `D:/dev/tooling/workstation/components/artifact-cleanup/config.json` 的 `scratch_dirs`（`stale_days: 14`，超 14 天闲置移入 `D:\_quarantine` 保留 14 天后清除）。复用根仓 `.scratch/` 的 `Package-Scoped` 子包不重复登记；未启用 `.scratch/` 的 Day-0 项目暂不登记，待启用后再登。
- `watched_repos`（可选，Code Guard）：同时满足“长期维护的独立仓（Repo-Scoped）+ 含真实业务代码或关键本机配置 + 已启用静态检查或防漂移校验”时建议登记；实验仓与单包子目录默认不登。
- `ops/software-updates/inventory.json`（可选）：仅当项目属于长期使用的个人自建应用/工具，或需例行跟踪直接依赖更新时建议登记。
- `offdisk-backup`（可选）：仅当项目包含无法仅靠 Git 远端重建的本地业务数据、非仓内配置或关键工作区时建议登记。

最后回读目标项目入口、合并后的配置与 `git status` / `git diff`，只报告真实运行结果与未验证范围。
