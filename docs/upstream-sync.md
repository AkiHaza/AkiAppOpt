# AppOptR 2.2.6 同步记录

同步日期：2026-11-15。

上游仓库：https://gitee.com/sutoliu/AppOptR

同步基准：`master` 的 `47cdb2d35869f992f894da3504e21c1da097d870`。该提交的 `AppOpt/Cargo.toml` 版本为 `2.2.6`，对应 Gitee 发行版 `2.2.6`。本仓库版本为 `Aki-2.2.6`。

| 上游模块 | C 实现 | 同步行为 |
| --- | --- | --- |
| `main.rs`、`proc_mode.rs`、`cache.rs` | `module/AppOpt.c`、`module/AppOpt_runtime.h` | CLI、`/proc` 轮询、进程/线程缓存、亲和性应用、周期纠正 |
| `config.rs`、`rule_match.rs`、`cpuset.rs`、`apply_affinity.rs` | `module/AppOpt.c` | 规则解析、语义核心、具体度匹配、cpuset、热加载 |
| `web.rs` 设置部分 | `module/AppOpt_settings.h` | `AppOpt.json` 持久化、CLI 优先、Web 热切换设置 |
| `web.rs` HTTP 部分 | `module/AppOpt_web.h` | `127.0.0.1:8889` 状态、规则、配置、建议 API |
| `rule_edit.rs` | `module/AppOpt_rule_edit.h` | 增删规则、包名重命名、注释和延迟保留、破损块拒绝编辑 |
| `web/index.html` | `module/web/index.html` | 管理面板支持状态查看、规则编辑和扫描参数设置 |

所有运行逻辑使用 C；JSON 使用 cJSON 1.7.19，许可证保存在 `module/vendor/LICENSE.cJSON`。

延续本项目已有行为：首次安装使用空规则文件、升级原样保留并备份用户配置；默认 cpuset 仍为 `AkiAppOpt`；保留 armv7 支持、100 ms 延迟单位、规则具体度排序、`run/` 中的实例锁和守护记录、重复实例退出码 `73`、服务退避恢复。新增设置文件也在升级时保留并备份。

进程和线程检测沿用原 C 版的 `/proc` 轮询。首次加载和配置变化时扫描全部进程，平时跟踪匹配的 PID、检查新进程和线程变化。延迟绑核按首次识别进程的时间计算，热加载和周期重扫不重置计时。

Web 配置路径切换先取得目标配置的实例锁，资源准备成功后才公布新设置。旧配置亲和性恢复完成后再应用新配置。

验证记录：

- WSL Ubuntu 的 GCC 编译与本机 HTTP / 进程线程集成测试，覆盖旧设置兼容、持久化、线程创建和改名、延迟绑核、退出时恢复亲和性。
- 规则编辑单元测试以 `-Wall -Wextra -Werror -fsanitize=address,undefined` 编译并运行。
- 配置解析兼容测试覆盖换行块、传统线程块、行内结束、线程名含等号、延迟与语义核心；配置文件连续原子替换（包括保留原 mtime）后验证热加载及加载线程空闲 CPU 开销，并验证路径切换释放兼容旧锁。
- Android NDK r27c（Clang 18）以 API 21 交叉编译 arm64-v8a、armv7、x86_64。

以上验证未替代 Android 实机测试。发布更新 JSON 仍保留现有已发布产物地址，待产生对应 Release 后再更新。
