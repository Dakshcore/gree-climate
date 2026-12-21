"""The fan speed, turbo and quiet."""

from collections.abc import Sequence

from ..api import FanSpeed, GreeProp
from ..errors import GreeUnsupportedState
from .base import Feature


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
