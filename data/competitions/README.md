# 竞赛样本

每个 JSON 文件对应一届公开赛事，或一项已公开列入学院认定、具体届次待核实的赛事。文件名使用 `<edition_id>.json`。同一赛事跨届共用 `competition_id`，各届使用不同的 `edition_id`。本目录与 `data/hust/` 的学院推免资料并列，未来可通过 `competition_id` 关联学院认定。

## 学院认定名录

- 已核实加分出处但当前届次待核实的赛事使用稳定的 `<competition_id>-catalog`，届次名称填“届次待核实”，省略 `edition_year`。具体报名时间及参赛资格以当届公告为准。
- `recognitions` 中只收录适用于该学院、毕业届别和所列专业的条款。国家级、区域或省级、校内选拔等赛段条件按原文填写。
- 首次核实名录条目的届次时，可在原 `-catalog` 记录补充年份、规则和窗口，保留原 ID 及学院认定来源。之后的新一届使用新的 `edition_id`，继续沿用 `competition_id`。

## 维护约定

- `publication_status` 支持 `published`、`cancelled`、`withdrawn`。取消或下线时提交明确状态。保留稳定 ID。
- `level` 与报名窗口的 `scope` 使用 `campus`、`provincial`、`national`、`international`，窗口还支持 `regional`。通过 `entry: true` 标出访客从头报名的入口。后续获推荐队伍才能办理的窗口用 `entry: false`。
- `track_id` 可省略，表示适用全场。各窗口通过 `source_id` 引用同文件中的官方公告。核验状态为 `verified`、`unconfirmed` 或 `conflict`。确认关键字段后更新 `verified_on`。
- 日期使用 `YYYY-MM-DD`，表示北京时间的自然日。仅公告日期的截止日期使用日粒度。精确时刻使用带时区的 RFC 3339。公告中的 24:00 规范化为次日 00:00，原文口径通过 `deadline_note` 保留。缺失的时间留空。
- 样本的覆盖范围以文件中列出的赛道和公告为准。报名状态随查询时间变化。
- `eligible_grades` 用于大一至大四的资格筛选。已核实允许各年级在校本科生报名时填四个年级。因专业、毕业届别、身份或赛道而异的附加条件写入 `eligibility`，只有公告支持明确的年级范围时才写入筛选字段。
- 华科报名入口使用华科通知或全国统一通知。其他高校公告可以补证全国赛制，校内选拔时间按公告所属学校区分。赛程尚未公布到具体日期时，在说明中保留时间范围。

导入命令和接口见 [Hustorbit 后端](https://github.com/Terrified-of-Logic/hustorbit-backend)。
