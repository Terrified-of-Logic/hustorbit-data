# 学业培养方案数据

`data/hust/index.json` 中已归档的 2026 级培养方案已拆成 166 份可独立读取的方案 JSON，覆盖 41 个学院、148 份四年制、16 份五年制、1 份六年制（MBBS）和 1 份八年制（临床医学）。每份方案保留身份、学分要求、模块课程、选修组、集中实践、课外学分、互认/重复计入条款和三套来源页码。

## 入口

| 文件 | 用途 |
| --- | --- |
| `curricula/<学院>/<id>.json` | 单份方案版本，字段见 [schema-v2.md](schema-v2.md) |
| `bundle.json` | 全部 166 份方案的 v2 合并文件 |
| `bundle-v1.json` | 现有后端可导入的 v1 投影，146 份，只含 4 年制/学期 ≤ 8/结构完整的已发布方案 |
| `index.json` / `coverage.csv` | 覆盖清单：学院、专业、代码、方向、学制、文件、页码、计数、核对状态 |
| `validation-report.json` | 逐方案校验结果 |
| `physics-pilot.json` | 2026-12 物理普通班试点，保留作历史基线 |

按学院、专业、入学年级、班型匹配用 `bundle.json` 顶层的 `college`、`major`、`effectiveFrom`、`direction`；学期上限用 `maxSemester`（4 年制 8、5 年制 10、6 年制 12、8 年制 16）；按课程代码匹配已修课程用 `modules[].courses[].code`，缺代码课程用 `courseKey`；按模块算缺口用 `modules[].requiredCredits`，`electiveGroups` 和 `practice` 只是明细视图，不重复加总。

## 覆盖

| 指标 | 数量 |
| --- | ---: |
| 已转换方案 | 166 |
| 自动核对通过 / 已发布 | 163 |
| 待核对 | 3 |
| v1 后端可导入 | 146 |
| 学院 | 41 |
| 四年制 / 五年制 / 六年制 / 八年制 | 148 / 16 / 1 / 1 |

`data/hust/index.json` 有 177 条 `kind=plan` 记录：166 条是单专业方案；其余 11 条不计入方案数——6 份校级分册、1 份计算机学院院级合册是来源合册，4 份环境学院“学院发布版”与对应校级分册摘编课程行逐条相同，以校级分册摘编为准。环境 4 份重复版本已核对课程代码/名称/学分一致。

163 份方案通过身份、文件 SHA-256、三套页码、课程代码、学期范围、模块学分闭合、选修引用、实践引用和重复计入检查。每份方案还执行模块课程表与“教学进程学期计划表”的交叉核对，`crossCheck.semesterPlan` 记录匹配/补全/冲突数；学期或学分口径冲突作为 warning 保留在 `review.issues`，不静默覆盖。3 份 `pending_review` 是 PDF 自身或目录层面的待核对项，仍保留在 `bundle.json`，不进入 `bundle-v1.json`：

| 方案 | 待核对事项 | PDF 页（拆分 / 印刷 / 原分册） |
| --- | --- | --- |
| 临床医学（五年制中德实验班） | `BMS1012` 重复用于人体形态学Ⅱ、人体功能学、生物化学；`CLS0062` 重复用于神经及精神系统、心血管系统；专业选修/个性化表未列学期 | 7 / 61 / 65；8 / 62 / 66；9 / 63 / 67；11 / 65 / 69 |
| 工业工程 | 汇总表各行学分之和 161.5，与“合计”159.5 不一致 | 2 / 107 / 111 |
| 环境科学与工程类（智慧环境启明实验班） | 汇总表含环工/给排水/建环方向备选行，模块合计 130 与总计 160 不直接相等；专业目录未匹配到该班官方代码；核心选修 30 学分未在汇总表单列 | 3 / 207 / 211；9 / 213 / 217；1 / 205 / 209 |

完整逐条问题与页码见 `validation-report.json` 和每份方案的 `review.issues`。

## 页码与来源

每份方案区分：

- **原分册 PDF 页码**：`source.volumePdfPages`，如理科分册 PDF 83–97；
- **印刷页码**：`source.printedPages`，页脚 `·79·` 一类；
- **拆分后 PDF 页码**：`source.localPdfPages`，单份 PDF 的 1–15。

