"""The fan speed, turbo and quiet."""

from collections.abc import Collection, Mapping, Sequence
import logging
from typing import Self, override

from ..api import QUIET_ON, QUIET_ON_FALLBACK, FanSpeed, GreeProp, OperationMode
from ..errors import GreeTurboUnavailable, GreeUnsupportedState
from .base import Feature
from .mode import Mode, current_mode

_LOGGER = logging.getLogger(__name__)


def _ignored_by_energy_saving_or_smart_heat(feature: Feature) -> bool:
    """Return True while energy saving or smart heat is on: the unit ignores the fan then."""
    # Imported here: comfort.py imports this module for its rules.
    from .comfort import EnergySaving, SmartHeat  # noqa: PLC0415

    features = feature.device.features
    energy_saving = features.get(EnergySaving)
    smart_heat = features.get(SmartHeat)
    return bool(
        (energy_saving is not None and energy_saving.value)
        or (smart_heat is not None and smart_heat.value)
    )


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
        """Set the fan speed, as a user write. A speed the kind does not allow is refused.

        A speed other than Auto turns energy saving and smart heat off, see
        their rules.
        """
        if speed not in self.speeds:
            raise GreeUnsupportedState(
                f"Fan speed {speed.name} is not available on this unit"
            )
        self.tell_others(speed)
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
        if value and current_mode(self) not in self.modes:
            raise GreeTurboUnavailable(
                "Turbo mode is only available under Cool or Heat modes"
            )

    def set(self, value: bool) -> None:
        """Set turbo, as a user write.

        Turbo on turns Quiet off, as in the Gree app. The unit ignores turbo
        while energy saving or smart heat is on.
        """
        self.check(value)
        self.tell_others(value)
        self.write(value)
        if (
            not self.is_fan_speed
            and value
            and _ignored_by_energy_saving_or_smart_heat(self)
        ):
            _LOGGER.info(
                "[%s] Turbo mode set, but being ignored while smart heat or energy saving modes are enabled",
                self.device.unique_id,
            )

    @override
    def on_user_write(self, source: Feature, value: object) -> None:
        """Quiet on turns turbo off. On some kinds a mode without turbo does too."""
        if isinstance(source, Quiet):
            # Only for a unit that has turbo, so no unknown column is sent.
            if value and self.supports(GreeProp.FEAT_TURBO_MODE):
                self.write(False)
        elif isinstance(source, Mode):
            if self.off_outside_modes and self.value and value not in self.modes:
                self.write(False)

    def write(self, value: bool) -> None:
        """Write the turbo column, or the fan speed when turbo is a fan speed."""
        if self.fan_speed_value is None:
            self.state.set_bool(self.column, value)
            return

        if value:
            self.state.set(self.column, self.fan_speed_value)
        elif self.value:
            self.state.set(self.column, self.fan_speed_after)


class Quiet(Feature):
    """Quiet: the fan at its most quiet speed.

    The Gree app sends 2, not 1, to turn it on. On some units Quiet 1 does not
    make the unit quiet (issue 491), so do not change this to an on/off
    column. Some units never answer a command with Quiet 2, but take 1 (issue
    633). The push code of the device tries the fallback value once and tells
    this feature when the unit took it (use_fallback). That is kept in memory
    only, so each start tries again.
    """

    def __init__(
        self,
        column: GreeProp = GreeProp.FEAT_QUIET_MODE,
        *,
        on_value: int = QUIET_ON,
        fallback_value: int = QUIET_ON_FALLBACK,
    ) -> None:
        """Set up quiet.

        Args:
            column: The quiet column.
            on_value: The value that turns quiet on.
            fallback_value: The value to try when a command with on_value gets
                no answer.

        """
        super().__init__([column])
        self.column = column
        self.on_value = on_value
        self.fallback_value = fallback_value
        self._uses_fallback = False

    @override
    def adopt(self, previous: Self) -> None:
        """Keep the value the unit takes, until the integration starts again."""
        self._uses_fallback = previous._uses_fallback

    @property
    def value_when_on(self) -> int:
        """Return the value that turns quiet on for this unit now."""
        return self.fallback_value if self._uses_fallback else self.on_value

    def use_fallback(self) -> None:
        """Turn quiet on with the fallback value from now on."""
        self._uses_fallback = True

    @property
    def value(self) -> bool:
        """Return True if quiet is on. Any value other than 0 means on: units report 1 or 2."""
        return self.state.get_bool(self.column)

    def set(self, value: bool) -> None:
        """Set quiet, as a user write.

        Quiet on turns turbo off, as in the Gree app, after quiet is written.
        The unit ignores quiet while energy saving or smart heat is on.
        """
        self.write(value)
        self.tell_others(value)
        if value and _ignored_by_energy_saving_or_smart_heat(self):
            _LOGGER.info(
                "[%s] Quiet mode set, but being ignored while smart heat or energy saving modes are enabled",
                self.device.unique_id,
            )

    @override
    def on_user_write(self, source: Feature, value: object) -> None:
        """Turbo on turns quiet off, only on a unit that has quiet."""
        if isinstance(source, Turbo) and value and self.supports(self.column):
            self.write(False)

    def write(self, value: bool) -> None:
        """Write the quiet column."""
        self.state.set(self.column, self.value_when_on if value else 0)
