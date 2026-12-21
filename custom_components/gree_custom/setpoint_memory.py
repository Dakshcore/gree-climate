"""The target temperature of a device, remembered per mode.

When the mode is changed on the wall panel of a zone controller, the panel sets
the target temperatures the zones had in that mode. A mode change over WiFi
does not. This class remembers the targets per device and mode, from what the
coordinators read, so a mode change from Home Assistant can set them as the
panel does. A standalone or VRF unit uses it for its own target. The memory
does no I/O of its own. See docs/protocol.md.
"""

from typing import Any

from homeassistant.util.unit_conversion import TemperatureConverter

from .aiogree.api import GreeProp, OperationMode, TemperatureUnits
from .aiogree.device import GreeDevice
from .aiogree.features import Power, ZoneDamper
from .aiogree.features.mode import Mode
from .aiogree.features.temperature import TargetTemperature, TemperatureUnit
from .const import UNITS_GREE_TO_HA

# {device MAC: {mode name: {"temperature": 20.5, "unit": "C"}}}
type SetpointMemoryData = dict[str, dict[str, dict[str, Any]]]


def offers_setpoint_memory(device: GreeDevice, *, detected: bool = False) -> bool:
    """Return True if the setpoint_memory option is for this device.

    A unit with a target temperature of its own has it, and so has the ducted
    unit of a zone controller, for all of its zones. With ``detected``, a
    target temperature that the device answered at bind is enough, also when
    the device does not poll it: the options form uses that.
    """
    mode = device.features.get(Mode)
    if mode is not None and mode.drives_zones:
        return True
    if ZoneDamper in device.features:
        return False
    if detected:
        return device.detects_property(GreeProp.TARGET_TEMPERATURE_1)
    return device.supports_property(GreeProp.TARGET_TEMPERATURE_1)


class SetpointMemory:
    """Remembers the target temperature of devices per mode."""

    def __init__(self) -> None:
        """Start empty. The climate entity restores what was stored."""
        self._data: SetpointMemoryData = {}
        # The mode each device reported on its last read
        self._last_mode: dict[str, OperationMode] = {}

    @property
    def data(self) -> SetpointMemoryData:
        """Return a copy of everything that is stored."""
        return _copy(self._data)

    def restore(self, data: SetpointMemoryData) -> None:
        """Take back what `data` gave before a restart."""
        self._data = _copy(data)

    def learn(self, device: GreeDevice) -> None:
        """Store what a device reported, once it reports the same mode twice in a row.

        The coordinator calls this after every read. A device reports its mode
        and its target in one reply, so a read in the middle of a mode change on
        the panel is not stored under the wrong mode.
        """
        mode = _operation_mode(device)
        last_mode = self._last_mode.get(device.mac_address)
        self._last_mode[device.mac_address] = mode
        temperature = _target_temperature(device)
        if (
            mode is not last_mode
            or temperature is None
            # A unit uses its own setting in Auto, and a zone controller sets
            # the targets of its zones itself. Nothing there is the user's.
            or mode is OperationMode.auto
            # Sent and not confirmed yet: stored once the device reports it
            or device.has_held_values
            # An off unit keeps a mode and a target that are not in use. A
            # zone's Pow is its damper, so a closed zone still counts.
            or (ZoneDamper not in device.features and not _power(device))
        ):
            return

        self._data.setdefault(device.mac_address, {})[mode.name] = {
            "temperature": float(temperature),
            "unit": _temperature_unit(device).name,
        }

    def apply(self, device: GreeDevice, mode: OperationMode) -> bool:
        """Set the stored target of a mode on a device, without sending it.

        Nothing is set for Auto: there the unit or the zone controller sets
        the target itself.

        Returns:
            True if the device got a new target temperature to send

        """
        if mode is OperationMode.auto:
            return False

        stored = self._data.get(device.mac_address, {}).get(mode.name)
        if stored is None:
            return False

        temperature = stored["temperature"]
        unit = _temperature_unit(device)
        if stored["unit"] != unit.name:
            temperature = TemperatureConverter.convert(
                temperature,
                UNITS_GREE_TO_HA[TemperatureUnits[stored["unit"]]],
                UNITS_GREE_TO_HA[unit],
            )
            # The steps of the device: whole degrees in °F, half degrees in °C
            temperature = (
                float(round(temperature))
                if unit is TemperatureUnits.F
                else round(temperature * 2) / 2
            )
        target = device.features.get(TargetTemperature)
        if target is None or temperature == target.value:
            return False

        target.set(temperature)
        return True


def _operation_mode(device: GreeDevice) -> OperationMode:
    mode = device.features.get(Mode)
    return OperationMode.auto if mode is None else mode.value


def _target_temperature(device: GreeDevice) -> float | None:
    target = device.features.get(TargetTemperature)
    return None if target is None else target.value


def _temperature_unit(device: GreeDevice) -> TemperatureUnits:
    unit = device.features.get(TemperatureUnit)
    return TemperatureUnits.C if unit is None else unit.value


def _power(device: GreeDevice) -> bool:
    power = device.features.get(Power)
    return power is not None and power.value


def _copy(data: SetpointMemoryData) -> SetpointMemoryData:
    return {
        mac: {mode: dict(value) for mode, value in modes.items()}
        for mac, modes in data.items()
    }
