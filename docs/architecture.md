# 当前个人包结构

`skills/` 持有可独立分发的操作技能。[setup-solo-workflow](../skills/setup-solo-workflow/SKILL.md) 按项目技术栈合并入口与声明式配置。日常工作沿项目现有规则和工具执行。本仓环境与验证见[贡献指南](../CONTRIBUTING.md)。

`project-handoff` 的生命周期状态只归各宿主 session，不与业务数据或包发布记录混用；测试运行事件均限隔离状态。

本机宿主规则的维护和部署归 [Magpie 全局指令入口](agents/workflow.md#全局指令由-magpie-管理)。项目规则由 setup 按采用的版本和本地适配布置。Hindsight 不承担正式规则发布。

`tests/` 使用标准库 unittest 承载全仓脚本行为测试与仓库结构不变量检查。实际宿主加载与部署效果另行核验。

[本项目资源规则](guides/workspace-lifecycle.md)记录仓根 `.scratch/` 单一临时工作区及 workstation 14 天自动隔离回收边界。
