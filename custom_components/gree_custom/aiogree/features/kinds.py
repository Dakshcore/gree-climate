"""The features of each kind of unit.

A kind of unit is a list of features with its own settings, not a subclass of
the device. The device builds the list for its kind after the bind detected
the kind, so the list is built again at every full bind. Before the first bind
the list of a standalone unit is used, because the kind is that until then.

The order of a list is the order in which the rules between features run, see
docs/architecture.md, section Feature components.
"""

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
from .power import Beeper, Power, ZoneDamper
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


def _zone_mode(*, drives_zones: bool = False) -> Mode:
    """Return the mode of a unit of a zone controller, which numbers its modes in its own way."""
    return Mode(
        read_table=ZONE_CONTROLLER_MODES,
        write_table=ZONE_CONTROLLER_MODES_TO_RAW,
        drives_zones=drives_zones,
    )


def _sensors() -> list[Feature]:
    """Return the read-only sensors, the same on every kind of unit.

    A kind that does not have a sensor does not answer its columns, so the
    filter after the bind drops it. The order is the order of the prune.
    """
    return [
        RoomTemperature(),
        OutdoorTemperature(),
        Humidity(),
        Fault(),
        CompressorFrequency(),
        CompressorTemperature(),
        IndoorCoilTemperature(),
        OutdoorCoilTemperature(),
        EnergyTotal(),
    ]


def _switches() -> list[Feature]:
    """Return the plain on/off features, the same on every kind of unit."""
    return [
        Light(),
        LightSensor(),
        FreshAir(),
        XFan(),
        Health(),
        UvLamp(),
        AntiDirectBlow(),
    ]


def features_for(kind: DeviceType) -> list[Feature]:
    """Return a new list of the features of this kind of unit."""
    match kind:
        case DeviceType.AC_UNIT | DeviceType.VRF_UNIT:
            return [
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
                *_sensors(),
                TargetTemperature(),
                TemperatureUnit(),
                *_switches(),
                VerticalSwing(),
                HorizontalSwing(),
            ]
        case DeviceType.ZONE_CONTROLLER:
            return [
                Power(),
                _zone_mode(drives_zones=True),
                HumidityControl(),
                # Turbo is fan speed 6 here, see Turbo.
                Fan(turbo_value=ZONE_CONTROLLER_FAN_TURBO),
                Sleep(),
                EnergySaving(),
                SmartHeat(),
                AuxiliaryHeat(),
                Turbo(
                    GreeProp.FAN_SPEED,
                    fan_speed_value=ZONE_CONTROLLER_FAN_TURBO,
                    answers_for_turbo_column=True,
                    off_outside_modes=True,
                ),
                Quiet(),
                Beeper(),
                *_sensors(),
                # The ducted unit answers StTem and StFahFlg, always with 0.
                # It has no target temperature of its own, each zone has one.
                TargetTemperature(
                    ignored_columns=(
                        GreeProp.TARGET_TEMPERATURE_2,
                        GreeProp.TARGET_TEMPERATURE_BIT_2,
                    )
                ),
                # Its unit column sets the unit of the whole system.
                TemperatureUnit(changeable_without_bit=True),
                *_switches(),
                VerticalSwing(),
                HorizontalSwing(),
            ]
        case DeviceType.ZONE:
            return [
                ZoneDamper(),
                _zone_mode(),
                HumidityControl(),
                # Turbo is fan speed 6 here, see Turbo.
                Fan(turbo_value=ZONE_CONTROLLER_FAN_TURBO),
                Sleep(),
                EnergySaving(),
                SmartHeat(),
                AuxiliaryHeat(),
                Turbo(
                    GreeProp.FAN_SPEED,
                    fan_speed_value=ZONE_CONTROLLER_FAN_TURBO,
                    off_outside_modes=True,
                ),
                Quiet(),
                Beeper(),
                *_sensors(),
                TargetTemperature(default_half_degrees=True),
                TemperatureUnit(),
                *_switches(),
                VerticalSwing(),
                HorizontalSwing(),
            ]
