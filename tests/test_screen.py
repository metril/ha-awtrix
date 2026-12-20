"""Tests for live-screen support."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.awtrix.client import AwtrixHttpClient, AwtrixMqttClient
from custom_components.awtrix.coordinator import AwtrixCoordinator

FRAME = [(i * 0x010203) & 0xFFFFFF for i in range(256)]


def _http_client(json_data=None, raw=b""):
    resp = MagicMock(status=200)
    resp.json = AsyncMock(return_value=json_data)
    resp.read = AsyncMock(return_value=raw)
    resp.headers = {"Content-Type": "application/json"} if json_data is not None else {}
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=resp)
    cm.__aexit__ = AsyncMock(return_value=False)
    session = MagicMock()
    session.request = MagicMock(return_value=cm)
    return AwtrixHttpClient(session, "h")


async def test_http_get_screen_json():
    assert await _http_client(FRAME).get_screen() == FRAME


async def test_http_get_screen_raw_text():
    assert await _http_client(raw=json.dumps(FRAME).encode()).get_screen() == FRAME


@pytest.mark.parametrize("bad", [[1, 2, 3], ["a"] * 256, {"a": 1}, [True] * 256])
async def test_http_get_screen_bad_payload(bad):
    with pytest.raises(ValueError):
        await _http_client(bad).get_screen()


def _coord(client=None, connection_type="mqtt"):
    c = AwtrixCoordinator(
        MagicMock(), SimpleNamespace(title="t"), client or MagicMock(spec=AwtrixMqttClient),
        connection_type=connection_type,
    )
    c.async_update_listeners = MagicMock()
    return c


async def test_coordinator_screen_valid():
    c = _coord()
    await c._handle_mqtt_screen(SimpleNamespace(payload=json.dumps(FRAME)))
    assert c.screen == FRAME
    assert c.screen_updated is not None
    c.client.resolve_screen.assert_called_once_with(FRAME)
    c.async_update_listeners.assert_called_once()


@pytest.mark.parametrize("payload", ["nope", "[1,2]", json.dumps(["x"] * 256), "{}"])
async def test_coordinator_screen_invalid(payload):
    c = _coord()
    await c._handle_mqtt_screen(SimpleNamespace(payload=payload))
    assert c.screen is None
    c.async_update_listeners.assert_not_called()


async def test_http_fetch_only_on_first_and_app_change():
    client = MagicMock()
    client.get_screen = AsyncMock(return_value=FRAME)
    c = _coord(client, "http")
    await c._maybe_fetch_screen("Time")
    await c._maybe_fetch_screen("Time")
    assert client.get_screen.await_count == 1
    await c._maybe_fetch_screen("Weather")
    assert client.get_screen.await_count == 2


def _entity(frame, matrix=True):
    from custom_components.awtrix.image import AwtrixScreenImage

    coord = MagicMock()
    coord.screen = frame
    coord.screen_updated = datetime(2026, 1, 1, tzinfo=UTC)
    coord.data.stats.matrix = matrix
    hass = MagicMock()

    async def run(fn, *a):
        return fn(*a)

    hass.async_add_executor_job = run
    ent = AwtrixScreenImage(coord, MagicMock(unique_id="u", data={}), hass)
    return ent, coord


async def test_image_render_and_black_when_off():
    from PIL import Image

    frame = [0] * 256
    frame[0] = 0xFF0000
    ent, _ = _entity(frame)
    img = Image.open(io.BytesIO(await ent.async_image())).convert("RGB")
    assert img.size == (320, 80)
    assert img.getpixel((0, 0)) == (255, 0, 0)
    assert img.getpixel((9, 0)) == (0x11, 0x11, 0x11)  # gap column
    off, _ = _entity(frame, matrix=False)
    img = Image.open(io.BytesIO(await off.async_image())).convert("RGB")
    assert img.getpixel((0, 0)) == (0, 0, 0)


async def test_image_none_without_frame():
    ent, _ = _entity(None)
    assert await ent.async_image() is None


async def test_image_last_updated_only_on_change():
    ent, coord = _entity([0] * 256)
    t0 = ent._attr_image_last_updated
    ent._sync_key()  # same frame, same power
    assert ent._attr_image_last_updated == t0
    ent._attr_image_last_updated = None
    coord.screen = [1] * 256
    ent._sync_key()
    assert ent._attr_image_last_updated is not None
    ent._attr_image_last_updated = None
    coord.data.stats.matrix = False  # power toggle alone must bump
    ent._sync_key()
    assert ent._attr_image_last_updated is not None
