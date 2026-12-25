# 变更记录（hw-review）

## [1.1.0] - 2026-12-25

- **升级 `parse_epro2.py` 原生工程解析器（零外部依赖）**：
  - 修复 Windows 中文环境下默认编码读取 `.epru`/`project2.json` 崩溃问题（统一显式 UTF-8 解码）。
  - 新增嘉立创 EDA 追加式事务日志（WAL）按 `(type, id)` 与递增 `ticket` 折叠机制，剔除 `HEADER||null|` 删除墓碑（防止 `NoneType` 崩溃及已删历史器件污染 BOM）。
  - 同时兼容 `.epro2`（v3.2 `.epru` 与 v4.1 压缩包）及离线 `.eprj3` / 工程目录（`sch/*/*.esch2` + `pcb/*.epcb2`），直接提取 `Manufacturer Part`、`Supplier Part`（立创料号）、`Value` 与 `Footprint`。
- **强化 EDA 权威源与 `%PDF-` 手册魔数门禁（`SKILL.md`）**：明确器件元数据优先从当前 EDA 工程实时回读，且本地下载的 PDF 必须通过 `%PDF-` 首部魔数校验（拦截官网/商城 WAF HTML 拦截页伪装的假 `.pdf`）。
- **扩充实测电路与 DFM 反例库（`references/design-pitfalls.md` §9–§12）**：新增肖特基（`SS34`）高温反向漏电抬高高阻 P-MOS 栅极分压、可关断外设轨上的 I²C 上拉反灌/锁死与从机断电 Fail-Safe IO 核查、过放锁死自恢复旁路漏电与高温 `I_DSS` 核算，以及原理图向 PCB 移交必审的 4 项物理/CAM DFM 盲区（3D USB-C 插头走廊、通孔顶针 0 钢网、IC EP `50%–70%` 田字格分窗、过孔退出 `GTS/GBS` 阻焊窗与 `L4` `mirror=false`）。

## 未发布（2026-12-23）

- 新增 `references/design-pitfalls.md`：汇总实测原理图设计正确性反例与计算边界（栅极内阻分压、PTC 温度降额/总负载、USB 防倒灌、低边保护参考地、TVS 钳位 vs 绝对最大、库属性/MPN 与手册冲突、ERC 引脚冲突矩阵覆盖）。
- `SKILL.md` Phase 2 增加设计正确性反例复核步骤与完成项；`references/README.md` 登记新参考文档。
