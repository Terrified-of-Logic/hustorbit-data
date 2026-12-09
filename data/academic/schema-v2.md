# 培养方案 JSON v2

本目录把 `data/hust/index.json` 中已归档的 2026 级培养方案拆成“一份方案一个文件”，并生成可合并导入的后端 bundle。`schemaVersion: 1` 是现有后端的兼容投影；`schemaVersion: 2` 是完整数据，增加长学制、课外学分、嵌套选修条件、来源页码和核对状态。

## 目录

| 路径 | 用途 |
| --- | --- |
| `curricula/<学院>/<id>.json` | 单个方案版本，内容为 `{schemaVersion:2, curricula:[...], policies:[]}` |
| `bundle.json` | 全部 166 份方案的 v2 合并文件 |
| `bundle-v1.json` | 现有后端可直接导入的 v1 投影，只含结构完整、4 年制、学期不超过 8 的方案 |
| `index.json` | 覆盖清单：ID、学院、专业、代码、方向、学制、文件、页码、模块/课程计数、核对状态 |
| `validation-report.json` | 最近一次校验的逐方案结果 |
| `physics-pilot.json` | 2026-12 的物理普通班试点，保留作历史基线；新数据以 `curricula/` 为准 |

## 稳定 ID

```
cur-<入学年级>-<专业代码或X+哈希>-<学院哈希4位>-<standard|vNN>[-序号]
```

- 专业代码来自学院 `sources.json` 的 `plan_major_records`。目录没有该专业时，`majorCode` 为 `null`、`majorCodeStatus` 为 `not_published`，ID 使用 `X` 加专业名 SHA-1 前 5 位。
- `standard` 表示方案名与专业名相同；同一专业下的实验班/方向按名称排序编号 `v01`、`v02`，不随年级改名。
- 同一专业代码在不同学院出现时，学院哈希保证唯一；极端冲突再加 `-2` 后缀。

## 页码口径

每份方案同时保留三套页码，避免把“拆分 PDF 第 4 页”误当成“印刷页 82”或“原分册第 86 页”：

```json
"source": {
  "volumePdfPages": {"start": 83, "end": 97},
  "printedPages":  {"start": 79, "end": 93},
  "localPdfPages": {"start": 1,  "end": 15},
  "pageMap": {
    "local":   [1, 2, 3],
    "printed": [79, 80, 81],
    "volume":  [83, 84, 85]
  }
}
```

- **原分册 PDF 页码**：`volumePdfPages` / `pageMap.volume`，指 `data/hust/校级文件/.../2026级培养方案-XX分册（定稿）.pdf` 的实际页。
- **印刷页码**：`printedPages` / `pageMap.printed`，指页脚 `·79·` 一类页码；8 年制等方案从第 1 页重新起编。
- **拆分后 PDF 页码**：`localPdfPages` / `pageMap.local`，指 `curricula` 对应单份 PDF 的页序，从 1 开始。

`keyPages` 给出学制、课内学分、课外学分、教学进程表、学期计划表的起始页；模块和课程另有 `sourcePageRefs`（单个对象或区间）。`file.pages` 是给旧前端/人读的摘要字符串。

## 顶层字段

| 字段 | 说明 |
| --- | --- |
| `id` | 稳定方案 ID，见上 |
| `college` / `major` | 学院、专业名 |
| `majorCode` / `majorCodeStatus` | 官方专业代码；`official` 或 `not_published` |
| `version` | `2026 级` |
| `effectiveFrom` | 入学年级，2026 |
| `direction` | 班型/方向，普通班、强基计划实验班、八年制、MBBS、国际学生等 |
| `programTitle` | 原 PDF 方案名，用于区分同一专业的不同版本 |
| `durationYears` / `maxSemester` / `undergraduateYears` / `maxDurationYears` | 总修业年限、课程学期上限、本科阶段年限、最长年限；8 年制为 8/16/5，MBBS 为 6/12/6 |
| `degree` / `degrees` / `degreeLevel` | 授予学位；8 年制同时保留医学学士与临床医学博士专业学位 |
| `status` | `published` 或 `pending_review`；只有已发布方案会进入后端查询结果 |
| `sourceUrl` / `file` / `source` | 官方发布页、仓库 PDF、SHA-256 与三套页码 |
| `creditRequirements` | 总学分、学分口径、汇总表变体、记账标志 |
| `modules` | 课内模块及课程，主口径为本科阶段/第一变体 |
| `electiveGroups` | 选修组、选项、子组、约束；是模块的视图，不额外加分 |
| `practice` | 集中实践明细；是 `practice` 模块的视图，不额外加分 |
| `extracurricular` | 课外必修、课外选修最低学分、活动/条件原文行 |
| `substitutions` / `recognitionRules` | 明示替代关系与互认/不重复计入条款 |
| `review` | 机器核对状态、问题列表、核对日期 |
| `additionalRequirements` | 无法归入上述结构的总要求文字 |

## 学分与记账

`creditRequirements`：

