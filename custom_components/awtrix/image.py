"""Image platform for AWTRIX 3: live view of the matrix display."""

from __future__ import annotations

import io

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import AwtrixCoordinator
from .entity import AwtrixEntity

WIDTH = 32
HEIGHT = 8
SCALE = 10
GAP_COLOR = (0x11, 0x11, 0x11)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the AWTRIX screen image from a config entry."""
    coordinator: AwtrixCoordinator = entry.runtime_data.coordinator
    async_add_entities([AwtrixScreenImage(coordinator, entry, hass)])


def render_screen(frame: tuple[int, ...], powered: bool) -> bytes:
    """Render a 32x8 frame as a 320x80 PNG with a 1px gap grid between LEDs."""
    from PIL import Image

    img = Image.new("RGB", (WIDTH * SCALE, HEIGHT * SCALE), GAP_COLOR)
    px = img.load()
    for i, value in enumerate(frame):
        colour = ((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF) if powered else (0, 0, 0)
        x0 = (i % WIDTH) * SCALE
        y0 = (i // WIDTH) * SCALE
        for dy in range(SCALE - 1):
            for dx in range(SCALE - 1):
                px[x0 + dx, y0 + dy] = colour
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class AwtrixScreenImage(AwtrixEntity, ImageEntity):
    """Image entity showing the current matrix contents."""

    _attr_name = "Screen"
    _attr_content_type = "image/png"

    def __init__(self, coordinator: AwtrixCoordinator, entry: ConfigEntry, hass: HomeAssistant) -> None:
        AwtrixEntity.__init__(self, coordinator, entry)
        ImageEntity.__init__(self, hass)
        uid = entry.unique_id or entry.entry_id
        self._attr_unique_id = f"{uid}_screen"
        self._key: tuple[tuple[int, ...], bool] | None = None
        self._cache: bytes | None = None
        self._sync_key()

    def _current_key(self) -> tuple[tuple[int, ...], bool] | None:
        frame = self.coordinator.screen
        if frame is None:
            return None
        data = self.coordinator.data
        powered = bool(data.stats.matrix) if data and data.stats else True
        return (tuple(frame), powered)

    def _sync_key(self) -> None:
        key = self._current_key()
        if key != self._key:
            self._key = key
            self._cache = None
            if key is not None:
                # Bump on any rendered-input change (new frame or power toggle).
                self._attr_image_last_updated = dt_util.utcnow()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._sync_key()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        """Return the rendered PNG, or None if no frame has arrived yet."""
        key = self._key
        if key is None:
            return None
        if self._cache is None:
            self._cache = await self.hass.async_add_executor_job(render_screen, *key)
        return self._cache
