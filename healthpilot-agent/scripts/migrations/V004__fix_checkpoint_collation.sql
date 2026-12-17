-- 修复 LangGraph MySQL Checkpointer 排序规则冲突
-- 适用于 MySQL 8.0
--
-- JSON_TABLE 动态生成的 utf8mb4 字段使用
-- utf8mb4_0900_ai_ci 排序规则。
--
-- 统一 LangGraph 管理的数据表排序规则，
-- 避免关联查询出现 MySQL 1267 错误。
--
-- 项目自定义的三张持久化表继续使用 utf8mb4_bin。
--
-- 需要使用数据库迁移账号执行。
-- 已存在重要数据时，应先进行备份。

USE healthpilot_agent;

ALTER DATABASE healthpilot_agent
CHARACTER SET utf8mb4
COLLATE utf8mb4_0900_ai_ci;

ALTER TABLE checkpoints
CONVERT TO CHARACTER SET utf8mb4
COLLATE utf8mb4_0900_ai_ci;

ALTER TABLE checkpoint_blobs
CONVERT TO CHARACTER SET utf8mb4
COLLATE utf8mb4_0900_ai_ci;

ALTER TABLE checkpoint_writes
CONVERT TO CHARACTER SET utf8mb4
COLLATE utf8mb4_0900_ai_ci;

ALTER TABLE checkpoint_migrations
DEFAULT CHARACTER SET utf8mb4
COLLATE utf8mb4_0900_ai_ci;