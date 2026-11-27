# Changelog

## 1.0.1

- 修复 HA 2026 中配置向导返回 500：`event_entities` 字段改用 `TextSelector`，避免裸 `[str]` schema 无法序列化。

## 1.0.0

- 首个 HACS 版本。
- 支持通过 xiaomi_miot 凭证拉取小米智能门锁/猫眼云事件录像。
- HLS 解密 + ffmpeg 拼接、按日期归档、N 天自动清理。
- 配置流程、选项页、6 个传感器、2 个服务、在线浏览页。
