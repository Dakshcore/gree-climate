"""Sleep, smart heat, energy saving and auxiliary heat.

Sleep, smart heat and energy saving turn each other off, as on the remote and
in the app. Each is only allowed in some modes.
"""

import logging

from ..api import AuxiliaryHeatMode, GreeProp, OperationMode, SleepMode
from ..errors import (
    GreeEnergySavingUnavailable,
    GreeSleepUnavailable,
    GreeSmartHeatUnavailable,
)
from .base import Feature
from .mode import current_mode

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
        if mode is not SleepMode.disabled and current_mode(self) not in (
            OperationMode.cool,
            OperationMode.heat,
        ):
            raise GreeSleepUnavailable("Sleep is only available in Cool and Heat")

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

    def check(self, value: bool) -> None:
        """Refuse smart heat outside Heat. Turning it off is always allowed."""
        if value and current_mode(self) is not OperationMode.heat:
            raise GreeSmartHeatUnavailable(
                "Smart Heat mode is only available under Heat mode"
            )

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

    def check(self, value: bool) -> None:
        """Refuse energy saving outside Cool. Turning it off is always allowed."""
        if value and current_mode(self) is not OperationMode.cool:
            raise GreeEnergySavingUnavailable(
                "Energy saving is only available under Cool mode."
            )

    def write(self, value: bool) -> None:
        """Write the energy saving column."""
        self.state.set_bool(self.column, value)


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
        self.state.set(self.column, mode.value)
