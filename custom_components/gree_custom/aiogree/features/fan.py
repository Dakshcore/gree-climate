"""The fan speed, turbo and quiet."""

from collections.abc import Collection, Mapping, Sequence
from typing import override

from ..api import FanSpeed, GreeProp, OperationMode
from ..errors import GreeTurboUnavailable, GreeUnsupportedState
from .base import Feature
from .mode import Mode


class Fan(Feature):
    """The fan speed, with the speeds the kind of unit allows."""

    def __init__(
        self,
        column: GreeProp = GreeProp.FAN_SPEED,
        *,
        speeds: Sequence[FanSpeed] = tuple(FanSpeed),
        turbo_value: int | None = None,
    ) -> None:
        """Set up the fan speed.

        Args:
            column: The fan speed column.
            speeds: The speeds this kind of unit allows. The default is every
                FanSpeed.
            turbo_value: The raw value that means turbo, on a kind that has
                turbo as a fan speed. It reads as High here; Turbo reports it.

        """
        super().__init__([column])
        self.column = column
        self.speeds: tuple[FanSpeed, ...] = tuple(speeds)
        self.turbo_value = turbo_value

    @property
    def value(self) -> FanSpeed:
        """Return the current fan speed."""
        raw = self.state.get(self.column) or FanSpeed.auto.value
        if self.turbo_value is not None and raw == self.turbo_value:
            return FanSpeed.high
        return FanSpeed(raw)

    def set(self, speed: FanSpeed) -> None:
        """Write the fan speed column. A speed the kind does not allow is refused."""
        if speed not in self.speeds:
            raise GreeUnsupportedState(
                f"Fan speed {speed.name} is not available on this unit"
            )
        self.state.set(self.column, speed)


class Turbo(Feature):
    """Turbo: the fan at its highest speed. Only in Cool and Heat.

    Most units have their own column for it. The units of a zone controller
    have turbo as one more fan speed instead: the column is then the fan
    speed column, and leaving turbo goes back to the highest normal speed.
    """

    def __init__(
        self,
        column: GreeProp = GreeProp.FEAT_TURBO_MODE,
        *,
        fan_speed_value: int | None = None,
        fan_speed_after: FanSpeed = FanSpeed.high,
        answers_for_turbo_column: bool = False,
        modes: Collection[OperationMode] = (OperationMode.cool, OperationMode.heat),
        off_outside_modes: bool = False,
    ) -> None:
        """Set up turbo.

        Args:
            column: The turbo column, or the fan speed column when turbo is a
                fan speed.
            fan_speed_value: The fan speed that is turbo. None means the
                column is an on/off turbo column.
            fan_speed_after: The fan speed that turning turbo off goes to.
            answers_for_turbo_column: True when the device should answer a
                question about Tur with this column. Only the ducted unit of
                a zone controller, so its turbo switch exists.
            modes: The modes in which turbo can be turned on.
            off_outside_modes: True when a change to a mode outside `modes`
                turns turbo off. A standalone unit keeps Tur.

        """
        super().__init__([column])
        self.column = column
        self.fan_speed_value = fan_speed_value
        self.fan_speed_after = fan_speed_after
        self.answers_for_turbo_column = answers_for_turbo_column
        self.modes = tuple(modes)
        self.off_outside_modes = off_outside_modes

    @property
    def is_fan_speed(self) -> bool:
        """Return True if turbo is a fan speed on this kind."""
        return self.fan_speed_value is not None

    @property
    @override
    def aliases(self) -> Mapping[GreeProp, GreeProp]:
        """Answer for Tur with the fan speed column, when the kind says so."""
        if self.answers_for_turbo_column:
            return {GreeProp.FEAT_TURBO_MODE: self.column}
        return {}

    @property
    def value(self) -> bool:
        """Return True if turbo is on."""
        if self.fan_speed_value is not None:
            return self.state.get(self.column) == self.fan_speed_value
        return self.state.get_bool(self.column)

    def check(self, value: bool) -> None:
        """Refuse to turn turbo on outside its modes. Turning it off is always allowed."""
        mode = self.device.features.get(Mode)
        current = OperationMode.auto if mode is None else mode.value
        if value and current not in self.modes:
            raise GreeTurboUnavailable(
                "Turbo mode is only available under Cool or Heat modes"
            )

    def write(self, value: bool) -> None:
        """Write the turbo column, or the fan speed when turbo is a fan speed."""
        if self.fan_speed_value is None:
            self.state.set_bool(self.column, value)
            return

        if value:
            self.state.set(self.column, self.fan_speed_value)
        elif self.value:
            self.state.set(self.column, self.fan_speed_after)
