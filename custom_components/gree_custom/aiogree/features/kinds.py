"""The kinds of unit: the features of each one, and the facts about it.

A kind of unit is a list of features with its own settings, not a subclass of
the device. Every kind has the same features, in the same order, so a kind only
names the ones it sets up in its own way. What one unit really has is decided
after that, by what it answers at bind.

The device builds the list again when a bind finds another kind. Before the
first bind the list of a standalone unit is used, because the kind is that
until then.

The order of the list is the order in which the rules between features run, see
docs/architecture.md, section Feature components.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from ..api import (
    ZONE_CONTROLLER_FAN_TURBO,
    ZONE_CONTROLLER_MODES,
    ZONE_CONTROLLER_MODES_TO_RAW,
    DeviceType,
    GreeProp,
)
from .base import Feature
from .comfort import AuxiliaryHeat, EnergySaving, Sleep, SmartHeat
from .fan import Fan, Quiet, Turbo
from .humidity import HumidityControl
from .mode import Mode
from .power import Beeper, Power
from .sensors import (
    CompressorFrequency,
    CompressorTemperature,
    EnergyTotal,
    Fault,
    Humidity,
    IndoorCoilTemperature,
    OutdoorCoilTemperature,
    OutdoorTemperature,
    RoomTemperature,
)
from .swing import HorizontalSwing, VerticalSwing
from .switches import AntiDirectBlow, FreshAir, Health, Light, LightSensor, UvLamp, XFan
from .temperature import TargetTemperature, TemperatureUnit


@dataclass(frozen=True)
class Kind:
    """The facts about a kind of unit that do not depend on what a unit answers.

    A feature is dropped when a unit does not answer its columns. A fact here
    is never dropped, so it is safe to decide on which entities a unit gets.
    """

    # False for a zone of a zone controller. It follows the mode of the ducted
    # unit, so it has no climate entity but a switch for its damper and a
    # number for its target temperature.
    has_climate: bool = True
    # True for the ducted unit of a zone controller: its mode is the mode of
    # all its zones, and its setpoint memory sets their targets.
    drives_zones: bool = False


KINDS: Mapping[DeviceType, Kind] = {
    DeviceType.AC_UNIT: Kind(),
    DeviceType.VRF_UNIT: Kind(),
    DeviceType.ZONE_CONTROLLER: Kind(drives_zones=True),
    DeviceType.ZONE: Kind(has_climate=False),
}


def _own_settings(kind: DeviceType) -> list[Feature]:
    """Return the features that this kind of unit sets up in its own way."""
    if kind not in (DeviceType.ZONE_CONTROLLER, DeviceType.ZONE):
        return []

    own: list[Feature] = [
        # The units of a zone controller number their modes in their own way
        Mode(
            read_table=ZONE_CONTROLLER_MODES,
            write_table=ZONE_CONTROLLER_MODES_TO_RAW,
        ),
        # Turbo is fan speed 6 here, see Turbo
        Fan(turbo_value=ZONE_CONTROLLER_FAN_TURBO),
        Turbo(
            GreeProp.FAN_SPEED,
            fan_speed_value=ZONE_CONTROLLER_FAN_TURBO,
            off_outside_modes=True,
        ),
    ]
    if kind is DeviceType.ZONE:
        return [*own, TargetTemperature(default_half_degrees=True)]

    return [
        *own,
        # The ducted unit answers StTem and StFahFlg, always with 0. It has no
        # target temperature of its own, each zone has one.
        TargetTemperature(
            ignored_columns=(
                GreeProp.TARGET_TEMPERATURE_2,
                GreeProp.TARGET_TEMPERATURE_BIT_2,
            )
        ),
        # Its unit column sets the unit of the whole system.
        TemperatureUnit(changeable_without_bit=True),
    ]


def features_for(kind: DeviceType) -> list[Feature]:
    """Return a new list of the features of this kind of unit."""
    own = {type(feature): feature for feature in _own_settings(kind)}
    return [
        own.get(type(feature), feature)
        for feature in (
            Power(),
            Mode(),
            HumidityControl(),
            Fan(),
            Sleep(),
            EnergySaving(),
            SmartHeat(),
            AuxiliaryHeat(),
            Turbo(),
            Quiet(),
            Beeper(),
            # The sensors. Their order is the order of the prune.
            RoomTemperature(),
            OutdoorTemperature(),
            Humidity(),
            Fault(),
            CompressorFrequency(),
            CompressorTemperature(),
            IndoorCoilTemperature(),
            OutdoorCoilTemperature(),
            EnergyTotal(),
            TargetTemperature(),
            TemperatureUnit(),
            Light(),
            LightSensor(),
            FreshAir(),
            XFan(),
            Health(),
            UvLamp(),
            AntiDirectBlow(),
            VerticalSwing(),
            HorizontalSwing(),
        )
    ]
