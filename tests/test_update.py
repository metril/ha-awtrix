"""Tests for the firmware update entity."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from custom_components.awtrix import update as upd
from custom_components.awtrix.update import AwtrixFirmwareUpdate


def _entity(firmware="1.02", client=None):
    stats = SimpleNamespace(firmware=firmware)
    coord = SimpleNamespace(
        data=SimpleNamespace(stats=stats), client=client or MagicMock()
    )
    coord.client.do_update = getattr(client, "do_update", AsyncMock(return_value=True))
    entry = SimpleNamespace(unique_id="abc", entry_id="e", title="t", data={})
    ent = AwtrixFirmwareUpdate(coord, entry)
    ent.hass = MagicMock()
    ent.async_write_ha_state = MagicMock()
    return ent, coord


def _session(text="1.03\n", exc=None):
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.text = AsyncMock(return_value=text)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(side_effect=exc, return_value=resp)
    cm.__aexit__ = AsyncMock(return_value=False)
    return MagicMock(get=MagicMock(return_value=cm))


def test_basics():
    ent, _ = _entity()
    assert ent._attr_unique_id == "abc_firmware_update"
    assert ent.installed_version == "1.02"
    assert ent.latest_version == "1.02"  # never fetched -> no false update


def test_version_is_newer_is_string_inequality():
    ent, _ = _entity()
    assert ent.version_is_newer("1.10", "1.9")
    assert ent.version_is_newer("1.01", "1.02")
    assert not ent.version_is_newer("1.02", "1.02")


async def test_fetch_success_and_failure_keeps_previous():
    ent, _ = _entity()
    with patch.object(upd, "async_get_clientsession", return_value=_session("1.03\n")):
        await ent._async_fetch_latest()
    assert ent.latest_version == "1.03"
    with patch.object(
        upd, "async_get_clientsession", return_value=_session(exc=aiohttp.ClientError())
    ):
        await ent._async_fetch_latest()
    assert ent.latest_version == "1.03"
    with patch.object(
        upd, "async_get_clientsession", return_value=_session(exc=TimeoutError())
    ):
        await ent._async_fetch_latest()
    assert ent.latest_version == "1.03"


async def test_added_to_hass_fetches_and_schedules():
    ent, _ = _entity()
    track = MagicMock(return_value=lambda: None)
    bg = []
    ent.hass.async_create_background_task = MagicMock(
        side_effect=lambda c, _n: bg.append(c)
    )
    with (
        patch.object(upd, "async_get_clientsession", return_value=_session("1.05")),
        patch.object(upd, "async_track_time_interval", track),
    ):
        await ent.async_added_to_hass()
        assert len(bg) == 1  # fetch runs in the background, not inline
        await bg[0]
    assert ent.latest_version == "1.05"
    assert track.call_args[0][2] == upd.FIRMWARE_CHECK_INTERVAL


async def test_install_success_sets_in_progress():
    ent, coord = _entity()
    later = MagicMock(return_value=lambda: None)
    with (
        patch.object(upd, "async_call_later", later),
        patch.object(upd, "async_get_clientsession", return_value=_session("1.03")),
    ):
        await ent.async_install(None, False)
    coord.client.do_update.assert_awaited_once()
    assert ent.in_progress is True
    assert ent.latest_version == "1.03"
    assert later.call_args[0][1] == upd.INSTALL_TIMEOUT


async def test_install_raises_when_no_update():
    ent, coord = _entity()
    coord.client.do_update = AsyncMock(return_value=False)
    with pytest.raises(Exception, match="No update available"):
        await ent.async_install(None, False)
    assert ent.in_progress is False


async def test_in_progress_clears_on_version_change():
    ent, coord = _entity()
    cancel = MagicMock()
    with (
        patch.object(upd, "async_call_later", MagicMock(return_value=cancel)),
        patch.object(upd, "async_get_clientsession", return_value=_session("1.03")),
    ):
        await ent.async_install(None, False)
    ent._handle_coordinator_update()
    assert ent.in_progress is True  # same version
    coord.data.stats.firmware = "1.03"
    ent._handle_coordinator_update()
    assert ent.in_progress is False
    cancel.assert_called_once()


async def test_in_progress_clears_on_timeout():
    ent, _ = _entity()
    later = MagicMock(return_value=lambda: None)
    with (
        patch.object(upd, "async_call_later", later),
        patch.object(upd, "async_get_clientsession", return_value=_session("1.03")),
    ):
        await ent.async_install(None, False)
    later.call_args[0][2](None)
    assert ent.in_progress is False


async def test_install_wraps_device_errors():
    from custom_components.awtrix.client import AwtrixConnectionError

    ent, coord = _entity()
    coord.client.do_update = AsyncMock(side_effect=AwtrixConnectionError("boom"))
    with pytest.raises(upd.HomeAssistantError, match="Failed to trigger"):
        await ent.async_install(None, False)
    assert not ent.in_progress
