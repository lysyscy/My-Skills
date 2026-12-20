# My-Skills 工作入口

按当前请求工作，只读分析不实施。开发、维护或审查先读 [贡献指南](CONTRIBUTING.md)，按动作进入业务、验证与发布主人；采用来源见 [工作流绑定](docs/agents/workflow.md)。

普通任务按贡献指南实施。使用当前宿主已加载的 pstack，委派遵守宿主的实际调用约束。文档职责改变或技能规则维护时使用实际安装的 writing-for-agents。

模板用于布置，日常工作按项目已采用的规则执行。技能维护时保护其他任务修改与固定旧运行，按当次权限保存、验证、发布和安装。

## Agent skills

### Issue tracker

出票、查票或更新状态和依赖时，读[本地 Markdown 票库](docs/agents/issue-tracker.md)。

### Domain docs

涉及领域术语或架构决定时，按[单上下文约定](docs/agents/domain.md)读取相关资料。

## Enforced rules

| Rule | Enforced by |
| --- | --- |
| 退役或移交后的旧文档与死脚本直接删除（历史留 Git），所有 `docs/` 与 `tools/` 受跟踪文件必须从活跃入口可达，禁止 `docs/archive/` 与未接入 CI 的 `skills/*/tests/` | `tests/test_repo_invariants.py` (`test_active_roots_reach_all_docs_and_tools_without_archives`) |
| 全仓受跟踪 Markdown 文档的相对链接必须指向仓内真实存在的文件，禁止本机绝对路径链接（本机路径改用行内代码） | `tests/test_repo_invariants.py` (`test_tracked_markdown_links_are_relative_and_exist`) |
