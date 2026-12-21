"""The features of each kind of unit.

A kind of unit is a list of features with its own settings, not a subclass of
the device. The device builds the list for its kind after the bind detected
the kind, so the list is built again at every full bind. Before the first bind
the list of a standalone unit is used, because the kind is that until then.

The order of a list is the order in which the rules between features run, see
docs/architecture.md, section Feature components.
"""

from ..api import DeviceType
from .base import Feature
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


def features_for(kind: DeviceType) -> list[Feature]:
    """Return a new list of the features of this kind of unit."""
    match kind:
        case DeviceType.AC_UNIT | DeviceType.VRF_UNIT:
            return [Power(), Beeper(), *_sensors()]
        case DeviceType.ZONE_CONTROLLER:
            return [Power(), Beeper(), *_sensors()]
        case DeviceType.ZONE:
            return [ZoneDamper(), Beeper(), *_sensors()]
