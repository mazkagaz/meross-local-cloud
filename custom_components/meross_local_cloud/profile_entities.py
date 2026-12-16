"""Home Assistant entities built from compiled device profiles.

They use the central scheduler/runtime and preserve the historical
unique_id and device-registry identifiers.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.components import persistent_notification
from homeassistant.components.button import ButtonEntity
from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEntityFeature,
    CalendarEvent,
)
from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.components.humidifier import HumidifierEntity
from homeassistant.components.light import (
    ColorMode,
    LightEntity,
)
from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberMode,
)
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.components.update import (
    UpdateEntity,
    UpdateEntityFeature,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity, EntityCategory
from homeassistant.util import dt as dt_util

from .broker_config import ChannelState
from .common import (
    BROKER_ADAPTER,
    DOMAIN,
    PROFILE_CATALOG_SIGNAL,
    SHUTTER_CONFIG_CACHE,
    calculate_id,
    device_internal_id,
    device_via_info,
    get_device_by_identifier,
)
from .profiles.paths import find_tokens, substitute

_LOGGER = logging.getLogger(__name__)

_ENTITY_CATEGORIES = {
    "config": EntityCategory.CONFIG,
    "diagnostic": EntityCategory.DIAGNOSTIC,
}

_ADJUST_STATUS_NAMES = {
    0: "success",
    1: "timeout",
    2: "motor_blocked",
    3: "failed_3",
    4: "failed_4",
    5: "failed_5",
    6: "failed_6",
}


def _has_quirk(spec, name: str) -> bool:
    return any(quirk.get("name") == name for quirk in spec.quirks)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _enum(value: Optional[str], enum_type):
    if not value:
        return None
    try:
        return enum_type(value)
    except ValueError:
        return None


def _as_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.lower() in ("on", "true", "1")
    return bool(value)


def _backlight_store(adapter, device_uuid: str) -> Dict[str, Any]:
    store = getattr(adapter, "backlight_state", None)
    if not isinstance(store, dict):
        store = {}
        adapter.backlight_state = store
    return store.setdefault(
        device_uuid, {"level": 100, "on": False, "pending": False,
                      "known": False})


def _device_info(device_uuid: str, subdevice_id: Optional[str] = None,
                 template=None, descriptor=None) -> Dict[str, Any]:
    if subdevice_id is not None:
        return {
            "identifiers": {
                (DOMAIN, device_internal_id(device_uuid, subdevice_id))},
            "name": (template.name if template is not None else None)
            or subdevice_id,
            "manufacturer": "Meross",
        }
    descriptor = descriptor or {}
    info = {
        "identifiers": {(DOMAIN, device_internal_id(device_uuid))},
        "name": descriptor.get("name") or device_uuid,
        "manufacturer": "Meross",
    }
    if descriptor.get("type"):
        info["model"] = descriptor["type"]
    if descriptor.get("firmware"):
        info["sw_version"] = descriptor["firmware"]
    if descriptor.get("hardware"):
        info["hw_version"] = descriptor["hardware"]
    return info


def _parent_device_id(hass, adapter, device_uuid: str,
                      descriptor=None) -> Optional[str]:
    """Return the parent device registry id, creating it when needed."""
    if hass is None:
        return None
    registry = dr.async_get(hass)
    identifier = (DOMAIN, device_internal_id(device_uuid))
    entry_id = getattr(adapter, "_entry_id", None)
    if not entry_id:
        return None
    parent = get_device_by_identifier(registry, identifier, entry_id)
    if parent is not None:
        return parent.id

    descriptor = descriptor or {}
    parent = registry.async_get_or_create(
        config_entry_id=entry_id,
        identifiers={identifier},
        name=descriptor.get("name") or device_uuid,
        manufacturer="Meross",
        model=descriptor.get("type"),
        sw_version=descriptor.get("firmware"),
        hw_version=descriptor.get("hardware"),
    )
    return parent.id


class ProfileBaseEntity(Entity):
    """Common runtime plumbing for one compiled entity."""

    _attr_should_poll = False

    def __init__(self, adapter, device_uuid: str, runtime, spec,
                 subdevice: Optional[Tuple[str, Any]] = None) -> None:
        self._adapter = adapter
        self._device_uuid = device_uuid
        self._runtime = runtime
        self._spec = spec
        self._subdevice_id, self._template = (
            subdevice if subdevice is not None else (None, None))
        self._remove_listener = None
        self._remove_adapter_listener = None
        self._attr_unique_id = calculate_id(
            spec.platform,
            device_internal_id(device_uuid, self._subdevice_id),
            spec.channel if spec.channel is not None else 0,
            list(spec.legacy_classifiers) or None)
        self._attr_name = spec.name or spec.key
        self._attr_entity_category = _ENTITY_CATEGORIES.get(
            spec.entity_category)

    @property
    def available(self) -> bool:
        return self._adapter.device_available(self._device_uuid)

    @property
    def device_info(self) -> Dict[str, Any]:
        descriptor = getattr(self._adapter, "descriptors", {}).get(
            self._device_uuid)
        info = _device_info(
            self._device_uuid, self._subdevice_id, self._template,
            descriptor)
        if self._subdevice_id is not None:
            parent_id = _parent_device_id(
                self.hass, self._adapter, self._device_uuid, descriptor)
            if parent_id is not None:
                info.update(device_via_info(
                    dr.async_get(self.hass), parent_id))
        return info

    async def async_added_to_hass(self) -> None:
        self._remove_listener = self._runtime.add_listener(
            self._on_runtime_update)
        self._remove_adapter_listener = self._adapter.add_listener(
            self._on_runtime_update)

    async def async_will_remove_from_hass(self) -> None:
        if self._remove_listener is not None:
            self._remove_listener()
            self._remove_listener = None
        if self._remove_adapter_listener is not None:
            self._remove_adapter_listener()
            self._remove_adapter_listener = None

    def _on_runtime_update(self) -> None:
        self.hass.loop.call_soon_threadsafe(self._write_state)

    def use_key_fallback_unique_id(self) -> None:
        """Give colliding legacy entities a stable key-suffixed id."""
        classifiers = list(self._spec.legacy_classifiers)
        classifiers.append(self._spec.key)
        self._attr_unique_id = calculate_id(
            self._spec.platform,
            device_internal_id(self._device_uuid, self._subdevice_id),
            self._spec.channel if self._spec.channel is not None else 0,
            classifiers,
        )

    def _write_state(self) -> None:
        try:
            self.async_write_ha_state()
        except Exception:  # noqa: BLE001 - entity may already be removed
            _LOGGER.debug("Unable to refresh %s", self._attr_unique_id,
                          exc_info=True)

    def _values(self) -> Dict[str, Any]:
        if self._subdevice_id is not None:
            runtime = self._runtime.subdevices.get(self._subdevice_id)
            state = runtime.entities.get(self._spec.key) if runtime else None
        else:
            state = self._runtime.entities.get(self._spec.key)
        return dict(state.values) if state is not None else {}

    def _command_payload(self, command: str, value: Any = None,
                         extra: Optional[Dict[str, Any]] = None):
        spec = self._spec.commands.get(command)
        if spec is None:
            return None
        values = {"channel": self._spec.channel, "id": self._subdevice_id}
        if extra:
            values.update({
                key: item for key, item in extra.items()
                if item is not None
            })
        if "$brightness" in find_tokens(spec.payload):
            if "brightness" not in values:
                brightness = self._values().get("brightness")
                if brightness is not None:
                    values["brightness"] = brightness
        if value is not None:
            if spec.value_scale is not None:
                value = value * spec.value_scale
                if isinstance(value, float) and value.is_integer():
                    value = int(value)
            values["value"] = value
        return spec, substitute(spec.payload, values)

    async def _send(self, command: str, value: Any = None,
                    **extra: Any) -> None:
        prepared = self._command_payload(command, value, extra or None)
        if prepared is None:
            return
        spec, payload = prepared
        await self._adapter.async_send(
            self._device_uuid, spec.namespace, "SET", payload)

    async def _send_priority(self, command: str, value: Any = None,
                             **extra: Any) -> None:
        prepared = self._command_payload(command, value, extra or None)
        if prepared is None:
            return
        spec, payload = prepared
        await self._adapter.async_send_priority(
            self._device_uuid, spec.namespace, "SET", payload)


class ProfileSwitch(ProfileBaseEntity, SwitchEntity):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._backlight = self._spec.key == "backlight"

    @property
    def is_on(self):
        if self._backlight:
            store = _backlight_store(self._adapter, self._device_uuid)
            if store.get("known"):
                return bool(store.get("on") or store.get("pending"))
        return _as_bool(self._values().get("onoff"))

    async def async_turn_on(self, **kwargs: Any) -> None:
        if not self._backlight:
            await self._send("turn_on")
            return
        store = _backlight_store(self._adapter, self._device_uuid)
        level = store.get("level") or self._runtime.entities.get(
            "backlight_level")
        if hasattr(level, "values"):
            level = level.values.get("value")
        level = max(1, min(100, int(level or 100)))
        await self._adapter.async_send(
            self._device_uuid, "Appliance.Control.Light", "SET",
            {"light": {"channel": self._spec.channel or 0,
                       "onoff": 1, "luminance": level, "capacity": 4}})
        store.update({"level": level, "on": True, "pending": True,
                      "known": True})
        self._notify_backlight_pending()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self._backlight:
            store = _backlight_store(self._adapter, self._device_uuid)
            store.update({"on": False, "pending": False, "known": True})
            self._dismiss_backlight_notification()
        await self._send("turn_off")
        self.async_write_ha_state()

    def _on_runtime_update(self) -> None:
        super()._on_runtime_update()
        if not self._backlight:
            return
        store = _backlight_store(self._adapter, self._device_uuid)
        if not store.get("pending"):
            return
        cover = self._runtime.entities.get("cover")
        movement = cover.values.get("movement") if cover is not None else None
        if movement in (1, 2):
            store.update({"on": True, "pending": False})
            self._dismiss_backlight_notification()
            self._write_state()

    def _notify_backlight_pending(self) -> None:
        try:
            persistent_notification.async_create(
                self.hass,
                "Rétroéclairage activé logiquement. "
                "Il s'allumera physiquement au prochain mouvement du volet.",
                title="MRS100 backlight",
                notification_id=f"meross_backlight_{self._device_uuid}",
            )
        except Exception:  # noqa: BLE001 - notification is best effort
            _LOGGER.debug("Unable to create backlight notification")

    def _dismiss_backlight_notification(self) -> None:
        try:
            persistent_notification.async_dismiss(
                self.hass, f"meross_backlight_{self._device_uuid}")
        except Exception:  # noqa: BLE001 - notification is best effort
            _LOGGER.debug("Unable to dismiss backlight notification")

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        if not self._backlight:
            return {}
        store = _backlight_store(self._adapter, self._device_uuid)
        return {
            "logical_state": "on" if store.get("on") else "off",
            "physical_state": "pending" if store.get("pending") else (
                "on" if store.get("on") else "off"),
            "activation_pending": bool(store.get("pending")),
            "backlight_level": store.get("level"),
        }


def _kelvin_to_native_temperature(kelvin: int) -> int:
    """Map Home Assistant kelvin to the Meross 1-100 native scale."""
    native = round(
        1 + (float(kelvin) - 2700) * (100 - 1) / (6500 - 2700))
    return max(1, min(100, native))


def _native_temperature_to_kelvin(temperature: int) -> int:
    """Map the Meross 1-100 native scale to Home Assistant kelvin."""
    return round(
        2700 + (int(temperature) - 1) * (6500 - 2700) / (100 - 1))


class ProfileLight(ProfileBaseEntity, LightEntity):
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_min_color_temp_kelvin = 2700
    _attr_max_color_temp_kelvin = 6500

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        fields = self._spec.state.fields if self._spec.state else {}
        if "rgb" in fields:
            self._attr_supported_color_modes = {ColorMode.RGB}
            self._attr_color_mode = ColorMode.RGB
        elif "color_temp" in fields:
            self._attr_supported_color_modes = {ColorMode.COLOR_TEMP}
            self._attr_color_mode = ColorMode.COLOR_TEMP
        elif "brightness" in fields:
            self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}
        else:
            self._attr_supported_color_modes = {ColorMode.ONOFF}
            self._attr_color_mode = ColorMode.ONOFF

    @property
    def is_on(self) -> Optional[bool]:
        values = self._values()
        if "onoff" in values:
            return _as_bool(values.get("onoff"))
        movement = self._spec.movement
        if movement is not None and "onoff" in movement.fields:
            return None
        return bool(values.get("brightness"))

    @property
    def brightness(self) -> Optional[int]:
        value = self._values().get("brightness")
        if value is None:
            return None
        return round(float(value) * 255 / 100)

    def _brightness_percent(self) -> Optional[int]:
        value = self._values().get("brightness")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return None
        return max(0, min(100, round(float(value))))

    def _command_needs_brightness(self, command: str) -> bool:
        spec = self._spec.commands.get(command)
        return spec is not None and "$brightness" in find_tokens(spec.payload)

    def _command_turns_on(self, command: str) -> bool:
        spec = self._spec.commands.get(command)
        if spec is None:
            return False

        def has_onoff(value: Any) -> bool:
            if isinstance(value, dict):
                if value.get("onoff") == 1 and not isinstance(
                        value.get("onoff"), bool):
                    return True
                return any(has_onoff(item) for item in value.values())
            if isinstance(value, (list, tuple)):
                return any(has_onoff(item) for item in value)
            return False

        return has_onoff(spec.payload)

    @property
    def rgb_color(self):
        value = self._values().get("rgb")
        if value is None:
            return None
        rgb = int(value)
        return ((rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF)

    @property
    def color_temp_kelvin(self):
        value = self._values().get("color_temp")
        if value is None:
            return None
        return _native_temperature_to_kelvin(int(value))

    async def async_turn_on(self, **kwargs: Any) -> None:
        brightness = kwargs.get("brightness")
        rgb_color = kwargs.get("rgb_color")
        color_temp = kwargs.get("color_temp_kelvin")
        brightness_percent = (
            round(brightness * 100 / 255)
            if brightness is not None else self._brightness_percent())
        onoff_sent = False
        rgb_brightness_applied = False
        if rgb_color is not None:
            r, g, b = rgb_color
            rgb_value = (r << 16) | (g << 8) | b
            if self._command_needs_brightness("set_rgb"):
                if brightness_percent is None:
                    if "set_rgb_fallback" in self._spec.commands:
                        await self._send("set_rgb_fallback", rgb_value)
                        onoff_sent = self._command_turns_on(
                            "set_rgb_fallback")
                    else:
                        raise HomeAssistantError(
                            "RGB requires a known brightness or a "
                            "set_rgb_fallback command")
                else:
                    await self._send(
                        "set_rgb", rgb_value, brightness=brightness_percent)
                    onoff_sent = self._command_turns_on("set_rgb")
                    rgb_brightness_applied = True
            else:
                await self._send("set_rgb", rgb_value)
                onoff_sent = self._command_turns_on("set_rgb")
        if color_temp is not None:
            needs_brightness = self._command_needs_brightness(
                "set_color_temp")
            if needs_brightness and brightness_percent is None:
                raise HomeAssistantError(
                    "Color temperature requires a known brightness for "
                    "this device; set brightness first or include "
                    "brightness in the service call")
            extra = ({"brightness": brightness_percent}
                     if needs_brightness else None)
            await self._send(
                "set_color_temp",
                _kelvin_to_native_temperature(color_temp), **extra or {})
            if self._command_turns_on("set_color_temp"):
                onoff_sent = True
        if brightness is not None and not rgb_brightness_applied:
            await self._send("set_brightness", brightness_percent)
            if self._command_turns_on("set_brightness"):
                onoff_sent = True
        if not onoff_sent:
            await self._send("turn_on")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send("turn_off")


class ProfileSensor(ProfileBaseEntity, SensorEntity):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._attr_native_unit_of_measurement = self._spec.unit
        self._attr_device_class = _enum(
            self._spec.device_class, SensorDeviceClass)
        self._adjust_status = _has_quirk(
            self._spec, "adjust_status_names")
        self._p3_state: Optional[ChannelState] = None
        self._last_adjust: Optional[int] = None

    @property
    def _config_cache(self):
        if not self._adjust_status or self.hass is None:
            return None
        return self.hass.data.get(DOMAIN, {}).get(SHUTTER_CONFIG_CACHE)

    async def async_added_to_hass(self) -> None:
        await self._async_refresh_cache()
        await super().async_added_to_hass()

    async def _async_refresh_cache(self) -> None:
        cache = self._config_cache
        if cache is None:
            return
        try:
            state = await cache.async_get_channel(
                self._device_uuid,
                self._spec.channel if self._spec.channel is not None else 0)
        except Exception:  # noqa: BLE001 - cache failures fall back
            state = None
        if state is not None:
            self._p3_state = state

    def _adjust_value(self) -> Optional[int]:
        value = self._values().get("value")
        if value is not None:
            return value
        if self._p3_state is not None:
            return self._p3_state.adjust
        return None

    def _write_state(self) -> None:
        self._remember_adjust()
        super()._write_state()

    def _remember_adjust(self) -> None:
        if not self._adjust_status:
            return
        value = self._values().get("value")
        if not _is_int(value) or value == self._last_adjust:
            return
        self._last_adjust = value
        cache = self._config_cache
        if cache is None:
            return
        cache.update_from_set(
            self._device_uuid,
            self._spec.channel if self._spec.channel is not None else 0,
            adjust=value)
        self._p3_state = cache.cached_channel(
            self._device_uuid,
            self._spec.channel if self._spec.channel is not None else 0)

    @property
    def native_value(self):
        value = self._adjust_value()
        if self._adjust_status and _is_int(value):
            return _ADJUST_STATUS_NAMES.get(
                value, f"failed_{value}")
        return value if isinstance(value, (int, float, str)) else None

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        if not self._adjust_status:
            return {}
        value = self._adjust_value()
        return {
            "status_code": value if _is_int(value) else None,
            "channel": self._spec.channel,
        }


class ProfileBinarySensor(ProfileBaseEntity, BinarySensorEntity):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._attr_device_class = _enum(
            self._spec.device_class, BinarySensorDeviceClass)

    @property
    def is_on(self) -> Optional[bool]:
        value = self._values().get("value")
        return None if value is None else _as_bool(value)


class ProfileCover(ProfileBaseEntity, CoverEntity):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._attr_device_class = _enum(
            self._spec.device_class, CoverDeviceClass)
        features = CoverEntityFeature(0)
        if "open" in self._spec.commands:
            features |= CoverEntityFeature.OPEN
        if "close" in self._spec.commands:
            features |= CoverEntityFeature.CLOSE
        if "stop" in self._spec.commands:
            features |= CoverEntityFeature.STOP
        if "set_position" in self._spec.commands:
            features |= CoverEntityFeature.SET_POSITION
        self._attr_supported_features = features
        self._p3_state: Optional[ChannelState] = None
        self._target_position: Optional[int] = None
        self._target_source: Optional[str] = None
        self._target_set_at: Optional[float] = None
        self._stop_reason: Optional[str] = None

    @property
    def _config_cache(self):
        if self.hass is None:
            return None
        return self.hass.data.get(DOMAIN, {}).get(SHUTTER_CONFIG_CACHE)

    async def async_added_to_hass(self) -> None:
        await self._async_refresh_cache()
        await super().async_added_to_hass()

    async def _async_refresh_cache(self) -> None:
        cache = self._config_cache
        if cache is None:
            return
        try:
            state = await cache.async_get_channel(
                self._device_uuid,
                self._spec.channel if self._spec.channel is not None else 0)
        except Exception:  # noqa: BLE001 - cache failures fall back
            state = None
        if state is not None:
            self._p3_state = state

    def _set_target(self, value: Optional[int], source: str) -> None:
        self._target_position = value
        self._target_source = source if value is not None else None
        self._target_set_at = time.monotonic() if value is not None else None

    def _on_runtime_update(self) -> None:
        super()._on_runtime_update()
        movement = self._movement()
        if movement == 0:
            stopped_by = self._values().get("stopped_by")
            self._stop_reason = (
                "end_of_travel" if stopped_by == 0 else
                "manual" if stopped_by == 1 else None)
            self._set_target(None, "none")
        if self._target_position is not None and self._target_set_at is not None \
                and time.monotonic() - self._target_set_at > 120:
            self._stop_reason = "timeout"
            self._set_target(None, "none")
        self._write_state()

    @property
    def current_cover_position(self) -> Optional[int]:
        if _has_quirk(self._spec, "garage_door"):
            return None
        value = self._values().get("position")
        if value is not None:
            return int(value)
        if self._p3_state is not None:
            return self._p3_state.position
        return None

    def _movement(self) -> Optional[int]:
        value = self._values().get("movement")
        return int(value) if _is_int(value) else None

    @property
    def is_opening(self) -> Optional[bool]:
        movement = self._movement()
        return None if movement is None else movement == 1

    @property
    def is_closing(self) -> Optional[bool]:
        movement = self._movement()
        return None if movement is None else movement == 2

    @property
    def icon(self) -> Optional[str]:
        movement = self._movement()
        if movement == 1:
            return "mdi:arrow-up-bold"
        if movement == 2:
            return "mdi:arrow-down-bold"
        if _has_quirk(self._spec, "garage_door"):
            return None
        position = self.current_cover_position
        if position is None:
            return None
        if position <= 0:
            return "mdi:window-shutter"
        if position >= 100:
            return "mdi:window-shutter-open"
        return "mdi:blinds"

    @property
    def is_closed(self) -> Optional[bool]:
        values = self._values()
        if _has_quirk(self._spec, "garage_door"):
            opened = values.get("open")
            return None if opened is None else not bool(opened)
        position = values.get("position")
        if position is None and self._p3_state is not None:
            position = self._p3_state.position
        if position is not None:
            return int(position) == 0
        state = values.get("state")
        if state is not None:
            return int(state) == 2
        return None

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        movement = self._movement()
        return {
            "movement": (
                "opening" if movement == 1 else
                "closing" if movement == 2 else
                "stopped" if movement == 0 else "unknown"),
            "target_position": self._target_position,
            "target_source": self._target_source,
            "stop_reason": self._stop_reason,
        }

    async def async_open_cover(self, **kwargs: Any) -> None:
        self._set_target(100, "command")
        await self._send("open")
        self.async_write_ha_state()

    async def async_close_cover(self, **kwargs: Any) -> None:
        self._set_target(0, "command")
        await self._send("close")
        self.async_write_ha_state()

    async def async_stop_cover(self, **kwargs: Any) -> None:
        self._set_target(None, "none")
        await self._send_priority("stop")
        self.async_write_ha_state()

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        value = kwargs.get("position")
        self._set_target(value, "command")
        await self._send("set_position", value)
        self.async_write_ha_state()


class ProfileNumber(ProfileBaseEntity, NumberEntity):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._attr_native_min_value = (
            self._spec.min_value if self._spec.min_value is not None else 0)
        self._attr_native_max_value = (
            self._spec.max_value if self._spec.max_value is not None else 100)
        self._attr_native_step = self._spec.step or 1
        self._attr_native_unit_of_measurement = self._spec.unit
        self._attr_device_class = _enum(
            self._spec.device_class, NumberDeviceClass)
        if self._spec.mode == "box":
            self._attr_mode = NumberMode.BOX
        elif self._spec.mode == "slider":
            self._attr_mode = NumberMode.SLIDER
        self._config_persist = _has_quirk(self._spec, "config_persist")
        self._p3_state: Optional[ChannelState] = None
        self._backlight_level = self._spec.key == "backlight_level"

    @property
    def _config_cache(self):
        if not self._config_persist or self.hass is None:
            return None
        return self.hass.data.get(DOMAIN, {}).get(SHUTTER_CONFIG_CACHE)

    async def async_added_to_hass(self) -> None:
        await self._async_refresh_cache()
        await super().async_added_to_hass()

    async def _async_refresh_cache(self) -> None:
        cache = self._config_cache
        if cache is None:
            return
        try:
            state = await cache.async_get_channel(
                self._device_uuid,
                self._spec.channel if self._spec.channel is not None else 0)
        except Exception:  # noqa: BLE001 - cache failures fall back
            state = None
        if state is not None:
            self._p3_state = state

    def _cached_timer_ms(self) -> Optional[int]:
        if self._p3_state is None:
            return None
        if "open_timer" in self._spec.legacy_classifiers:
            return self._p3_state.signal_open_ms
        return self._p3_state.signal_close_ms

    @property
    def native_value(self) -> Optional[float]:
        if self._backlight_level:
            store = _backlight_store(self._adapter, self._device_uuid)
            level = store.get("level")
            if level is not None:
                return float(level)
        cached = self._cached_timer_ms()
        if cached is not None:
            return round(cached / 1000, 0)
        value = self._values().get("value")
        return float(value) if isinstance(value, (int, float)) else None

    async def async_set_native_value(self, value: float) -> None:
        if self._backlight_level:
            level = max(1, min(100, int(round(value))))
            store = _backlight_store(self._adapter, self._device_uuid)
            store["level"] = level
            if store.get("on") or store.get("pending"):
                await self._adapter.async_send(
                    self._device_uuid, "Appliance.Control.Light", "SET",
                    {"light": {"channel": self._spec.channel or 0,
                               "onoff": 1, "luminance": level,
                               "capacity": 4}})
            self.async_write_ha_state()
            return
        await self._send("set_value", value)
        cache = self._config_cache
        if cache is None:
            return
        millis = int(round(value * 1000))
        channel = self._spec.channel if self._spec.channel is not None else 0
        if "open_timer" in self._spec.legacy_classifiers:
            cache.update_from_set(
                self._device_uuid, channel, signal_open_ms=millis)
        else:
            cache.update_from_set(
                self._device_uuid, channel, signal_close_ms=millis)
        self._p3_state = cache.cached_channel(self._device_uuid, channel)
        self.async_write_ha_state()


class ProfileButton(ProfileBaseEntity, ButtonEntity):
    async def async_press(self) -> None:
        await self._send("press")


class ProfileClimate(ProfileBaseEntity, ClimateEntity):
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    if not hasattr(ClimateEntity, "native_current_temperature"):
        # Compatibility with Home Assistant before the native-temperature API.
        _attr_temperature_unit = UnitOfTemperature.CELSIUS

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        capabilities = self._spec.capabilities or {}
        modes = []
        for mode in capabilities.get("hvac_modes", ["off", "heat"]):
            try:
                modes.append(HVACMode(mode))
            except ValueError:
                continue
        self._attr_hvac_modes = modes or [HVACMode.OFF, HVACMode.HEAT]
        self._attr_min_temp = capabilities.get("min_temp", 5)
        self._attr_max_temp = capabilities.get("max_temp", 35)
        self._attr_target_temperature_step = capabilities.get(
            "temp_step", 0.5)
        features = ClimateEntityFeature.TARGET_TEMPERATURE
        if "turn_on" in self._spec.commands:
            features |= ClimateEntityFeature.TURN_ON
        if "turn_off" in self._spec.commands:
            features |= ClimateEntityFeature.TURN_OFF
        self._attr_supported_features = features
        self._sync_temperature_attributes()

    def _sync_temperature_attributes(self) -> None:
        current = self._values().get("current_temperature")
        target = self._values().get("target_temperature")
        current = float(current) if isinstance(current, (int, float)) else None
        target = float(target) if isinstance(target, (int, float)) else None
        self._attr_current_temperature = current
        self._attr_target_temperature = target
        self._attr_native_current_temperature = current
        self._attr_native_target_temperature = target
        for cached in (
                "current_temperature", "target_temperature",
                "native_current_temperature", "native_target_temperature"):
            self.__dict__.pop(cached, None)

    def _write_state(self) -> None:
        self._sync_temperature_attributes()
        super()._write_state()

    @property
    def hvac_mode(self) -> HVACMode:
        values = self._values()
        onoff = values.get("onoff")
        mode = values.get("mode")
        if onoff == 0 or (onoff is None and mode == 0):
            return HVACMode.OFF
        if HVACMode.HEAT in self._attr_hvac_modes:
            return HVACMode.HEAT
        return self._attr_hvac_modes[0]

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get("temperature")
        if temperature is not None:
            await self._send("set_temperature", temperature)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self._send("turn_off")
        else:
            await self._send("turn_on")

    async def async_turn_on(self) -> None:
        await self._send("turn_on")

    async def async_turn_off(self) -> None:
        await self._send("turn_off")


class ProfileFan(ProfileBaseEntity, FanEntity):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._attr_supported_features = FanEntityFeature.SET_SPEED

    @property
    def is_on(self) -> bool:
        return bool(self.percentage)

    @property
    def percentage(self) -> Optional[int]:
        values = self._values()
        speed = values.get("speed")
        maximum = values.get("max_speed")
        if not isinstance(speed, (int, float)):
            return None
        if not isinstance(maximum, (int, float)) or maximum <= 0:
            return 100 if speed else 0
        return round(speed * 100 / maximum)

    async def async_set_percentage(self, percentage: int) -> None:
        values = self._values()
        maximum = values.get("max_speed")
        maximum = maximum if isinstance(maximum, (int, float)) and maximum else 100
        await self._send("set_speed", round(percentage * maximum / 100))

    async def async_turn_on(self, percentage: Optional[int] = None,
                            preset_mode: Optional[str] = None,
                            **kwargs: Any) -> None:
        if percentage is not None:
            await self.async_set_percentage(percentage)
        else:
            await self._send("turn_on")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send("turn_off")


class ProfileHumidifier(ProfileBaseEntity, HumidifierEntity):
    @property
    def is_on(self) -> bool:
        values = self._values()
        if "onoff" in values:
            return _as_bool(values.get("onoff"))
        return bool(values.get("mode"))

    async def async_turn_on(self) -> None:
        await self._send("turn_on")

    async def async_turn_off(self) -> None:
        await self._send("turn_off")


def _update_unique_id(device_uuid: str,
                      subdevice_id: Optional[str] = None) -> str:
    """Return the stable update identity for a device or subdevice."""
    if subdevice_id is not None:
        return (
            f"{DOMAIN}:{device_uuid}:{subdevice_id}:update:profile")
    return f"{DOMAIN}:{device_uuid}:update:profile"


class ProfileUpdateEntity(UpdateEntity):
    """Surface the profile applied to a device and allow re-applying it."""

    _attr_should_poll = False
    _attr_supported_features = UpdateEntityFeature.INSTALL

    def __init__(self, adapter, device_uuid: str, runtime,
                 subdevice_id: Optional[str] = None, template=None) -> None:
        self._adapter = adapter
        self._device_uuid = device_uuid
        self._runtime = runtime
        self._subdevice_id = subdevice_id
        self._template = template
        self._attr_unique_id = _update_unique_id(device_uuid, subdevice_id)
        self._attr_title = "Profile"

    def use_device_scoped_unique_id(self) -> None:
        """The stable identity is already device scoped."""
        return None

    @property
    def available(self) -> bool:
        return self._adapter.device_available(self._device_uuid)

    @property
    def device_info(self) -> Dict[str, Any]:
        descriptor = getattr(self._adapter, "descriptors", {}).get(
            self._device_uuid)
        info = _device_info(
            self._device_uuid, self._subdevice_id, self._template,
            descriptor)
        if self._subdevice_id is not None:
            parent_id = _parent_device_id(
                self.hass, self._adapter, self._device_uuid, descriptor)
            if parent_id is not None:
                info.update(device_via_info(
                    dr.async_get(self.hass), parent_id))
        return info

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(
            self.hass, PROFILE_CATALOG_SIGNAL, self.async_write_ha_state))

    @property
    def installed_version(self) -> Optional[str]:
        return self._runtime.profile.version

    @property
    def latest_version(self) -> Optional[str]:
        registry = getattr(self._adapter, "registry", None)
        if registry is not None:
            meta = registry.profiles.get(self._runtime.profile.profile_id)
            if meta is not None and meta.version:
                return meta.version
        return self._runtime.profile.version

    @property
    def release_summary(self) -> Optional[str]:
        return self._runtime.profile.description

    async def async_install(self, version: Optional[str],
                            backup: bool, **kwargs: Any) -> None:
        dismiss = getattr(self._adapter, "dismiss_profile_update", None)
        if dismiss is not None:
            dismiss(self._runtime.profile.profile_id)
        await self._adapter.async_reload_entry()


def _async_migrate_profile_update_unique_ids(hass, config_entry,
                                                 adapter) -> None:
    """Migrate profile-id-based update identities to the stable identity."""
    registry = er.async_get(hass)
    # Scan the whole registry: old entries may be orphaned (no config entry)
    # after an upgrade, and async_entries_for_config_entry would miss them.
    entries = list(registry.entities.values())
    targets = {}
    for device_uuid, runtime in adapter.runtimes.items():
        targets[_update_unique_id(device_uuid)] = (
            (f"{DOMAIN}:{device_uuid}:update:",),
            runtime.profile.profile_id,
        )
        for subdevice_id, subdevice in runtime.subdevices.items():
            targets[_update_unique_id(device_uuid, subdevice_id)] = (
                (
                    f"{DOMAIN}:{device_uuid}:{subdevice_id}:update:",
                    f"{DOMAIN}:{subdevice_id}:update:",
                ),
                subdevice.template.uid,
            )
    for target, (prefixes, preferred) in targets.items():
        if not isinstance(preferred, str):
            preferred = ""
        current = next(
            (item for item in entries
             if item.domain == "update" and item.platform == DOMAIN
             and item.unique_id == target), None)
        stale = [
            item for item in entries
            if item is not current and item.domain == "update"
            and item.platform == DOMAIN
            and any(item.unique_id.startswith(prefix)
                    for prefix in prefixes)
        ]
        if not stale:
            continue
        if current is not None:
            for item in stale:
                registry.async_remove(item.entity_id)
            continue
        stale.sort(key=lambda item: (
            not item.unique_id.endswith(preferred), item.unique_id))
        chosen, remaining = stale[0], stale[1:]
        try:
            registry.async_update_entity(
                chosen.entity_id, new_unique_id=target)
        except ValueError:
            _LOGGER.debug(
                "Cannot migrate update entity %s to %s",
                chosen.entity_id, target, exc_info=True)
            continue
        for item in remaining:
            registry.async_remove(item.entity_id)


def async_setup_profile_updates(hass, config_entry, async_add_entities
                                ) -> None:
    data = hass.data.get(DOMAIN, {})
    adapter = data.get(BROKER_ADAPTER)
    if adapter is None:
        return
    added = data.setdefault("ADDED_ENTITIES_IDS", set())
    sources = data.setdefault("ADDED_ENTITY_SOURCES", set())
    _async_migrate_profile_update_unique_ids(hass, config_entry, adapter)

    def add_now() -> None:
        # The platform is mounted before the probe fills adapter.runtimes.
        # Migrate here, when the target identities are actually known.
        _async_migrate_profile_update_unique_ids(hass, config_entry, adapter)
        entities: List[Entity] = []

        def add(device_uuid, runtime, subdevice_id=None, template=None):
            source = ("update", device_uuid, subdevice_id)
            if source in sources:
                return
            sources.add(source)
            entity = ProfileUpdateEntity(
                adapter, device_uuid, runtime, subdevice_id, template)
            if entity.unique_id in added:
                entity.use_device_scoped_unique_id()
            if entity.unique_id in added:
                return
            added.add(entity.unique_id)
            entities.append(entity)

        for device_uuid, runtime in adapter.runtimes.items():
            add(device_uuid, runtime)
            for subdevice_id, subdevice in runtime.subdevices.items():
                add(device_uuid, runtime, subdevice_id, subdevice.template)
        if entities:
            async_add_entities(entities, False)

    adapter.add_ready_listener(add_now)
    if hasattr(adapter, "add_entity_listener"):
        adapter.add_entity_listener(add_now)




class ProfileCalendar(ProfileBaseEntity, CalendarEntity):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)

    @property
    def supported_features(self):
        runtime = self._calendar_runtime()
        return CalendarEntityFeature(
            getattr(runtime, "calendar_features", 0) if runtime else 0)

    def _calendar_runtime(self):
        for runtime in self._runtime.module_runtimes:
            if hasattr(runtime, "calendar_events"):
                return runtime
        return None

    @staticmethod
    def _event_from_view(view) -> CalendarEvent:
        return CalendarEvent(
            start=view.start,
            end=view.end,
            summary=view.summary,
            uid=view.uid,
            description=view.description,
            rrule=view.rrule,
        )

    @property
    def event(self):
        runtime = self._calendar_runtime()
        if runtime is None:
            return None
        view = runtime.calendar_next(dt_util.now())
        return self._event_from_view(view) if view is not None else None

    async def async_get_events(self, hass, start_date, end_date):
        runtime = self._calendar_runtime()
        if runtime is None:
            return []
        return [
            self._event_from_view(view)
            for view in runtime.calendar_events(start_date, end_date)
        ]

    async def async_create_event(self, **kwargs):
        runtime = self._calendar_runtime()
        if runtime is None or not runtime.calendar_features & int(
                CalendarEntityFeature.CREATE_EVENT):
            raise HomeAssistantError("This schedule is read-only")
        request = runtime.calendar_create_event(kwargs)
        await self._adapter.async_send(
            self._device_uuid, request.namespace, request.method,
            request.payload)
        self._write_state()

    async def async_update_event(self, uid, event, recurrence_id=None,
                                 recurrence_range=None):
        runtime = self._calendar_runtime()
        if runtime is None or not runtime.calendar_features & int(
                CalendarEntityFeature.UPDATE_EVENT):
            raise HomeAssistantError("This schedule is read-only")
        request = runtime.calendar_update_event(uid, event)
        await self._adapter.async_send(
            self._device_uuid, request.namespace, request.method,
            request.payload)
        self._write_state()

    async def async_delete_event(self, uid, recurrence_id=None,
                                 recurrence_range=None):
        runtime = self._calendar_runtime()
        if runtime is None or not runtime.calendar_features & int(
                CalendarEntityFeature.DELETE_EVENT):
            raise HomeAssistantError("This schedule is read-only")
        request = runtime.calendar_delete_event(uid)
        await self._adapter.async_send(
            self._device_uuid, request.namespace, request.method,
            request.payload)
        self._write_state()

PLATFORM_CLASSES = {
    "switch": ProfileSwitch,
    "light": ProfileLight,
    "sensor": ProfileSensor,
    "binary_sensor": ProfileBinarySensor,
    "cover": ProfileCover,
    "number": ProfileNumber,
    "button": ProfileButton,
    "climate": ProfileClimate,
    "fan": ProfileFan,
    "humidifier": ProfileHumidifier,
    "calendar": ProfileCalendar,
}


def async_setup_profile_entities(hass, config_entry, platform: str,
                                 async_add_entities) -> None:
    """Register the platform entities once the profile backend is ready."""
    data = hass.data.get(DOMAIN, {})
    adapter = data.get(BROKER_ADAPTER)
    if adapter is None:
        return
    entity_class = PLATFORM_CLASSES.get(platform)
    if entity_class is None:
        return

    added = data.setdefault("ADDED_ENTITIES_IDS", set())
    sources = data.setdefault("ADDED_ENTITY_SOURCES", set())
    _async_migrate_profile_update_unique_ids(hass, config_entry, adapter)

    def add_now() -> None:
        entities: List[Entity] = []

        def add(device_uuid, runtime, spec, subdevice=None):
            if spec.platform != platform:
                return
            source = (platform, device_uuid, spec.uid,
                      subdevice[0] if subdevice else None)
            if source in sources:
                return
            sources.add(source)
            entity = entity_class(
                adapter, device_uuid, runtime, spec, subdevice)
            if entity.unique_id in added:
                entity.use_key_fallback_unique_id()
            if entity.unique_id in added:
                return
            added.add(entity.unique_id)
            entities.append(entity)

        for device_uuid, runtime in adapter.runtimes.items():
            for spec in runtime.profile.entities.values():
                add(device_uuid, runtime, spec)
            for subdevice_id, subdevice in runtime.subdevices.items():
                for spec in subdevice.template.entities.values():
                    add(device_uuid, runtime, spec,
                        (subdevice_id, subdevice.template))
        if entities:
            async_add_entities(entities, False)

    adapter.add_ready_listener(add_now)
