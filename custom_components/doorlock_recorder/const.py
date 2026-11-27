"""大门锁云录像集成 - 常量定义."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "doorlock_recorder"
PLATFORMS = [Platform.SENSOR]

# 配置键
CONF_LOCK_DID = "lock_did"
CONF_LOCK_MODEL = "lock_model"
CONF_LIMIT = "limit"
CONF_RETAIN_DAYS = "retain_days"
CONF_INTERVAL = "interval_minutes"
CONF_EVENT_ENTITIES = "event_entities"

# 默认值 (门锁 DID 必须由使用者在配置流程中填写)
DEFAULT_LOCK_DID = ""
DEFAULT_LOCK_MODEL = "xiaomi.lock.s1"
DEFAULT_LIMIT = 15
DEFAULT_RETAIN_DAYS = 31
DEFAULT_INTERVAL = 30

# 服务名
SERVICE_SYNC = "sync"
SERVICE_DRY_RUN = "dry_run"

# 路径
WWW_DIR = "/config/www"
OUTPUT_DIR = f"{WWW_DIR}/doorlock_records"
AUTH_GLOB = "/config/.storage/xiaomi_miot/auth-*.json"
FFMPEG = "ffmpeg"

# 小米云接口
SMARTCAMERA_HOST = "business.smartcamera.api.io.mi.com"
API_EVENTLIST = "common/app/get/eventlist"
API_M3U8 = "common/app/m3u8"

# 事件类型中文名
EVENT_TYPE_ZH = {
    "Pass": "经过", "Stay": "停留", "Bell": "按门铃", "Doorbell": "门铃",
    "FingerPrintUnlock": "指纹解锁", "UnlockFromInside": "室内解锁",
    "Someone": "有人", "Motion": "移动侦测", "Pass-Stay": "有人停留",
}

# 默认事件触发实体列表为空: 使用者按需填写自己门锁生成的 event.* 实体
DEFAULT_EVENT_ENTITIES: list[str] = []
