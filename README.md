# AppOpt

[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

一个使用 C 语言编写的 Android 应用线程 CPU 亲和性优化工具，通过 **cpuset** 机制将指定应用的线程绑定到预设的 CPU 核心簇，实现精细化调度控制，兼顾性能与功耗。

`Aki-1.3.0` 同步自 [AppOptR 2.2.6](https://gitee.com/sutoliu/AppOptR)，主程序和 Web 后端均使用 C，进程与线程检测沿用本项目的 `/proc` 轮询。同步来源和验证记录见 [docs/upstream-sync.md](docs/upstream-sync.md)。

---

## 特性

| 特性 | 说明 |
|------|------|
| **自定义规则** | 支持传统单行及块语法、线程通配符，按具体度与配置顺序选择命中规则 |
| **语义核心** | 自动检测 CPU 频率簇，支持 `e-core` / `p-core` / `hp-core` / `all-core` |
| **热加载** | 基于 inotify 实时监控配置文件变更，无需重启服务 |
| **Web 管理** | `-w` 启用本机 `127.0.0.1:8889` 面板，查看状态、编辑规则与运行设置 |
| **持久设置** | `AppOpt.json` 保存扫描间隔、cpuset 名称、规则路径和 Web 开关 |
| **进程与线程检测** | 定期扫描 `/proc`，跟踪匹配进程，检查新线程和线程改名 |
| **低开销** | 包名哈希索引 + 规则候选分组 + 线程匹配提前结束，减少无关规则遍历与重复 I/O |
| **崩溃恢复** | 独立守护脚本监测主程序退出，按 5 / 10 / 30 / 60 秒退避重启 |
| **配置保留** | 首次安装使用空配置，升级时原样保留并备份用户规则 |
| **多架构** | 支持 arm64-v8a / armabi-v7a / x86_64 |
| **Magisk 模块** | 以 Magisk / KernelSU 模块形式分发，开机自启 |

---

## 编译

### 依赖

- Android NDK r27c 或更高版本（Linux / WSL）

### 本地编译

```bash
# Linux / WSL；设置实际 NDK 路径
export ANDROID_NDK_HOME=/path/to/android-ndk-r27c
bash scripts/build_android.sh
```

以上命令生成 arm64、armv7 和 x86_64 的 Android API 21 二进制。Web 页面位于 `module/web/index.html`，运行时放在主程序旁的 `web/` 目录。可刷入的 zip 还需要 `META-INF` 下的 Magisk 安装器；仓库的 GitHub Actions 会测试、构建并打包。

> CI 构建由 GitHub Actions 自动完成，产物可从 Actions 下载；发布产物可从 [Releases](https://github.com/AkiHaza/AkiAppOpt/releases) 获取。

---

## 使用

### 命令行

```
AppOpt [选项]

选项:
  -c <路径>    指定配置文件路径（默认: ./applist.conf）
  -s <秒>      设置检查间隔，必须 ≥ 1（默认: 2）
  -b <名称>    指定 /dev/cpuset 下的目录名（默认: AkiAppOpt）
  -w           启用 Web 面板（127.0.0.1:8889）
  -v           显示版本信息
  -h           显示帮助

示例:
  AppOpt -c /data/applist.conf -s 3
  AppOpt -b MyAppOpt
  AppOpt -w
```

主程序在当前工作目录读取和保存 `AppOpt.json`；模块服务在模块根目录启动。命令行参数优先于保存的设置，`-h`、`-v` 和参数错误不会创建配置或设置文件。开启 Web 后，后续重启会恢复开启状态。

在面板中可增删规则、重命名包名，修改检查间隔、cpuset 名称和规则文件路径。旧版 `AppOpt.json` 中的 `mode` 字段会被忽略，程序下次保存设置时会移除该字段。

### 配置文件格式 (`applist.conf`)

```
# 以 # 或 // 开头的行为注释

# 进程级规则，可使用数字范围或语义核心
com.tencent.mm=e-core
com.example=all-core

# 传统线程规则仍然兼容
com.example{RenderThread}=hp-core
com.example{Worker-*}:100=0-3

# 块语法；首行也可写成 com.example=all-core {
com.example {
    RenderThread=hp-core
    Worker-*=e-core,4
    IOThread:100=0-3
}
```

**语法说明：**

| 语法元素 | 说明 |
|----------|------|
| `包名` | 从 `/proc/<pid>/cmdline` 提取的进程名，支持 `fnmatch` 通配符（`*` `?` `[...]`） |
| `{线程名}` | 可选，支持 `fnmatch` 通配符（`*` `?` `[...]`） |
| `:延迟单位` | 每单位为 100 ms；传统语法写在 `}` 后，块语法写在线程名后 |
| 数字范围 | 支持 `0-3`、`4,5,6`、`0-3,6-7` 等写法 |
| 语义核心 | `e-core` 为最低频率簇，`hp-core` 为最高频率簇，`p-core` 为中间频率簇，`all-core` 为全部可用核心 |

语义核心可与数字范围混合，例如 `e-core,4-5`。设备不存在对应频率层时，该语义核心为空；比如双簇 CPU 通常没有 `p-core`。行尾支持 `#` 或 `//` 注释。

延迟从应用被 AppOpt 识别时开始计算。不写延迟或使用 `:0` 时行为与原规则相同；配置热加载和进程缓存重扫不会重新计时。主线程会等到下次扫描或最近的延迟规则到期，修改规则或扫描间隔会立即唤醒它。没有生效规则时暂停进程扫描，仍可通过文件或 Web 面板添加规则。

主程序按 `-s` 设置的间隔扫描 `/proc`，默认每 2 秒一次。首次加载或规则变更时全量扫描，后续跟踪命中的 PID 并检查新进程。即使系统总线程数没有增加，也会检查已跟踪进程的线程变化。只有进程级规则的应用仍扫描全部线程，但跳过线程名读取；有候选线程规则时才读取线程名并匹配。配置无效时会输出文件路径、行号及原因，最多显示前 20 条详细错误；超过长度限制的行整行跳过。

模块服务由后台守护脚本监测主程序，每次异常退出后按 5 / 10 / 30 / 60 秒退避重启，最长间隔为 60 秒；连续运行满 60 秒后重置退避。启动脚本交接后即返回，不阻塞 Root 管理器。检测到模块被禁用、移除或主程序缺失时停止恢复，并清理所管理的进程；其他手动实例已占用同一配置锁时退出守护。

`run/AppOpt.log` 保留本次启动的前 64 KiB 输出及启动、重试记录，`run/AppOpt.log.prev` 保留上一次启动的日志；单份日志不超过 64 KiB，超出部分持续丢弃以避免阻塞主程序。

服务使用内核文件锁避免并发启动，同一配置路径只允许一个主程序实例（重复启动返回 73）。PID 记录同时保存进程启动时间与本次开机 ID，停止旧实例前会重新校验身份及完整程序路径，避免 PID 复用误判。PID、守护进程记录、锁、日志、临时管道及记录写入临时文件统一放在权限为 `0700` 的 `run/` 下，运行时请勿删除该目录或锁文件。

主程序锁位于规范化后的配置父目录下，例如默认配置使用 `run/config.applist.conf.lock`；通过 `-c` 指向其他目录时，使用该配置目录下的 `run/`，指向同一配置的符号链接共用锁。旧版根目录的空闲锁会保留原 inode 迁入 `run/legacy.*.lock`，兼容锁同样请勿在运行时删除。可见的旧实例仍在运行时，普通启动保守退出；KernelSU 热加载先校验并停止旧实例再迁移。升级替换了整个模块目录而使旧身份记录不可见时，应重启设备完成切换。

**升级时的配置保留：**

模块不再分发默认规则模板，也不生成 `applist.defaults.conf` 或进行默认规则合并。首次安装创建空的 `applist.conf`；添加规则后热加载生效。配置文件缺失时，主程序只创建空文件，不写入示例规则或注释。

升级时原样保留现有 `applist.conf` 和 `AppOpt.json`，分别备份为 `applist.conf.previous` 和 `AppOpt.json.previous`。生效配置、设置与备份属于持久用户数据，保留在模块根目录。Web 改写规则使用原子替换，修改既有规则时保留延迟和无关注释，配置块未闭合时拒绝编辑。

**匹配与优先级：**

- 线程级规则优先于进程级规则
- 模式具体度依次为：精确名称、字符组 `[...]`、单字符 `?`、星号 `*`；同类模式中非通配字符越多越优先
- 多条线程规则命中时先比较线程模式具体度，再比较包名模式具体度
- 多条进程规则命中时选择包名模式最具体的一条；同等具体度保持配置文件中靠前规则优先
- `cpuset` 不可用时仍会通过 `sched_setaffinity()` 应用规则

---

## 模块结构

刷入后 Magisk 模块目录：

```
/data/adb/modules/AkiAppOpt/
├── AppOpt              ← 当前设备架构的可执行文件
├── service.sh          ← 开机启动脚本
├── module.prop         ← 模块元信息
├── customize.sh        ← 刷入时安装脚本
├── applist.conf        ← 用户可编辑的生效配置
├── applist.conf.previous ← 升级前的配置备份（首次安装无此文件）
├── AppOpt.json         ← 运行设置，主程序首次正常启动时创建
├── AppOpt.json.previous ← 升级前的设置备份（已有设置时创建）
├── web/index.html      ← Web 管理面板
└── run/                ← 启动时创建的运行目录（0700）
    ├── AppOpt.pid
    ├── AppOpt.watchdog.pid
    ├── AppOpt.service.lock
    ├── config.applist.conf.lock
    ├── AppOpt.log
    └── AppOpt.log.prev
```

---

## 工作原理

```
┌─────────────┐     ┌──────────────┐     ┌─────────────────────┐
│ applist.conf │ ──▶ │ 规则解析器    │ ──▶ │ /dev/cpuset/AkiAppOpt/ │
└─────────────┘     └──────────────┘     │   ├── 4-6/           │
                                         │   ├── 7/             │
       ┌─────────────────────┐           │   └── 6-7/           │
       │  inotify 热加载      │◀──────────│   (cpuset 分组)      │
       └─────────────────────┘           └─────────┬───────────┘
                                                   │
┌──────────┐     ┌──────────────┐     ┌───────────▼───────────┐
│  /proc   │ ──▶ │ 进程/线程扫描 │ ──▶ │ sched_setaffinity()  │
│ 扫描     │     │ + PID 跟踪    │     │ + tasks 文件写入      │
└──────────┘     └──────────────┘     └───────────────────────┘
```

1. 服务启动时解析 `applist.conf`，在 `/dev/cpuset/AkiAppOpt/` 下创建对应 cpuset 分组
2. 周期性扫描 `/proc`，按包名和线程名匹配规则
3. 将匹配线程的 TID 写入对应 cpuset 的 `tasks` 文件，同时调用 `sched_setaffinity()` 设置 CPU 亲和性
4. inotify 事件驱动配置文件热加载，自动回退到轮询模式作为兼容方案
5. 收到 `SIGTERM` 或 `SIGINT` 时恢复已管理线程的亲和性；配置或 cpuset 切换时先恢复旧配置再应用新规则

## 验证

在 Linux / WSL 中运行 `python3 tests/test_host.py`，验证 HTTP API、规则编辑、旧配置兼容、设置持久化、实例锁、线程创建与改名、延迟绑核、配置热加载和退出恢复。GitHub Actions 还会测试配置解析、用 ASan / UBSan 检查规则编辑，并交叉编译三个 Android 架构。Android 设备上的权限和 cpuset 行为仍需实机验证。

---

## 文档

详细使用说明与配置指南：[http://appopt.suto.top](http://appopt.suto.top)

---

## 许可证

[GNU General Public License v3.0](LICENSE)
