"""The swing of the vertical and the horizontal air blades."""

from ..api import GreeProp, HorizontalSwingMode, VerticalSwingMode
from .base import Feature


class VerticalSwing(Feature):
    """The swing mode of the vertical air blades."""

    def __init__(self, column: GreeProp = GreeProp.SWING_VERTICAL) -> None:
        """Use this column."""
        super().__init__([column])
        self.column = column

    @property
    def value(self) -> VerticalSwingMode:
        """Return the current vertical swing setting."""
        return VerticalSwingMode(
            self.state.get(self.column) or VerticalSwingMode.default.value
        )

    def set(self, swing_mode: VerticalSwingMode) -> None:
        """Set the vertical swing mode."""
        self.tell_others(swing_mode)
        self.state.set(self.column, swing_mode)


class HorizontalSwing(Feature):
    """The swing mode of the horizontal air blades, on a few units."""

    def __init__(self, column: GreeProp = GreeProp.SWING_HORIZONTAL) -> None:
        """Use this column."""
        super().__init__([column])
        self.column = column

    @property
    def value(self) -> HorizontalSwingMode:
        """Return the current horizontal swing setting."""
        return HorizontalSwingMode(
            self.state.get(self.column) or HorizontalSwingMode.default.value
        )

    def set(self, swing_mode: HorizontalSwingMode) -> None:
        """Set the horizontal swing mode."""
        self.tell_others(swing_mode)
        self.state.set(self.column, swing_mode)
