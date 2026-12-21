"""The operation mode: auto, cool, dry, fan, heat."""

from collections.abc import Mapping

from ..api import GreeProp, OperationMode
from .base import Feature


class Mode(Feature):
    """The operation mode, with a read table and a write table per kind.

    Without tables the raw value is the OperationMode value. The units of a
    zone controller number their modes in their own way, so their kinds give
    both tables. A kind whose models read and write other values can give
    tables that differ.
    """

    def __init__(
        self,
        column: GreeProp = GreeProp.OP_MODE,
        *,
        read_table: Mapping[int, OperationMode] | None = None,
        write_table: Mapping[OperationMode, int] | None = None,
        drives_zones: bool = False,
    ) -> None:
        """Set up the mode.

        Args:
            column: The mode column.
            read_table: Raw value to mode. A raw value that is not in it
                reads as Auto. None means the raw value is the mode.
            write_table: Mode to raw value. None means the mode is the raw
                value.
            drives_zones: True for the ducted unit of a zone controller: its
                mode is the mode of all its zones. The setpoint memory of this
                unit sets the targets of its zones at a mode change.

        """
        super().__init__([column])
        self.column = column
        self.read_table = read_table
        self.write_table = write_table
        self.drives_zones = drives_zones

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


def current_mode(feature: Feature) -> OperationMode:
    """Return the operation mode of the device of a feature, Auto without a mode."""
    mode = feature.device.features.get(Mode)
    return OperationMode.auto if mode is None else mode.value
