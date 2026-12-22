"""Sleep, smart heat, energy saving and auxiliary heat.

Sleep, smart heat and energy saving turn each other off, as on the remote and
in the app. Each is only allowed in some modes.
"""

import logging
from typing import override

from ..api import AuxiliaryHeatMode, FanSpeed, GreeProp, OperationMode, SleepMode
from ..errors import (
    GreeEnergySavingUnavailable,
    GreeSleepUnavailable,
    GreeSmartHeatUnavailable,
)
from .base import Feature
from .fan import Fan
from .mode import Mode, operation_mode

_LOGGER = logging.getLogger(__name__)


class Sleep(Feature):
    """Sleep: the target temperature changes slowly over the night. Cool and Heat only."""

    def __init__(
        self,
        on_column: GreeProp = GreeProp.FEAT_SLEEP_MODE,
        type_column: GreeProp = GreeProp.FEAT_SLEEP_MODE_TYPE,
    ) -> None:
        """Use the on/off column and the column with the kind of sleep."""
        super().__init__([on_column, type_column])
        self.on_column = on_column
        self.type_column = type_column

    @property
    def value(self) -> SleepMode:
        """Return the sleep mode. The type decides when the two columns disagree."""
        sleep_enabled = self.state.get_bool(self.on_column)
        mode = SleepMode(self.state.get(self.type_column) or SleepMode.disabled.value)

        if sleep_enabled and mode is SleepMode.disabled:
            _LOGGER.warning(
                "[%s] Inconsistent Sleep mode properties. Mode enabled and type disabled",
                self.device.unique_id,
            )
            return SleepMode.normal

        if not sleep_enabled and mode is not SleepMode.disabled:
            _LOGGER.warning(
                "[%s] Inconsistent Sleep mode properties. Mode disabled and type enabled",
                self.device.unique_id,
            )
            return SleepMode.disabled

        return mode

    def check(self, mode: SleepMode) -> None:
        """Refuse sleep outside Cool and Heat. Turning it off is always allowed."""
        if mode is not SleepMode.disabled and operation_mode(self.device) not in (
            OperationMode.cool,
            OperationMode.heat,
        ):
            raise GreeSleepUnavailable("Sleep is only available in Cool and Heat")

    def set(self, mode: SleepMode) -> None:
        """Set sleep, as a user write. Sleep on turns energy saving and smart heat off."""
        self.check(mode)
        self.tell_others(mode)
        self.write(mode)

    @override
    def on_user_write(self, source: Feature, value: object) -> None:
        """Smart heat on and energy saving on turn sleep off.

        Only for a unit with sleep, so no column outside the configured
        features is sent (issue 633).
        """
        if (
            isinstance(source, SmartHeat | EnergySaving)
            and value
            and self.state.supports(self.on_column)
        ):
            self.write(SleepMode.disabled)

    def write(self, mode: SleepMode) -> None:
        """Write both sleep columns."""
        self.state.update(
            {
                self.on_column: 1 if mode is not SleepMode.disabled else 0,
                self.type_column: mode.value,
            }
        )


class SmartHeat(Feature):
    """Smart heat (8ºC, anti-freeze). Heat only. The unit ignores the target and the fan."""

    def __init__(self, column: GreeProp = GreeProp.FEAT_SMART_HEAT_8C) -> None:
        """Use this column."""
        super().__init__([column])
        self.column = column

    @property
    def value(self) -> bool:
        """Return True if smart heat is on."""
        return self.state.get_bool(self.column)

    @property
    @override
    def overrides_fan_and_target(self) -> bool:
        """The unit ignores both while smart heat is on."""
        return self.value

    def check(self, value: bool) -> None:
        """Refuse smart heat outside Heat. Turning it off is always allowed."""
        if value and operation_mode(self.device) is not OperationMode.heat:
            raise GreeSmartHeatUnavailable(
                "Smart Heat mode is only available under Heat mode"
            )

    def set(self, value: bool) -> None:
        """Set smart heat, as a user write. Smart heat on turns sleep and energy saving off."""
        self.check(value)
        self.tell_others(value)
        self.write(value)

    @override
    def on_user_write(self, source: Feature, value: object) -> None:
        """Turn smart heat off for another mode, a fan speed, sleep or energy saving."""
        if isinstance(source, Mode):
            if value != OperationMode.heat and self.value:
                self.write(False)
        elif isinstance(source, Fan):
            if value is not FanSpeed.auto and self.value:
                self.write(False)
                _LOGGER.info(
                    "[%s] Smart Heat mode disabled because of fan mode setting",
                    self.device.unique_id,
                )
        elif (
            isinstance(source, Sleep | EnergySaving)
            and _turns_on(source, value)
            and self.supported()
        ):
            self.write(False)

    def write(self, value: bool) -> None:
        """Write the smart heat column."""
        self.state.set_bool(self.column, value)


class EnergySaving(Feature):
    """Energy saving. Cool only. The unit ignores the target and the fan."""

    def __init__(self, column: GreeProp = GreeProp.FEAT_ENERGY_SAVING) -> None:
        """Use this column."""
        super().__init__([column])
        self.column = column

    @property
    def value(self) -> bool:
        """Return True if energy saving is on."""
        return self.state.get_bool(self.column)

    @property
    @override
    def overrides_fan_and_target(self) -> bool:
        """The unit ignores both while energy saving is on."""
        return self.value

    def check(self, value: bool) -> None:
        """Refuse energy saving outside Cool. Turning it off is always allowed."""
        if value and operation_mode(self.device) is not OperationMode.cool:
            raise GreeEnergySavingUnavailable(
                "Energy saving is only available under Cool mode."
            )

    def set(self, value: bool) -> None:
        """Set energy saving, as a user write. Energy saving on turns sleep and smart heat off."""
        self.check(value)
        self.tell_others(value)
        self.write(value)

    @override
    def on_user_write(self, source: Feature, value: object) -> None:
        """Turn energy saving off for another mode, a fan speed, sleep or smart heat."""
        if isinstance(source, Mode):
            if value != OperationMode.cool and self.value:
                self.write(False)
        elif isinstance(source, Fan):
            if value is not FanSpeed.auto and self.value:
                self.write(False)
                _LOGGER.info(
                    "[%s] Energy saving mode disabled because of fan mode setting",
                    self.device.unique_id,
                )
        elif (
            isinstance(source, Sleep | SmartHeat)
            and _turns_on(source, value)
            and self.supported()
        ):
            self.write(False)

    def write(self, value: bool) -> None:
        """Write the energy saving column."""
        self.state.set_bool(self.column, value)


def _turns_on(source: Feature, value: object) -> bool:
    """Return True if a user write of sleep, smart heat or energy saving turns it on."""
    if isinstance(source, Sleep):
        return value is not SleepMode.disabled
    return bool(value)


class AuxiliaryHeat(Feature):
    """Auxiliary electric heating, see AuxiliaryHeatMode for the values."""

    def __init__(self, column: GreeProp = GreeProp.FEAT_AUXILIARY_HEAT) -> None:
        """Use this column."""
        super().__init__([column])
        self.column = column

    @property
    def value(self) -> AuxiliaryHeatMode | None:
        """Return the mode, or None for no value or a value that is not a known mode."""
        raw_value = self.state.get(self.column)
        if raw_value is None or raw_value not in AuxiliaryHeatMode:
            return None
        return AuxiliaryHeatMode(raw_value)

    def set(self, mode: AuxiliaryHeatMode) -> None:
        """Set the mode."""
        self.tell_others(mode)
        self.state.set(self.column, mode.value)
