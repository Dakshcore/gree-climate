"""Power and the beeper."""

from collections.abc import Mapping
from typing import TYPE_CHECKING, Self, override

from ..api import GreeProp
from .base import Feature, OnOffFeature

if TYPE_CHECKING:
    from ..device import GreeDevice


class Power(OnOffFeature):
    """Turns the unit on or off. On a zone it opens and closes the damper."""

    default_column = GreeProp.POWER


def is_on(device: GreeDevice) -> bool:
    """Return True if a device is on, False for a device without power."""
    power = device.features.get(Power)
    return power is not None and power.value


# The beeper columns, each with the value that makes the unit beep.
BEEPER_ON_VALUES: Mapping[GreeProp, int] = {
    GreeProp.BEEPER: 0,
    GreeProp.BEEPER_NEW: 1,
}


class Beeper(Feature):
    """The beep on every command. Only written, never read.

    The device saves the beeper value when it is sent with other values, but
    a remote command turns the beeper on again. So the setting is sent with
    every command, see GreeDevice.push_device_status. Each column is only sent
    when the user configured the beeper feature: some units do not answer a
    command that holds these columns (issue 633).
    """

    def __init__(self, on_values: Mapping[GreeProp, int] = BEEPER_ON_VALUES) -> None:
        """Use these on/off columns, each with the value (0 or 1) that means beep."""
        super().__init__(tuple(on_values))
        self.on_values = on_values
        self._on = False

    @override
    def adopt(self, previous: Self) -> None:
        """Keep the setting, which the user sets before the first bind."""
        self._on = previous._on

    @property
    def value(self) -> bool:
        """Return True if the unit beeps on a command."""
        return self._on

    def set(self, value: bool) -> None:
        """Set whether the unit beeps. It is sent with the next command."""
        self._on = value
        self.tell_others(value)

    def write(self) -> None:
        """Put the setting in the pending values of the next command."""
        for column, on_value in self.on_values.items():
            if self.state.supports(column):
                self.state.set(column, on_value if self._on else 1 - on_value)
