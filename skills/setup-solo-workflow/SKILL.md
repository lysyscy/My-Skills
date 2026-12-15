---
name: setup-solo-workflow
description: 为新项目接入个人工作规则，或按批准范围更新活动项目的规则部署；不用于普通开发时查阅执行方法。
disable-model-invocation: true
---

# 接入与更新项目规则

先确认目标项目集合、接入或更新范围及授权。分析请求只输出差异建议；不扫描所有目录后推定都可更新。模板是布置输入，日常任务读取项目或宿主已采用的内容。

1. 读取目标的真实入口、项目事实、已有修改、安装来源和已采用版本。复用其 CONTRIBUTING、规范及专题指南，不为标准目录名创建重复正文。
2. 选用 [模板清单](templates/README.md) 中的必要模块，从项目代码与配置取得命令、数据目标和消费者。采用 pstack 时，按 [pstack 接入](references/pstack.md) 布置工程方法、项目验证和产物入口。原件、凭据和服务状态留在原处。
3. 首次接入明确文件主人；更新比较旧模板、新模板与项目现状。保护项目适配和本地修订；冲突先列出，不整文件覆盖。已有采用记录只保来源和版本，不另建平行台账。
4. 显示将新增、替换、删除的规则、适用范围与影响，按用户已批准内容执行；尚未批准的规则变化保持候选。相同输入再次更新应没有变化。
5. 准备项目规则并核对宿主能读取项目入口，再切换项目入口。接入产物管理时，按[产物接入](references/artifact-lifecycle.md#setup部署与项目默认)部署固定版本配套工具到项目，日常命令使用项目已部署实现，核内容、来源及重复部署无变化。核链接、实际加载和相关检查。活动任务保持原基线，切换需在安全边界明确采用点。宿主全局规则缺失时，记录缺口并交宿主维护入口处理。若当前工作站维护有软件更新清单（如 `workstation/ops/software-updates/inventory.json`），新项目首次接入或项目路径迁移时，顺手在清单登记/更新该项目的极简入口（只写项目路径与探针类型，不手抄依赖包列表，由直接依赖自动发现接管）。
6. 分别报告源模板、项目采用和宿主加载结果；一个项目更新不代表所有目标完成。保存、发布与安装按当次授权。

项目需要派生状态页或阶段收尾时读 [文档操作](references/doc-ops.md)。选择目录治理档位、登记根文件或检查保留条件时读 [目录治理](references/directory-governance.md)。接入静态检查、注释守卫或制定废代码清理规则时读 [代码守卫](references/code-guardrails.md)。日常目录核对随交差自动执行。

新建或改变环境时读 [环境接入](references/environment.md)；决定新产物落点时读 [目录设计](references/document-layout.md)；文档职责调整读 [文档职责](references/documentation.md)，维护文本读 [文档维护](references/document-maintenance.md)，专项迁移读 [迁移](references/document-migration.md)。这些是 setup 的接入方法，不是每次开发的必读链。

用户明确接入共享记忆时读 [记忆接入](references/memory-adoption.md)。Hindsight 保留经验、偏好和决定背景，不替代项目规则、用户授权或确定性检查。

产物生命周期接入与通用工具配置见 [产物生命周期](references/artifact-lifecycle.md)；接入仅面向已明确采用的项目，不自动清理旧材料、不接管未登记目录，也不替工作站直接安装定时调度。

项目使用Impeccable且本次接入其过程产物时，按[Impeccable适配](references/impeccable-artifacts.md)部署并验证原生路径与登记/消费/收尾链。
