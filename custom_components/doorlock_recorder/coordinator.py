"""大门锁云录像集成 - 数据协调器."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_INTERVAL, CONF_LIMIT, CONF_LOCK_DID, CONF_LOCK_MODEL,
    CONF_RETAIN_DAYS, DOMAIN,
)
from .recorder import DoorlockRecorder, RecorderError

_LOGGER = logging.getLogger(__name__)


class DoorlockCoordinator(DataUpdateCoordinator):
    """定时同步门锁录像的协调器 (阻塞逻辑放线程池)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.recorder = DoorlockRecorder(
            lock_did=entry.data[CONF_LOCK_DID],
            lock_model=entry.data[CONF_LOCK_MODEL],
            limit=entry.data[CONF_LIMIT],
            retain_days=entry.data[CONF_RETAIN_DAYS],
        )
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=entry.data[CONF_INTERVAL]),
        )

    async def _async_update_data(self) -> dict:
        """定时拉取: 同步阻塞操作丢线程池, 避免卡住事件循环."""
        try:
            return await self.hass.async_add_executor_job(self.recorder.sync)
        except RecorderError as err:
            raise UpdateFailed(str(err)) from err

    async def async_sync(self, dry_run: bool = False) -> dict:
        """供服务调用: 手动触发一次同步, 并刷新实体状态."""
        result = await self.hass.async_add_executor_job(self.recorder.sync, dry_run)
        if not dry_run:
            self.async_set_updated_data(result)
        return result
