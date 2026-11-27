"""大门锁云录像集成 - 配置流程 (UI)."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    NumberSelector, NumberSelectorConfig, TextSelector, TextSelectorConfig,
)

from .const import (
    CONF_EVENT_ENTITIES, CONF_INTERVAL, CONF_LIMIT, CONF_LOCK_DID,
    CONF_LOCK_MODEL, CONF_RETAIN_DAYS, DEFAULT_EVENT_ENTITIES, DEFAULT_INTERVAL,
    DEFAULT_LIMIT, DEFAULT_LOCK_DID, DEFAULT_LOCK_MODEL, DEFAULT_RETAIN_DAYS, DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class DoorlockRecorderFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """配置流程."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """初始配置步骤."""
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_LOCK_DID])
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"门锁录像 {user_input[CONF_LOCK_DID]}", data=user_input,
            )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_LOCK_DID, default=DEFAULT_LOCK_DID): str,
                vol.Required(CONF_LOCK_MODEL, default=DEFAULT_LOCK_MODEL): str,
                vol.Required(CONF_LIMIT, default=DEFAULT_LIMIT): NumberSelector(
                    NumberSelectorConfig(min=1, max=100, mode="box")
                ),
                vol.Required(CONF_RETAIN_DAYS, default=DEFAULT_RETAIN_DAYS): NumberSelector(
                    NumberSelectorConfig(min=1, max=365, mode="box")
                ),
                vol.Required(CONF_INTERVAL, default=DEFAULT_INTERVAL): NumberSelector(
                    NumberSelectorConfig(min=1, max=720, mode="box")
                ),
                vol.Optional(CONF_EVENT_ENTITIES, default=DEFAULT_EVENT_ENTITIES):
                    TextSelector(TextSelectorConfig(multiple=True)),
            }),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        """返回选项流程 (修改配置用)."""
        return DoorlockRecorderOptionsFlow(config_entry)


class DoorlockRecorderOptionsFlow(config_entries.OptionsFlow):
    """选项流程 - 修改同步参数."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """编辑配置."""
        if user_input is not None:
            # 配置存 entry.data, 这里直接更新 data 并触发重载
            self.hass.config_entries.async_update_entry(
                self.config_entry, data={**self.config_entry.data, **user_input}
            )
            return self.async_create_entry(title="", data={})

        cur = self.config_entry.data
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(CONF_LIMIT, default=cur.get(CONF_LIMIT, DEFAULT_LIMIT)):
                    NumberSelector(NumberSelectorConfig(min=1, max=100, mode="box")),
                vol.Required(CONF_RETAIN_DAYS,
                             default=cur.get(CONF_RETAIN_DAYS, DEFAULT_RETAIN_DAYS)):
                    NumberSelector(NumberSelectorConfig(min=1, max=365, mode="box")),
                vol.Required(CONF_INTERVAL,
                             default=cur.get(CONF_INTERVAL, DEFAULT_INTERVAL)):
                    NumberSelector(NumberSelectorConfig(min=1, max=720, mode="box")),
            }),
        )
