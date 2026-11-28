# 规则文本格式与多端生效机制

## 文本交换格式（`【灯塔加速器规则备份】`）

脚本支持解析与导出如下纯文本结构（`代理模式` 行在导入 Windows 时默认忽略）：

```text
【灯塔加速器规则备份】
流量分流：已开启

【服务分流】
YouTube | 链式代理·美国家宽2
ChatGPT | 链式代理·美国家宽2
Claude | 链式代理·美国家宽2
Gemini | 链式代理·美国家宽2

【流量分流：自定义域名】
格式：匹配类型 | 内容 | 节点

域名里包含 | grok | 链式代理·美国家宽2
域名及子域名 | x.ai | 链式代理·美国家宽2
域名里包含 | binance | 台北#3

【自定义规则】
格式：匹配类型 | 内容 | 动作

域名里包含 | grok | 代理
IP | 123.7.182.39/32 | 直连
```

### 字段映射表

| 中文标签 | JSON 值 | 说明 |
| --- | --- | --- |
| `域名及子域名` | `domain` | 匹配域名及全部子域名 |
| `域名里包含` | `keyword` | 关键词匹配，优先用于长品牌词压缩规则数 |
| `仅该域名` | `exact` | 精确完整域名匹配 |
| `IP` | `ip` | IP 或 CIDR |
| `代理` / `直连` / `拦截` | `proxy` / `direct` / `block` | `user_rules` 动作 |
| `链式代理·<出口名>` | `node: 0, node_name: <出口名>, exit: <本机出口ID>` | 按名称自动映射到本机 `custom_exits` |
| `<节点名>` | `node: <本机节点ID>, node_name: <节点名>` | 从 `ui_snapshot` 解析本机节点 ID |
| `当前节点` | （服务分流中省略） | 跟随主节点 |

## Windows 生效机制

- **配置真源**：`%APPDATA%\BeaconLink\BeaconLink\shared_preferences.json`。
- **为何必须先停 `dengta.exe`**：Flutter 的 `shared_preferences` 仅在进程启动时读取一次磁盘，运行期间持有内存缓存，外部直接改文件会被内存状态反写覆盖。
- **为何重启后还要重连一次**：后台提权守护进程 `NekoCore`（`127.0.0.1:9421`）不会随 `dengta.exe` 退出而退出。`dengta.exe` 重新拉起后，点一次 **断开 → 重连**（或在分流页切换一次「流量分流」开关触发 `/hcore.Core/HotApply`），`NekoCore` 才会重新编译 `C:\ProgramData\NekoCore\data\userrules\*.json`。
- **安全边界**：切勿整文件跨机覆盖 `shared_preferences.json`，其中包含本机 `native_device_id`、登录态、`ui_snapshot` 和 `custom_exits` 明文代理凭据。

## Android 端（无线调试 Shizuku + dsh-go）

- 无线调试模式下的 Shizuku 权限等价于 `adb shell`（`uid=2000`），Android 沙盒禁止直接读写非调试版应用的 `/data/data/<包名>/shared_prefs/FlutterSharedPreferences.xml`。
- 高效同步方式：
  1. 在电脑运行 `python scripts/sync_rules.py diff --baseline <手机旧备份.txt>`，只拿**净增删改清单**。
  2. **自定义规则（`user_rules`）**：灯塔内置批量文本导入，直接把 `diff` 输出的 Clash 规则块粘贴进去一次录入。
  3. **流量分流（`split.rules`）**：把增量清单交给手机端 `dsh-go`（通过 Shizuku 控件树操作），只补录新增或修改的条目，不重录已有规则。
