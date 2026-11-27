# 大门锁云录像 (Doorlock Recorder)

一个 Home Assistant 自定义集成：通过小米云事件接口拉取**智能门锁 / 猫眼**的事件录像，解密后保存为本地 MP4，按日期归档、自动清理，并提供在线浏览页和状态传感器。

> 本项目为个人使用而写，非小米官方项目。仅在你自己的 HA 环境中处理你有权访问的录像。

## 功能

- 复用 `xiaomi_miot` 已登录的小米凭证，调用 smartcamera 云接口获取事件列表和加密 HLS 录像。
- 下载 m3u8 + AES-128 分片，解密后用 `ffmpeg` 无损拼接为单个 MP4。
- 按 `YYYY-MM-DD` 日期目录归档，自动删除超过保留天数的录像。
- 每次同步后重建浏览页 `index.html`，按日期分组、可直接在线播放。
- 定时轮询（默认 30 分钟）+ 门锁事件触发（延迟 30 秒，避免云端尚未上传完成）。
- 提供 6 个状态传感器和 2 个手动服务。
- 支持在设置 → 设备与服务中配置多个门锁（每个 DID 一个条目）。

## 前置条件

1. Home Assistant 2024.1.0 或更新版本。
2. 已通过 HACS 安装并登录 **Xiaomi Miot Auto** (`xiaomi_miot`) 集成，且凭证文件可用：
   `/config/.storage/xiaomi_miot/auth-*.json`
   本集成直接复用该凭证，不需要你再次输入小米账号密码。
3. 系统 PATH 中存在 `ffmpeg` 命令（HA OS 可安装 **ffmpeg** 加载项或使用带 ffmpeg 的容器）。
4. `requests`、`cryptography` 由 HA 核心提供，无需额外安装。

## 安装

### HACS（推荐）

1. HACS → 右上角三个点 → **自定义存储库**。
2. 输入仓库地址：`https://github.com/michaelggr/ha-doorlock-recorder`
3. 类别选择 **Integration（集成）**，添加。
4. 在 HACS 列表中找到 **Doorlock Recorder**，点击下载并安装。
5. 重启 Home Assistant。

### 手动安装

把本仓库的 `custom_components/doorlock_recorder` 目录复制到 HA 配置目录的 `custom_components/` 下，然后重启 HA。

## 配置

设置 → 设备与服务 → 添加集成 → 搜索 **大门锁云录像 / Doorlock Recorder**。

| 参数 | 说明 |
|---|---|
| 门锁 DID | 必填。可在 xiaomi_miot 设备实体属性中查看，或从事件实体 ID `event.xiaomi_cn_<DID>_...` 中提取数字部分 |
| 门锁型号 | 例如 `xiaomi.lock.s1`（大多数米家智能门锁猫眼适用） |
| 每次检查的事件数 | 默认 15，最大 100 |
| 录像保留天数 | 默认 31 天，超期目录在每次同步时删除 |
| 同步间隔（分钟） | 默认 30 |
| 事件触发实体 | 可选。填写该门锁产生的 `event.*` 实体，事件发生后 30 秒触发一次同步；留空则只按间隔定时同步 |

配置完成后，选项页面可修改「每次检查的事件数 / 保留天数 / 同步间隔」。如需更换 DID 或型号，请删除该条目后重新添加。

## 使用

### 浏览录像

同步后访问：

```
http://<你的HA地址>:8123/local/doorlock_records/index.html
```

也可以在 Lovelace 里加一个 iframe 卡片：

```yaml
type: iframe
url: /local/doorlock_records/index.html
aspect_ratio: 75%
```

### 服务

```yaml
# 立即同步（下载新录像 + 清理超期）
action: doorlock_recorder.sync

# 只检查云端事件，不下载（排查用）
action: doorlock_recorder.dry_run
```

### 传感器

每个录像条目会生成：`录像总数`、`本次新增`、`本次清理`、`云端事件`、`保留天数`、`最后同步`。

## 文件位置

- 录像：`/config/www/doorlock_records/YYYY-MM-DD/*.mp4`
- 索引：`/config/www/doorlock_records/index.json`
- 浏览页：`/config/www/doorlock_records/index.html`

删除整个 `doorlock_records` 目录并重新同步即可全量重建。

## 常见问题

**同步失败提示「未找到 xiaomi_miot 凭证」**：先安装并登录 Xiaomi Miot Auto 集成，确认 `.storage/xiaomi_miot/auth-*.json` 存在。

**没有下载到录像**：先用 `doorlock_recorder.dry_run` 检查云端事件；确认门锁已开启云录像、事件在最近 7 天内、DID 和型号正确。

**ffmpeg 拼接失败**：确认 `ffmpeg` 可在 HA 环境中执行；单个分片损坏时会跳过该事件，不影响其他录像。

**事件触发没反应**：事件实体填写的是 HA 中 `event.*` 实体的完整 entity_id，多个实体以列表形式提供；不填也能靠定时同步工作。

## 许可证

MIT
