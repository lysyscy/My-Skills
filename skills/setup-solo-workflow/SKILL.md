---
name: setup-solo-workflow
description: 为个人新项目建立 AGENTS.md 与提交前检查，或按明确范围补齐现有项目的开发工具配置。日常开发沿项目现行规则执行。
disable-model-invocation: true
---

# 接入个人开发工作流

## 先确认项目边界

1. 从仓根检查工作树、暂存区、已有指令、CI、钩子、包清单和锁文件。确定各语言的工作目录与现有验证命令。
2. 只合并缺项，保留本地适配和其他任务的修改。已有等效检查时复用原入口。重复执行应无差异。
3. 只读请求给出建议。全局安装、替换已有 Git 钩子、修改宿主配置、提交和推送各自需要授权。

## 按技术栈布置

模板默认各工具从仓根执行。多包项目同步调整工作目录、文件匹配和 CI 命令，删去未采用的钩子。

- 用 [项目入口](templates/AGENTS.example.md) 写根目录 `AGENTS.md`。换成真实路径与可执行命令，删除空项，控制在 60 行内。
- 合并 [Git 属性](templates/gitattributes.example) 到 `.gitattributes`。保留二进制、生成文件与特殊编码约定，避免整仓重写。
- 合并 [提交检查](templates/pre-commit-config.example.yaml) 到 `.pre-commit-config.yaml`。保留凭据文件拦截、prek 内置检查和固定版本的 Betterleaks。
- Python 项目用 `uv add --dev ruff ty` 补齐缺失依赖，合并 [Python 配置](templates/ruff-pyproject.example.toml) 到 `pyproject.toml`。按项目最低 Python 版本选择规则。
- TypeScript 项目用 `pnpm add -D oxlint oxlint-tsgolint` 补齐开发依赖，按 [Oxlint 配置](templates/oxlintrc.example.json) 合并 `.oxlintrc.json`。核对 tsconfig，非 React 项目移除相关插件和规则。

## 验证接入

1. 复用已有 prek。采用 uv 管理时用 `uv add --dev prek`，以下命令加 `uv run --locked` 前缀。
2. 执行 `prek validate-config .pre-commit-config.yaml`。检查 `core.hooksPath` 和原钩子，在授权范围内执行 `prek install`。
3. 在隔离 Git 仓用空的 `.env.local` 和 `.env.example` 分别运行 `prek run block-env --files <文件>`，确认前者被拦截、后者豁免。
4. 执行 `uv run --locked ruff check .`、`uv run --locked ty check` 或 `pnpm exec oxlint .`，按实际技术栈选择，并运行项目测试。
5. 在干净的隔离副本运行 `prek run --all-files`，检查自动修复差异。CI 用相同锁文件与检查入口，类型检查单独运行。
6. 回读项目入口、配置和 Git 差异，报告已启用项、实际结果和未验证范围。保留原有失败证据。
