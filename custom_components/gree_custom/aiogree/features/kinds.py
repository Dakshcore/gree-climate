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


def features_for(kind: DeviceType) -> list[Feature]:
    """Return a new list of the features of this kind of unit."""
    match kind:
        case DeviceType.AC_UNIT | DeviceType.VRF_UNIT:
            return [Power(), Beeper()]
        case DeviceType.ZONE_CONTROLLER:
            return [Power(), Beeper()]
        case DeviceType.ZONE:
            return [ZoneDamper(), Beeper()]
