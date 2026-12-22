"""Humidity control (Dmod) with its target humidity (Dwet)."""

from collections.abc import Mapping
import logging
from typing import Any, override

from ..api import GreeProp, HumidityControlMode, OperationMode
from ..const import MAX_HUM_COOL_P, MAX_HUM_DRY_P, MIN_HUM_COOL_P, MIN_HUM_DRY_P
from ..errors import (
    GreeContinuousDryUnavailable,
    GreeHumidityControlTargetUnavailable,
    GreeHumidityControlUnavailable,
    GreeSmartDryUnavailable,
)
from ..helpers import gree_get_target_humidity_p, gree_get_target_humidity_prop_from_p
from .base import Feature
from .mode import Mode, operation_mode

_LOGGER = logging.getLogger(__name__)


class HumidityControl(Feature):
    """Humidity control in Cool and Dry, with a target in target dry.

    The target humidity is kept per mode. Turning humidity control off sends
    Dwet 0, and a mode change turns it off, so target dry would always start
    at the lowest value. So the last target of Cool and of Dry is kept in
    memory, until Home Assistant restarts.
    """

    def __init__(
        self,
        mode_column: GreeProp = GreeProp.FEATURE_HUMIDITY_CONTROL,
        target_column: GreeProp = GreeProp.FEATURE_HUMIDITY_TARGET,
    ) -> None:
        """Use the mode column and the target column."""
        super().__init__([mode_column, target_column])
        self.mode_column = mode_column
        self.target_column = target_column
        # The last raw Dwet seen in target_dry, per operation mode.
        self._targets: dict[OperationMode, int] = {}

    @property
    @override
    def main_columns(self) -> tuple[GreeProp, ...]:
        """The mode column. A target alone is no humidity control."""
        return (self.mode_column,)

    @override
    def prune(self) -> None:
        """Drop both columns when both are 0. As far as it is known, that is not a valid combination."""
        state = self.state
        if (
            self.mode_column in state.polled_properties
            and state.get(self.mode_column, 0) == 0
            and state.get(self.target_column, 0) == 0
        ):
            state.remove(self.mode_column)
            state.remove(self.target_column)

    @property
    def value(self) -> HumidityControlMode:
        """Return the current humidity control mode."""
        # HumidityControlMode.target_dry is 0 and disabled is 15, so a missing
        # value has to be told apart from a real 0. Falling back with "or" would
        # read every target_dry device as disabled.
        raw_value = self.state.get(self.mode_column)
        if raw_value is None:
            return HumidityControlMode.disabled
        return HumidityControlMode(raw_value)

    def check(self, mode: HumidityControlMode) -> None:
        """Refuse a mode outside its operation modes. Disabled is always allowed.

        Smart dry is only available in Cool, continuous dry only in Dry.
        """
        if mode is HumidityControlMode.disabled:
            return

        unit_mode = operation_mode(self.device)
        if unit_mode not in (OperationMode.cool, OperationMode.dry):
            raise GreeHumidityControlUnavailable(
                "Humidity Control is only available in Cool and Dry modes"
            )

        if (
            mode == HumidityControlMode.smart_dry
            and unit_mode is not OperationMode.cool
        ):
            raise GreeSmartDryUnavailable(
                "Smart Dry is only available in Cool operation mode"
            )

        if (
            mode is HumidityControlMode.continuous_dry
            and unit_mode is not OperationMode.dry
        ):
            raise GreeContinuousDryUnavailable(
                "Continuous Dry is only available in Dry operation mode"
            )

    def set(self, mode: HumidityControlMode) -> None:
        """Set the mode, as a user write."""
        self.check(mode)
        self.tell_others(mode)
        self.write(mode)

    @override
    def on_user_write(self, source: Feature, value: object) -> None:
        """Turn humidity control off when the mode changes."""
        if isinstance(source, Mode) and self.value != HumidityControlMode.disabled:
            _LOGGER.info(
                "[%s] Humidity control disabled due to operation mode change to %s",
                self.device.unique_id,
                value,
            )
            self.write(HumidityControlMode.disabled)

    def write(self, mode: HumidityControlMode) -> None:
        """Write the mode and the target that goes with it."""
        # Sending the same mode again would reset Dwet to the lowest value and
        # lose the target of the user. Restore Entities does this at each start.
        if mode is self.value:
            return

        match mode:
            case HumidityControlMode.disabled:
                target = 0

            case HumidityControlMode.target_dry:
                target = self._recall_target()

            case HumidityControlMode.smart_dry | HumidityControlMode.continuous_dry:
                # The Gree app sends the lowest target of the mode: 40 % (Dwet
                # 5) for smart in Cool, 30 % (Dwet 3) for continuous in Dry.
                low, high = self._target_range()
                target = gree_get_target_humidity_prop_from_p(low, low, high)

        self.state.update({self.mode_column: mode.value, self.target_column: target})

    @property
    def target(self) -> int:
        """Return the current target humidity in percent."""
        raw_value: int | None = self.state.get(self.target_column, 0)
        return gree_get_target_humidity_p(raw_value or 0)

    def set_target(self, humidity_target_percentage: int) -> None:
        """Set the target humidity percentage (in multiples of 5).

        Cool mode range: 40-80. Dry mode range: 30-70.
        """
        if self.value is not HumidityControlMode.target_dry:
            raise GreeHumidityControlTargetUnavailable(
                "Humidity Control with a target humidity is only available in Normal Dry mode"
            )

        unit_mode = operation_mode(self.device)
        if unit_mode == OperationMode.cool:
            target = gree_get_target_humidity_prop_from_p(
                humidity_target_percentage, MIN_HUM_COOL_P, MAX_HUM_COOL_P
            )
        else:
            target = gree_get_target_humidity_prop_from_p(
                humidity_target_percentage, MIN_HUM_DRY_P, MAX_HUM_DRY_P
            )

        self.state.set(self.target_column, target)
        self._remember_target(unit_mode, target)

    def _target_range(self) -> tuple[int, int]:
        """Return the lowest and highest target percentage of the current mode."""
        if operation_mode(self.device) == OperationMode.cool:
            return MIN_HUM_COOL_P, MAX_HUM_COOL_P
        return MIN_HUM_DRY_P, MAX_HUM_DRY_P

    def _remember_target(self, mode: OperationMode, raw_value: int) -> None:
        """Keep the raw Dwet of target_dry for Cool or Dry."""
        if mode in (OperationMode.cool, OperationMode.dry):
            self._targets[mode] = raw_value

    @override
    def on_status(self, status: Mapping[str, Any]) -> None:
        """Remember a target the unit reports in target_dry.

        In smart and continuous Dwet is not a target of the user, so only
        target_dry counts. Values that wait to be sent or confirmed may mix
        two modes, so a status is skipped then.
        """
        state = self.state
        if (
            self.target_column not in status
            or state.pending
            or self.device.has_held_values
            or state.get(self.mode_column) != HumidityControlMode.target_dry.value
            or (raw_value := state.get(self.target_column)) is None
        ):
            return

        try:
            mode = operation_mode(self.device)
        except ValueError:
            # An unknown mode must not make the poll fail.
            return

        self._remember_target(mode, raw_value)

    def _recall_target(self) -> int:
        """Return the raw Dwet to send when target_dry is turned on.

        That is the last target of the current mode, kept in the range of the
        mode, or the lowest value of the mode when there is none.
        """
        low, high = self._target_range()
        raw_value = self._targets.get(operation_mode(self.device))
        percentage = low if raw_value is None else gree_get_target_humidity_p(raw_value)
        return gree_get_target_humidity_prop_from_p(percentage, low, high)
