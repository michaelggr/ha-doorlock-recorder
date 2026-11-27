"""大门锁云录像集成.

通过小米云事件接口拉取门锁猫眼录像, 本地归档并保留 N 天, 提供浏览页与状态实体.
"""

from __future__ import annotations

import asyncio
import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    CONF_EVENT_ENTITIES, DOMAIN, PLATFORMS, SERVICE_DRY_RUN, SERVICE_SYNC,
)
from .coordinator import DoorlockCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """从配置条目初始化集成."""
    coordinator = DoorlockCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # 注册手动同步服务 (只在首个条目注册一次)
    if not hass.services.has_service(DOMAIN, SERVICE_SYNC):
        _register_services(hass)

    # 门锁事件触发同步 (延迟等云端上传完成)
    entities = entry.data.get(CONF_EVENT_ENTITIES) or []
    if entities:
        entry.async_on_unload(
            async_track_state_change_event(hass, entities, _make_event_handler(hass))
        )

    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


def _make_event_handler(hass: HomeAssistant):
    """构造事件回调: 门锁事件变化时延迟 30 秒触发同步 (节流避免重复)."""
    pending: asyncio.TimerHandle | None = None

    @callback
    def handler(event) -> None:
        nonlocal pending
        if pending:
            pending.cancel()
        coordinators = list(hass.data.get(DOMAIN, {}).values())

        async def _run() -> None:
            for coord in coordinators:
                await coord.async_request_refresh()

        pending = hass.loop.call_later(30, lambda: hass.async_create_task(_run()))

    return handler


def _register_services(hass: HomeAssistant) -> None:
    """注册 sync / dry_run 服务."""
    async def _handle(call: ServiceCall) -> None:
        coordinators = list(hass.data.get(DOMAIN, {}).values())
        dry = call.service == SERVICE_DRY_RUN
        for coord in coordinators:
            try:
                result = await coord.async_sync(dry_run=dry)
                _LOGGER.info("手动%s完成: %s", "检查" if dry else "同步", result)
            except Exception as err:  # noqa: BLE001
                _LOGGER.error("手动同步失败: %s", err)

    hass.services.async_register(DOMAIN, SERVICE_SYNC, _handle, schema=vol.Schema({}))
    hass.services.async_register(DOMAIN, SERVICE_DRY_RUN, _handle, schema=vol.Schema({}))


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """配置变更后重载."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """卸载集成."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded
