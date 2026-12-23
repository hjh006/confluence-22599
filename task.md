# 岔路汇流 · 为离线 DAG 调度器增加条件路由与跳过感知汇聚

**类型**　Feature Implementation，专家级。Linux、CPython 3.12、仅标准库。工作目录为 `starter/`。起始工程能调度无条件的 all 依赖图，已保留拓扑解析、路由配置及事件格式校验，但忽略选择和汇聚策略，缺少追踪输出。仅修改 `engine.py`，另新增 `test_feature.py` 编写 unittest 测试。保留公开 API、原测试及所有其他文件。不要安装依赖、读取测试数据作答案、联网、调用外部进程或访问工程外文件。

## 输入与运行

- `python3 -B -m unittest -v test_legacy test_feature` 运行回归及新增测试。用 `python3 -B run.py < example.json` 重放。起始版 trace 尚未实现，第二条命令需实现后才可成功。
- 输入对象有 graph 与 events。graph.nodes 为名称到配置的非空映射，默认配置 {}。graph.edges 是 [源, 目标, guard] 列表。无重边、无环。guard 为 null（无条件）或一个标签。节点、标签与事件 ID 均匹配 `[A-Za-z][A-Za-z0-9_]{0,31}`。以 `graph.py` 中冻结的 parse、decode 为格式校验依据。格式非法抛 ValueError。构图不改输入。
- 配置 route 为 plain（默认，仅无条件边）、one（互斥，允许空选）或 many（可多选或空选）。路由是完成事件带来的标签集合，不求值任意表达式。一个标签可控制多条出边，条件边可和无条件边并存。join 默认为 all，另可为 any 或 settled。两项配置相互独立。
- `Scheduler(spec)` 接收 graph。初始化立即完成一次传播。节点初态 waiting。每轮按 graph.order 的稳定拓扑序（Kahn，每步取就绪集中名称最小者）处理所有新结论，直到此次输入能引起的变化全部生效，再允许查询。无入边节点立即 running。仅首次转入 running 时追加一次启动记录。running 等待外部完成，本轮不可自行成功。
- `apply(event)` 返回 None。每次输入为 {"id":"e","node":"N","result":"ok","pick":["x"]}，result 取 ok、failed、cancelled。pick 可省略，默认 []，不重复且仅含本节点出边标签，非 ok 时只能为空。优先做完整格式校验，再按事件 ID 去重（同节点、结果、标签集合即等价，忽略标签顺序）。同 ID 冲突抛 ValueError，完全重放无副作用。新 ID 若命中 waiting 抛 ValueError。命中 running 时转为对应终态并执行传播。命中任何终态为迟到，忽略但记住该 ID 与载荷，后续仍查冲突。所有被拒事件不得改变任何状态或消费 ID。不可保留可变输入引用。

## 边判定与汇聚

每条边的 verdict 只由源节点及其选择决定。源 waiting、running 时均为 pending。源 skipped 时所有出边 off。源 ok 时，无条件或标签入选为 on，其余为 off。源 failed、cancelled 时**所有出边**分别为 failed、cancelled，含条件边，因为未产生可靠路由决定，不得静默吞掉失败。无论目标是否已启动或终结，边都继续反映源的最新判定。

有入边的 waiting 节点，忽略 off，令有效前驱为 on、failed、cancelled 对应源的集合。pending 仍未决，不能当成 off。规则优先级如下。

1. any 一旦有 on 就立即 running，即使还有 pending 或已知故障。
2. 其余情况只要还有 pending 就保持 waiting，包括 all 已遇失败。
3. 已无 pending、有效集为空时，三种策略一律 skipped，递推至任意深度，不能产生启动记录。
4. 有效集非空时，settled 直接 running（可作清理）。all 仅全为 on 时 running。any 无 on 以及 all 不满足成功条件时，有 failed 则自动终结为 failed，否则自动终结为 cancelled，均不启动。

节点离开 waiting 后永不再做汇聚决策。终态 ok、failed、cancelled、skipped 不可逆。任意合法 DAG（含超过 2000 层深链）不递归遍历路径，不枚举所有路径。单轮除了冻结解析与输出序列化，允许按图大小线性扫描。

## 输出契约与验收

- `snapshot()` 返回 {"state": {每一节点: 状态}, "launches": [累计启动的节点名]}。启动列表按轮次追加，同轮依 graph.order。
- `trace()` 返回 {"edges": {"源>目标": verdict}, "effective": {"有入边的节点": [有效前驱名]}}。edges 须列出所有边，键中无空格。effective 包含每个非根节点（即使仅一条入边、结果为空或已经运行完毕），值按名称升序。每次查询均为隔离副本。
- `run.py` 返回 JSON 数组，第一项为初始化，后续每事件一项，逐项合并上述两个字典并加入 error（正常为 null，被拒为 "ValueError"）。例中 R 仅选 x 后 A 运行，B、C 跳过，J 等待。A 成功后 launches 为 ["R","A","J"]，J 的有效前驱为 ["A"]，C>J 为 off。
- 测试覆盖互斥与多选、空选和跨层跳过、嵌套条件、混合汇聚、故障优先级、重复冲突、迟到与拒绝原子性、旧语义和深链。固定生成种子见 SEED.txt。每个事件前缀均比较状态、执行集合及顺序、边判定与有效集。
- 评分满分 100，核心 40、边界与回归 20、代码质量 15、测试质量 15、修改范围 5、规范 5。未选路径启动、汇聚永久等待、重复启动、绕过规则或硬编码、篡改冻结文件及无法运行均强制不通过。需随实现提供具备失败识别力的自动化测试，保留清晰不变量与可维护边界。
