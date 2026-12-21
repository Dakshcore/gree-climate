"""Power, the damper of a zone, and the beeper."""

from typing import ClassVar, Self, override

from ..api import GreeProp
from .base import Feature


class Power(Feature):
    """Turns the unit on or off."""

    def __init__(self, column: GreeProp = GreeProp.POWER) -> None:
        """Use this column for on and off."""
        super().__init__([column])
        self.column = column

    @property
    def value(self) -> bool:
        """Return True if the unit is on."""
        return self.state.get_bool(self.column)

    def set(self, value: bool) -> None:
        """Turn the unit on or off."""
        self.state.set_bool(self.column, value)


class ZoneDamper(Power):
    """The Pow of a zone of a zone controller: it opens and closes the damper.

    A zone has no mode of its own, so it has no climate entity. Its switch and
    its target temperature come from the switch and number platforms. A
    closed zone still counts as in use for the setpoint memory.
    """


class Beeper(Feature):
    """The beep on every command. Only written, never read.

    The device saves the beeper value when it is sent with other values, but
    a remote command turns the beeper on again. So the setting is sent with
    every command, see GreeDevice.push_device_status. Each column is only sent
    when the user configured the beeper feature: some units do not answer a
    command that holds these columns (issue 633).
    """

    write_only: ClassVar[bool] = True

    def __init__(
        self,
        off_column: GreeProp = GreeProp.BEEPER,
        on_column: GreeProp = GreeProp.BEEPER_NEW,
    ) -> None:
        """Use these columns: one is 0 to beep, the newer one is 1 to beep."""
        super().__init__([off_column, on_column])
        self.off_column = off_column
        self.on_column = on_column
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

    def write(self) -> None:
        """Put the setting in the pending values of the next command."""
        if self.supports(self.off_column):
            self.state.set(self.off_column, 0 if self._on else 1)
        if self.supports(self.on_column):
            self.state.set(self.on_column, 1 if self._on else 0)
