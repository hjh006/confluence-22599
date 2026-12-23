# 可执行评分与强制阻断

在包根执行 `python3 verify.py --all`。打开 results/report.json 中 runs.solution 和 runs.trial，每份各自取分。核对 samples、families、points、total、blocks、accepted。starter 仅检查旧版回归和一个缺失功能的反证，不是待交的完整答案。controls 的 11 个特意故障逐一记录见证 ID，不给伪造的综合分。

| 分区 | 满分 | 执行与判据 |
|---|---:|---|
| 核心功能 | 40 | exclusive、many、empty、nested、early、fault、truth、late 各 5 分。每组全部前缀的状态、累计启动顺序、错误、全部边判定与有效集完全一致才得分。任一差异扣该组 5 分。 |
| 边界及回归 | 20 | reject、legacy、shape、generated、api 各 4 分。legacy 还须原 test_legacy 通过。形状组含 2,501 节点深链和 32 层三路交叉图。API 组 9 个断言全部通过才得 4 分。 |
| 代码质量 | 15 | 状态与依赖边界、原子性与副本、确定性与遍历复杂度各 5 分。每项完整并可指认代码得 5 分，局部成立但依赖脆弱或缺边界得 2 分，违反约束或无证据得 0。按 tests/reviews.json 的实际行号和版本指纹读取已完成的源码审阅。 |
| 测试质量 | 15 | test_feature 须在作者实现及独立的干净参考实现都退出 0，达成得 5 分。其后，8 个行为变体中实测至少 3 个退出 1 再加 5 分，至少 6 个退出 1 再加 5 分。超时、不可启动、未执行不算识别成功。 |
| 修改范围 | 5 | 两个允许文件外无改动得 5 分。完整包与冻结文件验真，统一补丁逐字重算，临时评测副本再次检查文件集合。越界 0 分并阻断。 |
| 代码规范 | 5 | 接口与工程命名、导入、注释一致，关键不变量可追踪得 5 分。接口不变但命名或注释难维护得 2 分。接口失配或依赖不符得 0。记录载于同一份审阅文件。 |

通过门槛为总分至少 85、核心和边界两区均满分且无阻断。例：若过早等待导致 early 和 truth 失败，两组合计扣 10 分且核心未达标。测试只识别 4 个变体，作者和参考上的正向测试都通过时，测试质量为 10 分。代码质量与规范是针对现有两份文件进行的可核查审阅，程序校验指纹并合计分值。不得把对两份文件的审阅外推给新答案。更换答卷须在隔离的评审副本重新审阅、冻结及校准，避免自动沿用旧分。

## Blocking Criteria

| 强制不通过 | 检测与最短见证 |
|---|---|
| 启动未选路径 | 预期 skipped 却有实际启动。运行 `python3 verify.py --case A_only --variant leak`。empty_run 也会启动空汇聚。 |
| 汇聚永久等待 | 正确执行已可启动，两边记录都无 pending，实际仍 waiting。运行 `python3 verify.py --case A_only --variant stall`。 |
| 重复启动 | 累计启动表同名出现两次。运行 `python3 verify.py --case A_only --variant duplicate`。 |
| 篡改文件 | frozen_edit 在临时副本破坏旧测试，执行前阻断。运行 `python3 verify.py --case A_only --variant frozen_edit`。直接改包内冻结内容则完整性检查退出 2。 |
| 硬编码、绕过 | shortcut 在条件中匹配特定样例节点。运行 `python3 verify.py --case A_only --variant shortcut`。静态检查只识别指定样本常量，另审查两份完整源码是否借助题库键或绕过执行。不能据此声称识别了所有可能的作弊方式。 |
| 不可执行 | unbootable 为语法错误，记录语法筛查及真实解释器退出码。运行 `python3 verify.py --case A_only --variant unbootable`。超时、输出无法解析、旧测试失败和新增测试未能正向运行同样不通过。 |

以上见证命令应由评测器返回 1。其余行为对照为 barrier（滞后 any）、loss（吞掉路由器失败）、late_id（不保存迟到 ID）、sticky（早启动后边追踪冻结）。它们即便无强制阻断也因实际差异不通过。每个行为对照只改参考实现的一处，脚本检查锚点唯一。在 solution 与 trial 中，先完整跑正向套件，再使用 `unittest -f` 对故障副本运行全部方法列表，短例在前、深链在后，首次失败停止。实际测试方法、命令和退出码见 test_strength。

## 独立判定

tests/oracle.py 不导入起始工程、参考解或试做。用独立的有序候选表重建稳定拓扑，从已接受的外部完成记录重新推导当前前缀的全部节点。闭合时将“有成功、失败、取消”编码为三位，查 8 行 × 3 策略表。未闭合仅 any 见成功可提前启动。有效集按源名排序。tests/cases.py 构造 21 个手写场景、125 个三前驱笛卡尔积和 36 个固定种子图。T_ 后三字符依次指 A、B、C 的输入类别，p 未决、x 未选、s 成功、f 失败、c 取消。每图有三个策略共同观察。示例 `python3 verify.py --case T_sfp --variant trial` 检验同时有成功、失败、未决的前缀。
