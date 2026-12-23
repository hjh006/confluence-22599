# 岔路汇流

一题独立的专家级 Feature Implementation。给离线 DAG 调度器增加条件分支、跨层跳过传播和三种汇聚策略。题目、起始工程、参考实现、独立模型试做与评分证据一并提供。面向 Linux 与 CPython 3.12，仅用标准库。无需安装、联网、令牌、数据库、模型调用或容器服务。项目采用原生 Python 目录，未声明 Harbor 运行器兼容性。

## 快速复验

从解压后的包根运行。需要可写的临时目录和包内 results/。如要独立核对文件内容，可先用 GNU 核验工具。

```sh
sha256sum -c SHA256SUMS
python3 verify.py --all
```

最后一行 PASS，进程退出 0，表示正向结果及反例识别都符合已冻结的验收门槛。starter 的 4 项基础回归通过，但它本来缺少 trace，带条件的示例在旧版本上应无法运行。该项失败正好证明新增能力需要实现。solution 参考和 trial 试做每份均独立运行 182 个图、1,038 个可观察前缀，另各运行一个含 9 项检查的 API 探针，故汇总为 183 项。每次 replay 用全新的 Python 进程启动 run.py。每个外部子进程限时 12 秒，整个套件不受此单项时限约束。执行成本取决于机器和进程启动速度。

全量评测器退出 1 表示至少一项实测和冻结验收门槛不符。单案退出 1 表示该版本在此样本不通过。缺失或篡改清单、输入 ID 不存在时退出 2。可运行以下命令定位差异。

```sh
python3 verify.py --list
python3 verify.py --case A_only --variant solution
python3 verify.py --case T_sfp --variant trial
python3 verify.py --case A_only --variant stall
```

最后一条是故意阻塞的反例，返回 1。每次单案写入 results/replay.json，含场景输入、完整期望与实得及首差。完整执行写入 results/report.json 和 results/branch_log.json，不改归档证据。report 的 samples 含 ID、族、执行命令、规范化输入指纹、实际进程退出码 process_exit、比较结论 outcome、期望和实际完整前缀指纹、终态计数与 first_difference。路径中的数组下标从 0 开始，0 指初始化。对无法运行或执行前阻断的变体不虚构轨迹。branch_log 按版本、ID、事件前缀保留完整状态、启动序列、每条边 verdict 和各节点有效前驱。示例从结果读取为什么 J 能启动。

```sh
python3 -c 'import json; r=json.load(open("results/branch_log.json")); print(r["trial"]["A_only"][2])'
```

如需对照两份解的直接入口，在包根创建两个全新的临时副本，确保同名临时目录不存在。以下步骤对应 evidence/commands.json 中 clean_solution 与 clean_trial，文件路径均相对副本。使用全量评测时不必手工复制。

```sh
for version in solution trial
do
  cp -R starter "clean_$version"
  cp "$version/engine.py" "$version/test_feature.py" "clean_$version/"
  (cd "clean_$version" && python3 -B -m unittest -v test_legacy test_feature && python3 -B run.py < example.json)
done
```

给新的独立试做方只发送 task.md 和 starter/，另留其余目录供评测端。评测器仅执行本包内经过审阅的版本，不提供不可信代码的安全沙箱。每次对新答卷审阅时要重新建立审阅依据，不把原有代码质量分带给新答案。

## 文件索引

| 路径 | 内容 |
|---|---|
| README.md、task.md、RUBRIC.md、SOURCES.md | 复跑说明、完整题面、六维评分与阻断、来源及许可边界 |
| verify.py、SHA256SUMS | 离线评测入口和除清单自身外的逐文件 SHA-256 |
| starter/graph.py、engine.py、run.py、test_legacy.py、example.json、SEED.txt | 冻结解析器、旧调度器、重放入口、原回归、最小示例和固定种子 37219 |
| solution/engine.py、test_feature.py、changes.patch、NOTES.md | 参考完整源码、新增测试、可套用差异、正确性与复杂度说明 |
| trial/engine.py、test_feature.py、changes.patch、README.md | 原样盲答、新增测试、由提交内容直接导出的补丁及逐项判分 |
| solution/ 与 trial/ 各自的 tests.stderr、example.stdout | 独立副本上的真实 unittest 标准错误流、示例执行标准输出流 |
| tests/oracle.py、cases.py、check_api.py、mutations.py | 独立重建判定器、固定图与生成器、API 探针、11 个单点故障变体 |
| tests/frozen.json、reviews.json | 关键题面与规则指纹、对两份实现按文件哈希固定的源码审阅及复现门槛 |
| evidence/commands.json | 实际 argv、相对工作目录、标准输入、UTC 起止、子进程墙钟秒数、退出码与原始流指纹。空流以 0 字节和空内容指纹记录 |
| evidence/python.stdout、system.stdout、legacy.stderr、verify.stdout | 原始版本、系统、旧测试和全量验收输出 |
| evidence/report.json、branch_log.json | 制作时生成的判分明细与按前缀还原的全部边观测 |
| evidence/replay_*.stdout | solution、trial、leak、stall、duplicate、frozen_edit、shortcut、unbootable 八个直接回放输出，完整文件名见 SHA256SUMS |

判定器运行时以临时文件名 _public_probe.py 复制 tests/check_api.py 到被测副本。命令行证据使用真实输入。UTC 用于标识采集，机器执行时长不等于人工投入。不同机器的环境字符串、耗时和日志指纹可不同，验收看可复现行为和退出码。完整性清单能识别相对于已取得清单的变化，不能取代来源签名。
