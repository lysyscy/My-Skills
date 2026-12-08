# 规则文本格式与多端生效机制

## 文本交换格式（`【灯塔加速器规则备份】`）

脚本支持解析与导出如下纯文本结构（`代理模式` 行与 `#` 开头的分组注释行在导入时均会自动忽略）：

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

# 支持按业务分组注释，且支持域名与 IP/CIDR
域名里包含 | grok | 链式代理·美国家宽2
域名及子域名 | x.ai | 链式代理·美国家宽2
IP | 31.13.24.0/21 | 链式代理·美国家宽2
域名里包含 | binance | 台北#3

【自定义规则】
格式：匹配类型 | 内容 | 动作

IP | 123.7.182.39/32 | 直连
```

> 注意：尽管节标题写作「流量分流：自定义域名」，灯塔客户端的「流量分流（`split.rules`）」和 `sync_rules.py` 均原生支持全部四种匹配类型——**包括 `IP / CIDR`**。不要把本应按节点分流的 IP 段误留在 `user_rules` 里。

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

## 智能模式与三类规则分工

- **智能模式（绕过国内）判定机制**：灯塔底层基于 sing-box / NekoCore，通过本机 `geo/*.srs`（`geosite-cn`、`geosite-geolocation-cn`、`geoip-cn` 等国内外规则集）+ 服务端下发的 `conn_snapshot.route_rules` + 私有网段直连来区分国内外，其余未命中的海外域名和海外 IP 默认走代理节点。
- **三类规则的维护边界**：
  - `split.services`（服务分流）：灯塔官方内置预设，只需维护开关与出口节点，无需在自有分流里重复抄写已被覆盖的域名。
  - `split.rules`（流量分流）：维护灯塔未内置或需补漏的域名与 **IP / CIDR**，用于把特定业务锁定到指定出口（如链式代理家宽或特定地区节点）。
  - `user_rules`（自定义规则）：在智能模式下**仅维护直连例外**（或极少数被误判直连的海外补漏），不要再把 `split.rules` 里的海外域名或海外 IP 重复写一份「代理」规则进来。

## Android 端（无线调试 Shizuku + dsh-go）

- 无线调试模式下的 Shizuku 权限等价于 `adb shell`（`uid=2000`），Android 沙盒禁止直接读写非调试版应用的 `/data/data/<包名>/shared_prefs/FlutterSharedPreferences.xml`。
- 高效同步方式：
  1. **手机端由 Agent 接管同步（默认）**：直接提供全量目标清单（`references/rules.txt`）以及 `user_rules` 的 Clash 批量导入块，无需猜测手机端旧状态。
  2. **仅在用户提供手机端旧备份时跑增量 `diff`**：运行 `python scripts/sync_rules.py diff --baseline <手机旧备份.txt>`，只输出净增删改清单。
  3. **录入方式**：`user_rules` 直接用灯塔内置的 Clash 批量文本导入一次录入；`split.rules` 交给手机端 Agent（经 `dsh-go` / Shizuku 控件树）按目标清单同步。
