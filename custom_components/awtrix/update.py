"""Update platform for AWTRIX 3 integration (firmware)."""

from __future__ import annotations

import logging
from datetime import datetime

import aiohttp
from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later, async_track_time_interval

from .client import AwtrixApiError, AwtrixConnectionError
from .const import (
    FIRMWARE_CHECK_INTERVAL,
    FIRMWARE_RELEASE_URL,
    FIRMWARE_VERSION_URL,
)
from .coordinator import AwtrixCoordinator
from .entity import AwtrixEntity

_LOGGER = logging.getLogger(__name__)

FETCH_TIMEOUT = 15
INSTALL_TIMEOUT = 600  # seconds


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the AWTRIX firmware update entity."""
    coordinator: AwtrixCoordinator = entry.runtime_data.coordinator
    async_add_entities([AwtrixFirmwareUpdate(coordinator, entry)])


class AwtrixFirmwareUpdate(AwtrixEntity, UpdateEntity):
    """Firmware update entity backed by the firmware repo's version file."""

    _attr_name = "Firmware"
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_entity_category = EntityCategory.CONFIG
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.PROGRESS
    )
    _attr_release_url = FIRMWARE_RELEASE_URL
    _attr_in_progress = False

    def __init__(self, coordinator: AwtrixCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        uid = entry.unique_id or entry.entry_id
        self._attr_unique_id = f"{uid}_firmware_update"
        self._fetched_latest: str | None = None
        self._pre_install_version: str | None = None
        self._cancel_timeout = None

    @property
    def installed_version(self) -> str | None:
        """Return the firmware version reported by the device."""
        data = self.coordinator.data
        if data and data.stats and data.stats.firmware:
            return data.stats.firmware
        return None

    @property
    def latest_version(self) -> str | None:
        """Return the latest published version (installed if not yet known)."""
        return self._fetched_latest or self.installed_version

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Firmware updates on any string difference, not semver ordering."""
        return latest_version != installed_version

    async def async_added_to_hass(self) -> None:
        """Fetch the latest version now and periodically."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_interval(
                self.hass, self._async_scheduled_fetch, FIRMWARE_CHECK_INTERVAL
            )
        )
        self.async_on_remove(self._async_cancel_timeout)
        # Don't hold up platform setup on GitHub.
        self.hass.async_create_background_task(
            self._async_scheduled_fetch(), "awtrix_firmware_version_fetch"
        )

    async def _async_scheduled_fetch(self, _now: datetime | None = None) -> None:
        await self._async_fetch_latest()
        self.async_write_ha_state()

    async def _async_fetch_latest(self) -> None:
        """Fetch the version file; keep the previous value on failure."""
        try:
            session = async_get_clientsession(self.hass)
            async with session.get(
                FIRMWARE_VERSION_URL,
                timeout=aiohttp.ClientTimeout(total=FETCH_TIMEOUT),
            ) as resp:
                resp.raise_for_status()
                text = (await resp.text()).strip()
        except (TimeoutError, aiohttp.ClientError) as err:
            _LOGGER.debug("Could not fetch latest AWTRIX firmware version: %s", err)
            return
        if text:
            self._fetched_latest = text

    async def async_install(self, version: str | None, backup: bool, **kwargs) -> None:
        """Trigger the device's own OTA update."""
        try:
            started = await self.coordinator.client.do_update()
        except (AwtrixConnectionError, AwtrixApiError) as err:
            raise HomeAssistantError(
                f"Failed to trigger firmware update: {err}"
            ) from err
        if not started:
            raise HomeAssistantError("No update available on device")
        self._pre_install_version = self.installed_version
        self._attr_in_progress = True
        self._async_cancel_timeout()
        self._cancel_timeout = async_call_later(
            self.hass, INSTALL_TIMEOUT, self._async_install_timeout
        )
        self.async_write_ha_state()
        await self._async_fetch_latest()
        self.async_write_ha_state()

    def _async_cancel_timeout(self) -> None:
        if self._cancel_timeout is not None:
            self._cancel_timeout()
            self._cancel_timeout = None

    def _finish_install(self) -> None:
        self._attr_in_progress = False
        self._async_cancel_timeout()

    @callback
    def _async_install_timeout(self, _now: datetime) -> None:
        self._cancel_timeout = None
        if self._attr_in_progress:
            self._finish_install()
            self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        installed = self.installed_version
        if (
            self._attr_in_progress
            and installed is not None
            and installed != self._pre_install_version
        ):
            self._finish_install()
        super()._handle_coordinator_update()