```json
{
  "totalMinCredits": 160,
  "totalSource": "credit_summary",
  "sourcePageRefs": {"local": 1, "printed": 79, "volume": 83},
  "variants": [
    {"id": "primary", "label": "本科阶段", "totalMinCredits": 160,
     "modules": [{"category": "素质教育基础课程", "moduleKey": "general",
                  "nature": "必修", "credits": 28, "hours": 528}]}
  ],
  "accounting": {
    "moduleCreditSum": 160,
    "electiveGroupsAreViews": true,
    "practiceIncludedInModules": true,
    "extracurricularExcludedFromTotal": true,
    "crossListedCourses": 0
  }
}
```

不变式：

1. `sum(modules[].requiredCredits) == accounting.moduleCreditSum`。
2. 正常情况下 `moduleCreditSum == totalMinCredits`；方向备选行或 PDF 自身合计冲突时允许不等，但必须带 `credit_sum_mismatch` / `credit_sum_alternatives` 问题并置 `pending_review`。
3. `electiveGroups[].minCredits` 是模块内的最低选修学分，不再次加到总学分。
4. `practice[]` 与 `practice` 模块是同一批课程的两个视图，不重复加总；实践模块的学分只通过 `modules[].requiredCredits` 计入一次。
5. `extracurricular` 的 10 学分必修、4/8/16 学分选修另计，不进入 `totalMinCredits`。
6. 8 年制把“申请学士学位”和“申请博士学位”的汇总表放进 `variants`；`modules`/`totalMinCredits` 取本科阶段变体，博士阶段以 `variants` 保留。
7. 同一 `courseKey` 出现在多个模块时，只有一个模块计入学分；其余课程带 `crossListed: true` 和 `primaryModuleId`。`accounting.crossListedCourses` 记录数量。

模块字段：

| 字段 | 说明 |
| --- | --- |
| `id` | `general-required`、`general-electives`、`discipline`、`discipline-electives`、`core`、`core-electives`、`professional-required`、`professional-electives`、`bridging-electives`、`practice`、`practice-electives`、`personal` |
| `name` | 中文模块名 |
| `requirementType` | `required` 或 `elective` |
| `requiredCredits` | 该模块计入总学分的最低学分；选修模块也放在这里，以兼容 v1 的单一学分字段 |
| `electiveMinCredits` | 选修模块内部的最低选修学分；必修模块为 0 |
| `totalMinCredits` | 必修 + 选修最低要求 |
| `creditSource` | `summary`（汇总表）、`detail`（模块明细）、`course_sum`、`options_only` |
| `courses` | 课程数组 |
| `sourcePages` / `sourcePageRefs` | 模块课程/要求对应页码 |

课程字段：

| 字段 | 说明 |
| --- | --- |
| `code` | 官方课程代码；支持字母+数字（`MAX0003`）和 7–10 位纯数字（`510111007`）；原文未给时为 `null` |
| `name` | 课程名；已清理表格中的“必修/学位课程”等串列文字 |
| `credits` | 学分 |
| `semester` / `semesterEnd` | 建议学期/学期范围；原文未列时为 `null` |
| `semesterList` | 原文写 `2,4,6` 这类离散学期时保留数组；此时 `semester=min`、`semesterEnd=max` |
| `semesterStatus` | `published` 或 `not_published`；后者表示该选修表没有学期列 |
| `semesterSource` | `semester_plan` 表示学期由学期计划表补全；模块表有值时省略 |
| `nature` | 必修、选修、限选、任选；缺失时按模块性质推断 |
| `courseKey` | 匹配键；官方代码正常等于 `code`，缺代码为 `uncoded:<module>:<n>`，代码冲突为 `CODE#2` |
| `codeStatus` | `official`、`missing`、`conflicting` |
| `hours` | 原表学时/周数字符串数组；保留 `2w`、`34w` 等原样 |
| `codeConflict` / `nameNote` | 代码冲突或同代码异名时的人工核对提示 |
| `crossListed` / `primaryModuleId` | 同一课程同时出现在多个模块时，次模块标记为视图，主模块保留计数归属；避免匹配时重复计入 |
| `sourcePageRefs` | 该课程所在页 |

`electiveGroups`：

```json
{
  "id": "general-electives",
  "name": "素质教育基础选修",
  "minCredits": 10,
  "options": [],
  "optionKeys": [],
  "constraints": [
    {"type": "min_credits_in_category", "category": "思政选择性必修", "minCredits": 2},
    {"type": "min_credits_in_category", "category": "美育", "minCredits": 2}
  ],
  "subgroups": [
    {"id": "a", "name": "A组（建筑学专业选修课程）", "minCredits": 6, "options": ["AUP6141"]}
  ],
  "note": "原表未列具体课程代码。..."
}
```

- `options` 是可直接按课程代码匹配的选项；没有代码的通识/个性化选项为空，用 `note` 与 `constraints` 表达。
- `subgroups` 保留 A/B 组、方向组等嵌套条件；子组选项必须是父组选项的子集。
- `minCredits` 只表示该组最低学分，不代表选项学分之和。

`extracurricular`：

