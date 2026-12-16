# 当前个人包结构

`skills/` 持有可独立分发的操作技能。[setup-solo-workflow](../skills/setup-solo-workflow/SKILL.md) 按项目技术栈合并入口与声明式配置。日常工作沿项目现有规则和工具执行。本仓环境与验证见[贡献指南](../CONTRIBUTING.md)。

skill-package.json 是授权、远端、分支、CI工作流、依赖保护及检查的唯一配置。tools/skill_package.py 提供结构、更新前、源发布、本机安装及分发后验。核验读取 Skills Manager、GitHub CI结果、真实文件与Git对象；更新检测会刷新Manager自身检查缓存。工具不执行安装或备份推送。根工具不随独立技能安装，普通规则读取不依赖它，也不假设跨技能物理相邻。

[行为观察与严格对照](../skills/skill-package-ops/references/behavior-evaluation.md)用于按需验证技能行为。

发布、安装核验及固定旧运行退役沿[包操作](../skills/skill-package-ops/references/package-operations.md)执行，工具只核验各阶段证据。必要记录留在当前任务。

project-handoff自带Codex/Claude生命周期适配器及模板，状态只归各宿主session，不与业务数据或包发布记录混用；根tests中的project-handoff和Claude回归消费同一维护源，运行事件均限隔离状态。

本机宿主规则的维护和部署归 [Magpie 全局指令入口](agents/workflow.md#全局指令由-magpie-管理)。项目规则由 setup 按采用的版本和本地适配布置。Hindsight 不承担正式规则发布。

tests/ 使用标准库 unittest、隔离本地 Git 仓和仅查询的 FakeManager；真实文件变化由夹具构造。测试覆盖保留的核验契约及接入/迁移保护，已退役的发布与安装编排不再作为新接口验收。结构、语义、夹具行为与真实宿主/安装效果分别证明。历史材料保留在 docs/archive/。

[本项目产物指南](guides/artifact-lifecycle.md)记录固定运行时、登记根与旧运行边界。运行时随仓保留，独立于新项目接入。
