"""Plain on/off features: one column, 0 is off, 1 is on, no rules."""

from typing import override

from ..api import GreeProp
from .base import Feature


class OnOffFeature(Feature):
    """A feature that is one on/off column."""

    def __init__(self, column: GreeProp) -> None:
        """Use this column."""
        super().__init__([column])
        self.column = column

    @property
    def value(self) -> bool:
        """Return True if the feature is on."""
        return self.state.get_bool(self.column)

    def set(self, value: bool) -> None:
        """Turn the feature on or off."""
        self.tell_others(value)
        self.state.set_bool(self.column, value)


class Light(OnOffFeature):
    """The display and the indicators of the unit."""

    def __init__(self, column: GreeProp = GreeProp.FEAT_LIGHT) -> None:
        """Use this column."""
        super().__init__(column)


class LightSensor(OnOffFeature):
    """The light sensor that turns the display on and off."""

    def __init__(self, column: GreeProp = GreeProp.FEAT_SENSOR_LIGHT) -> None:
        """Use this column."""
        super().__init__(column)

    @override
    def offered(self) -> bool:
        """Only offer it with a display: the sensor works while the display is on."""
        return super().offered() and self.device.features.offers(Light)


class FreshAir(OnOffFeature):
    """The fresh air valve, on units that have one."""

    def __init__(self, column: GreeProp = GreeProp.FEAT_FRESH_AIR) -> None:
        """Use this column."""
        super().__init__(column)


class XFan(OnOffFeature):
    """X-Fan: the fan keeps running for a while after the unit is turned off."""

    def __init__(self, column: GreeProp = GreeProp.FEAT_XFAN) -> None:
        """Use this column."""
        super().__init__(column)


class Health(OnOffFeature):
    """Health (cold plasma), on units with an anion generator."""

    def __init__(self, column: GreeProp = GreeProp.FEAT_HEALTH) -> None:
        """Use this column."""
        super().__init__(column)


class UvLamp(OnOffFeature):
    """The UV lamp, on units that have one. Separate from Health."""

    def __init__(self, column: GreeProp = GreeProp.FEAT_UV_LAMP) -> None:
        """Use this column."""
        super().__init__(column)


class AntiDirectBlow(OnOffFeature):
    """Keeps the air from blowing straight at people."""

    def __init__(self, column: GreeProp = GreeProp.FEAT_ANTI_DIRECT_BLOW) -> None:
        """Use this column."""
        super().__init__(column)
