"""The operation mode: auto, cool, dry, fan, heat."""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from ..api import GreeProp, OperationMode
from .base import ColumnFeature, Feature

if TYPE_CHECKING:
    from ..device import GreeDevice


class Mode(ColumnFeature):
    """The operation mode, with a read table and a write table per kind.

    Without tables the raw value is the OperationMode value. The units of a
    zone controller number their modes in their own way, so their kinds give
    both tables. A kind whose models read and write other values can give
    tables that differ.
    """

    default_column = GreeProp.OP_MODE

    def __init__(
        self,
        column: GreeProp | None = None,
        *,
        read_table: Mapping[int, OperationMode] | None = None,
        write_table: Mapping[OperationMode, int] | None = None,
    ) -> None:
        """Set up the mode.

        Args:
            column: The mode column. None means the default column.
            read_table: Raw value to mode. A raw value that is not in it
                reads as Auto. None means the raw value is the mode.
            write_table: Mode to raw value. None means the mode is the raw
                value.

        """
        super().__init__(column)
        self.read_table = read_table
        self.write_table = write_table

    @property
    def value(self) -> OperationMode:
        """Return the current operation mode."""
        raw = self.state.get(self.column)
        if self.read_table is not None:
            return self.read_table.get(raw or 0, OperationMode.auto)
        return OperationMode(raw or OperationMode.auto.value)

    def set(self, mode: OperationMode) -> None:
        """Set the mode, as a user write.

        The other features apply their rules first: humidity control, energy
        saving, smart heat and, on a zone controller, turbo turn off in a mode
        that does not have them.
        """
        self.tell_others(mode)
        self.write(mode)

    def write(self, mode: OperationMode) -> None:
        """Write the mode column."""
        if self.write_table is not None:
            self.state.set(self.column, self.write_table[mode])
            return
        self.state.set(self.column, mode)


def operation_mode(device: GreeDevice) -> OperationMode:
    """Return the operation mode of a device, Auto for a device without a mode."""
    mode = device.features.get(Mode)
    return OperationMode.auto if mode is None else mode.value


def in_its_modes(feature: Feature) -> bool:
    """Return True if the unit has this feature in its current operation mode."""
    return feature.modes is None or operation_mode(feature.device) in feature.modes
