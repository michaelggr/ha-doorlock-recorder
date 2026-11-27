"""大门锁云录像集成 - 状态传感器."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DoorlockCoordinator

# (key, 名称, 图标, 单位)
SENSORS = [
    ("total_videos", "录像总数", "mdi:video", "个"),
    ("new_videos", "本次新增", "mdi:video-plus", "个"),
    ("cleaned", "本次清理", "mdi:delete", "个"),
    ("event_count", "云端事件", "mdi:bell", "个"),
    ("retain_days", "保留天数", "mdi:calendar-clock", "天"),
    ("last_sync", "最后同步", "mdi:clock-outline", None),
]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置传感器平台."""
    coordinator: DoorlockCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([RecorderSensor(coordinator, entry, *cfg) for cfg in SENSORS])


class RecorderSensor(CoordinatorEntity, SensorEntity):
    """录像同步状态传感器."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: DoorlockCoordinator, entry: ConfigEntry,
                 key: str, name: str, icon: str, unit: str | None) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_native_unit_of_measurement = unit

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> Any:
        """从协调器数据取值."""
        data = self.coordinator.data or {}
        return data.get(self._key)