| 字段 | 说明 |
| --- | --- |
| `requiredCredits` | 课外必修总学分，通常 10 |
| `unparsedRequiredCredits` | 原表总计与可结构化课程之和的差额；非 0 表示有表格行未拆分 |
| `electiveMinCredits` | 课外选修最低学分；原文“无”时为 0 |
| `requiredCourses` | 可结构化的课外必修课程（名称、学期、学分、学时、页码） |
| `activityLines` | 课外活动/竞赛/论文等原文行及页码；不强行编造学分 |
| `sourcePages` / `sourcePageRefs` | 课外章节页范围及三套页码 |

## 学期表交叉核对

`crossCheck.semesterPlan` 记录模块课程表与“教学进程学期计划表”的核对结果：

```json
"crossCheck": {
  "semesterPlan": {
    "matchedCourses": 96,
    "filledSemesters": 0,
    "semesterMismatches": 0,
    "extraInSemesterPlan": 0
  }
}
```

模块表是课程/学分的权威来源；学期计划表只用于补全缺失学期和报告冲突，不新增课程。冲突写入 `review.issues` 的 `semester_plan_mismatch`、`semester_credit_mismatch`、`semester_plan_extra`，并带页码。学期计划中多学期持续课程（如 `2,4,6`）按 `semesterList` 比较。

`review`：

```json
{
  "status": "machine_verified",
  "checkedAt": "2026-12-09",
  "checks": {
    "identity": true, "sourceHash": true, "pageRefs": true,
    "courseKeys": true, "electiveRefs": true,
    "semesterRanges": true, "creditReconciliation": true
  },
  "issues": [
    {"code": "module_semester_missing", "severity": "warning",
     "message": "...", "sourcePageRefs": {"local": 9, "printed": 63, "volume": 67}}
  ]
}
```

- `machine_verified`：结构、学分、引用、页码、哈希均通过自动校验，没有 error 级问题。
- `needs_review`：存在 PDF 自身冲突、汇总表不一致、代码冲突或长学制投影限制。
- `status: pending_review` 的方案仍保留在 `bundle.json`，但不进入 `bundle-v1.json`，后端查询也不会返回（现有查询只取 `published`）。

## v1 兼容与后端改动

`bundle-v1.json` 只使用现有 `internal/academic/types.go` 的字段，已验证可被现有导入器读取（146 份方案）。它丢弃：

- 5/6/8 年制或任何课程学期 > 8 的方案；
- 缺课程代码、代码冲突、模块学分不闭合的方案；
- 课外学分、嵌套选修、来源页码、核对问题等 v2 字段。

`bundle.json` 需要后端同步以下改动：

1. `ReadBundle` 接受 `schemaVersion: 2`；`DisallowUnknownFields` 要么移除，要么补齐下列字段。
2. `Curriculum` 增加 `majorCode`、`majorCodeStatus`、`programTitle`、`durationYears`、`maxSemester`、`maxDurationYears`、`undergraduateYears`、`degree`、`degrees`、`degreeLevel`、`source`、`keyPages`、`creditRequirements`、`recognitionRules`、`extracurricular`、`review`。
3. `Course` 增加 `semesterStatus`、`nature`、`courseKey`、`codeStatus`、`hours`、`codeConflict`、`nameNote`、`sourcePageRefs`；`code` 允许 `null`；`semester` 允许 `null`，上限至少 16。
4. `Module` 增加 `requirementType`、`electiveMinCredits`、`totalMinCredits`、`creditSource`、`sourcePageRefs`。
5. `ElectiveGroup` 增加 `optionKeys`、`subgroups`、`constraints`、`sourcePageRefs`。
6. `Practice` 增加 `code`、`courseKey`、`moduleId`、`nature`、`sourcePageRefs`；`semester` 允许 `null`，上限至少 16。
7. `SourceFile` 的 `pages` 字符串保留；结构化页码从 `source`/`sourcePageRefs` 读取。
8. 导入器校验放宽：`semester <= 8` 改为按 `maxSemester`（4 年制 8、5 年制 10、6 年制 12、8 年制 16）；允许模块 `requiredCredits == 0` 的选项组；允许 `code == null` 的课程；允许 `status: pending_review`（现有枚举已支持）。
9. 前端匹配逻辑：按 `college + major + effectiveFrom + direction` 选择；课程按 `courseKey` 优先、`code` 次之；缺代码课程用规范化名称 + 模块范围匹配。学分缺口按 `modules[].requiredCredits` 汇总，`electiveGroups`/`practice` 仅作明细视图，避免重复计入。

当前后端 HEAD 还有一个与本数据无关的编译错误：`internal/server/ai.go:61` 调用 `SaveAISettings` 少一个参数。v1 导入验证是在临时副本中补上该参数后完成的；同步数据前需先修复该编译错误。

## 构建与校验

```bash
python3 data/academic/scripts/build_academic.py
python3 data/academic/scripts/validate_academic.py
```

依赖：Python 3.10+、poppler `pdftotext`（带 `-bbox-layout`）。构建是确定性的：同一 `index.json`/PDF 会得到相同 ID、顺序和 JSON 内容。校验退出码 0 表示没有未声明错误；逐方案问题见 `validation-report.json`。
