# 目录治理

按项目用途选择接入范围。需要清单时，按[示例](../templates/directory-manifest.example.json)建立 `tools/audit/directory-manifest.json`，填写 `root_files` 和 `hard_protected`。项目跟踪的 `.agents` 按源码目录登记。

- 活跃或大型工程仓部署清单，按[工具部署](../templates/README.md)选 `directory-governance` 安装 `directory_audit.py`，在 `pre-commit` 运行其 `--staged` 检查。
- 轻量业务仓或技能仓只部署清单。已启用的跨宿主 Stop 护栏 `stop-code-guard.mjs` 会在交差前拦截未登记的根文件和顶层目录，无需仓内 Git 钩子。
- 极简或纯文档仓不部署清单或仓内钩子。

每行记录路径、主人、分类、Git 策略、管理入口、保留条件和退出条件。嵌套规则也登记父路径。只有需要审计子目录时才启用 `check_children`。已有运行组保留记录时可用 `retention_groups` 核到期情况，并把处置交给生产者。

- `hard_protected` 填任何通用清理都不得触碰的目录。受保护类别、有管理入口、有软阈值或留有登记记录的父级也保护后代。子级的 `apply_eligible` 无法解除这些保护。
- `root_files`（可选）填允许留在仓库根目录的文件名或简单通配符（如 `README.md`、`AGENTS.md`、`*.code-workspace`）。配置后，`--staged` 与全量审计都会拦截未登记的根目录散件；未配置时保持仅查顶层目录。
- 管理发布目录时加 `releases` 对象，填写 `directory`、`registry` 和 `key`。前两项是仓库相对路径，`key` 指向登记 JSON 中以目录名为键的对象。审计报告未登记目录，发布目录始终交给发布负责人。
- 仅确认无主的空退役目录可设 `class: residue`、`owner: none`、`manager: none`、`apply_eligible: true`。需要扫描源码目录下失去源文件的 Python 字节码缓存时，可用同样的条件显式登记 `**/__pycache__`。

```text
python -B tools/audit/directory_audit.py --root . --manifest tools/audit/directory-manifest.json
python -B tools/audit/directory_audit.py --root . --manifest tools/audit/directory-manifest.json --staged
```

默认只读，与 `--dry-run` 相同。`--staged` 从同一 Git 索引读取路径和清单。新增顶层目录或根文件时，将相应清单改动一并暂存。

`directory_audit.py` 匹配 `root_files` 时忽略大小写，Windows Git 默认 `core.ignorecase=true`。在 `pre-commit` 防止误提交密钥时，用 `git diff --cached --name-only -z` 读取暂存路径，按 NUL 分隔。取各路径的文件名，忽略大小写拦截 `.env` 和 `.env.*`，仅放行原名逐字等于 `.env.example` 的样例。`*.example` 会误放行 `.env.prod.example`。

启用 `--apply` 前先核对 `RESIDUE` 和项目授权。工具仅处理可复核的空目录或无源码缓存，并在处理前重查 Git 索引、父级保护和文件状态。未知归属、链接、实际业务文件和已登记运行由对应主人处理。
