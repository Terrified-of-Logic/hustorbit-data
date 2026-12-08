# 竞赛样本

每个 JSON 文件对应一届公开赛事。文件名使用 `<edition_id>.json`。同一赛事跨届共用 `competition_id`，各届使用不同的 `edition_id`。本目录与 `data/hust/` 的学院推免资料并列，未来可通过 `competition_id` 关联学院认定。

## 维护约定

- `publication_status` 支持 `published`、`cancelled`、`withdrawn`。取消或下线时提交明确状态。保留稳定 ID。
- `level` 与报名窗口的 `scope` 使用 `campus`、`provincial`、`national`、`international`，窗口还支持 `regional`。通过 `entry: true` 标出访客从头报名的入口。后续获推荐队伍才能办理的窗口用 `entry: false`。
- `track_id` 可省略，表示适用全场。各窗口通过 `source_id` 引用同文件中的官方公告。核验状态为 `verified`、`unconfirmed` 或 `conflict`。确认关键字段后更新 `verified_on`。
- 日期使用 `YYYY-MM-DD`，表示北京时间的自然日。仅公告日期的截止日期使用日粒度。精确时刻使用带时区的 RFC 3339。公告中的 24:00 规范化为次日 00:00，原文口径通过 `deadline_note` 保留。缺失的时间留空。
- 样本的覆盖范围以文件中列出的赛道和公告为准。报名状态随查询时间变化。

导入命令和接口见 [Hustorbit 后端](https://github.com/Terrified-of-Logic/hustorbit-backend)。
