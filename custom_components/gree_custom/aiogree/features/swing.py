"""The swing of the vertical and the horizontal air blades."""

from ..api import GreeProp, HorizontalSwingMode, VerticalSwingMode
from .base import ColumnFeature


class VerticalSwing(ColumnFeature):
    """The swing mode of the vertical air blades."""

    default_column = GreeProp.SWING_VERTICAL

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


class HorizontalSwing(ColumnFeature):
    """The swing mode of the horizontal air blades, on a few units."""

    default_column = GreeProp.SWING_HORIZONTAL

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