`source.pageMap` 给出逐页对应；`keyPages` 给出学制、课内学分、课外学分、教学进程表、学期计划表的起始页；模块和课程另有 `sourcePageRefs`。官方发布页和仓库 PDF 路径、SHA-256 在 `sourceUrl`、`file`、`source` 中。

## 构建与校验

```bash
python3 data/academic/scripts/build_academic.py
python3 data/academic/scripts/validate_academic.py
```

构建依赖 Python 3.10+ 和 poppler `pdftotext`，从 `data/hust/index.json`、各学院 `sources.json` 和拆分后的 PDF 重新生成全部文件；ID、顺序和页码映射是确定性的。校验不依赖 PDF 解析，只读 JSON 和 PDF 哈希，退出码 0 表示没有未声明错误。

## 后端

现有后端可直接导入 `bundle-v1.json`（已在临时副本中跑通 `import-academic`，146 份方案）。`bundle.json` 的 v2 字段（长学制、课外学分、嵌套选修、来源页码、`review`）需要同步 `internal/academic/types.go`、`ReadBundle`/`Validate` 和课程学期上限；具体改动见 [schema-v2.md](schema-v2.md) 的“v1 兼容与后端改动”。当前后端 HEAD 另有 `internal/server/ai.go:61` 的无关编译错误，导入前需先修复。

## 历史试点

`physics-pilot.json` 保留了 2026-12 的物理普通班试点（160 学分、96 条有代码课程、3 个选修组、9 个必修集中实践）。新数据中对应方案 ID 为 `cur-2026-070201-7a55-standard`，结构已按 v2 重建，二者可用于回归对照。

## 推免规则

各学院核实后的实施细则放在 `policies/`，构建时与物理学院试点一起进入两个目录包。保留实际适用毕业届别和官方来源。计算机学院 2027 届的资料暂用于 2028–2030 届参考，适用期限记录在 `referenceThrough`。给赛事绑定加分条目时，用 `data/competitions` 的稳定赛事 ID，并核对具体比赛与赛段。

## 2023–2025 级培养方案（历史年级）

`bundle-2023-2025.json` 收录 2023–2025 级本科培养方案 **504 份**，供后端 `import-academic` 直接导入，用于按入学年级匹配培养方案进度：

| 年级 | 方案数 | 非医科 | 医科 | 学院 |
| --- | ---: | ---: | ---: | ---: |
| 2023 级 | 168 | 142 | 26 | 41 |
| 2024 级 | 168 | 142 | 26 | 41 |
| 2025 级 | 168 | 141 | 27 | 41 |

- 来源：本科生院 2023 版 <https://ugs.hust.edu.cn/info/1146/5663.htm>、2024 版 <https://ugs.hust.edu.cn/info/1146/6534.htm>、2025 版 <https://ugs.hust.edu.cn/info/1146/7142.htm> 的校级分册（电气信息、机械、理科、土建环、文科、医科）；2025 医科另用学院单行本核对。
- 结构：schemaVersion 2，与 2026 级 `bundle.json` 同字段（`college`、`major`、`effectiveFrom`、`direction`、`modules[].courses[]`、`maxSemester`）。`version` 为「2023 级 / 2024 级 / 2025 级」，`effectiveFrom` 为入学年份。
- 课程表按「教学进程计划表」逐门解析（2023–2024 分册为中英双语版式，按表格边框定列）；医科 2024 医科分册 PDF 文本层缺 ToUnicode，先按字体 GID 与字形轮廓匹配重建文本层再解析。
- 已知口径：2024 级临床医学（八年制）正文最低课内学分 233.75 与汇总表合计 231.25 不一致，取汇总表并保留 `review.issues`；2023 级临床医学（八年制）汇总表集中实践含「科学研究（博士论文、论文答辩，含二级专科实习）150 周 75 学分」，计划表未列该行，以合成课程补足；少数无代码选修占位行按 `MEDX` 前缀生成合成代码。

```bash
hustorbit-backend import-academic data/academic/bundle-2023-2025.json
```
