"""The read-only sensors: temperatures, humidity, the fault, the compressor, energy.

A sensor that has several columns keeps one at bind: the first that the unit
answers with a value other than 0. See docs/protocol.md, section Temperature.
"""

from collections.abc import Mapping
from typing import Any, Self, override

from ..api import GreeProp
from ..const import ENERGY_SCALE
from ..helpers import TempOffsetResolver
from .base import Feature

# The outdoor, compressor and coil temperatures. Like the room sensor, they
# may carry an offset of 40, which is detected from the values seen
# (TempOffsetResolver). The window is the plausible range in Celsius for each
# sensor. It is wider than the room window, because the outdoor air, a coil and
# the compressor go far below or above the room. A wide window leaves many
# values undecided, for example 48 is 48 or 8 degrees. While undecided, these
# sensors follow the room sensor: a unit whose room sensor has the offset most
# likely has it here too. When the room sensor is undecided as well, the offset
# is assumed. The room sensor itself assumes no offset while undecided, because
# some units send TemSen without it (issue 246). See docs/protocol.md.
TELEMETRY_TEMPERATURE_WINDOWS_C: dict[GreeProp, tuple[float, float]] = {
    GreeProp.SENSOR_COMPRESSOR_TEMPERATURE: (-30.0, 120.0),
    GreeProp.SENSOR_INDOOR_COIL_TEMPERATURE: (-10.0, 70.0),
    GreeProp.SENSOR_OUTDOOR_COIL_TEMPERATURE: (-35.0, 70.0),
}

# The outdoor air. The resolver keeps the lowest and highest value until the
# next start, so one value outside the window decides for good. The window is
# wide, so that only a value that cannot be real decides. -40 is the lowest
# value that the offset can carry (raw 0), so a raw 0 stays undecided. 60
# covers a sensor in full sun on a hot day. The offset is then only decided by
# a raw value above 62 (above 22 degrees on a unit with the offset), and "no
# offset" only by a raw value below -2.
OUTDOOR_TEMPERATURE_WINDOW_C: tuple[float, float] = (-40.0, 60.0)

# Raw room values that show a TemSen which is not a temperature. Some units
# answer it with a small constant while EnvTem holds the room. Under 20 would
# be below -20 degrees on a unit with the 40 offset, and an EnvTem of 40 or
# more says the unit uses that offset.
IMPLAUSIBLE_TEMSEN_RAW_BELOW = 20
OFFSET_ENVTEM_RAW_FROM = 40


class _GroupSensor(Feature):
    """A sensor that keeps one of its columns at bind."""

    def __init__(self, columns: tuple[GreeProp, ...]) -> None:
        """Use the first of these columns that the unit answers, not as 0."""
        super().__init__(columns)
        # None until the first bind, or when the unit answers none of them.
        self.column: GreeProp | None = None

    @override
    def prune(self) -> None:
        """Keep the first column with a value other than 0, drop the others."""
        self.column = self.state.invalidate_missing_property_group(list(self.columns))

    def _raw(self) -> int | None:
        if self.column is None:
            return None
        return self.state.get(self.column)


def _room_has_offset(feature: Feature) -> bool | None:
    """Return the offset decision of the room sensor, or None if undecided.

    The room temperature is read first, so its resolver has seen the latest
    value. Each sensor entity reads its own property, so the outdoor or a
    coil value can be read before the room value in a poll.
    """
    room = feature.device.features.get(RoomTemperature)
    if room is None:
        return None
    _ = room.value
    return room.resolver.has_offset


class RoomTemperature(_GroupSensor):
    """The temperature in the room, in Celsius."""

    def __init__(
        self,
        columns: tuple[GreeProp, ...] = (
            GreeProp.SENSOR_INDOOR_TEMPERATURE_1,
            GreeProp.SENSOR_INDOOR_TEMPERATURE_2,
        ),
    ) -> None:
        """Prefer TemSen, which the unit regulates on, then EnvTem."""
        super().__init__(columns)
        self.resolver = TempOffsetResolver()

    @override
    def adopt(self, previous: Self) -> None:
        """Keep the offset that the values seen so far decided."""
        self.resolver = previous.resolver

    @override
    def prune(self) -> None:
        """Keep one column. A TemSen that cannot be the room gives way to EnvTem."""
        temsen = self.state.get(GreeProp.SENSOR_INDOOR_TEMPERATURE_1, 0)
        envtem = self.state.get(GreeProp.SENSOR_INDOOR_TEMPERATURE_2, 0)
        if (
            temsen is not None
            and envtem is not None
            and 0 < temsen < IMPLAUSIBLE_TEMSEN_RAW_BELOW
            and envtem >= OFFSET_ENVTEM_RAW_FROM
        ):
            self.state.remove(GreeProp.SENSOR_INDOOR_TEMPERATURE_1)
        super().prune()

    @property
    def value(self) -> int | None:
        """Return the room temperature if available."""
        raw_c = self._raw()
        return int(self.resolver.evaluate(raw_c)) if raw_c is not None else None


class OutdoorTemperature(_GroupSensor):
    """The temperature outside, in Celsius."""

    def __init__(
        self,
        columns: tuple[GreeProp, ...] = (
            GreeProp.SENSOR_OUTSIDE_TEMPERATURE_1,
            GreeProp.SENSOR_OUTSIDE_TEMPERATURE_2,
        ),
    ) -> None:
        """Prefer TemsSenOut, then OutEnvTem."""
        super().__init__(columns)
        low, high = OUTDOOR_TEMPERATURE_WINDOW_C
        self.resolver = TempOffsetResolver(
            indoor_min=low, indoor_max=high, assume_offset=True
        )

    @override
    def adopt(self, previous: Self) -> None:
        """Keep the lowest and highest value seen."""
        self.resolver = previous.resolver

    @property
    def value(self) -> int | None:
        """Return the outside temperature if available."""
        raw_c = self._raw()
        if raw_c is None:
            return None
        return int(self.resolver.evaluate(raw_c, assume_offset=_room_has_offset(self)))


class Humidity(_GroupSensor):
    """The humidity in the room, in percent."""

    def __init__(
        self,
        columns: tuple[GreeProp, ...] = (
            GreeProp.SENSOR_HUMIDITY_1,
            GreeProp.SENSOR_HUMIDITY_2,
        ),
    ) -> None:
        """Prefer DwatSen, then HumSen."""
        super().__init__(columns)

    @property
    def value(self) -> int | None:
        """Return the humidity if available."""
        return self._raw()


class Fault(Feature):
    """The error display of the unit: 0 means no error."""

    def __init__(self, column: GreeProp = GreeProp.SENSOR_FAULT) -> None:
        """Use this column."""
        super().__init__([column])
        self.column = column

    @property
    def value(self) -> bool:
        """Return True if the unit reports an error."""
        return self.state.get_bool(self.column)


class CompressorFrequency(Feature):
    """The compressor frequency in Hz, 0 while the compressor rests.

    The column is kept when the unit answers it, also at 0: it is 0 while the
    compressor rests, so a 0 at bind does not prove that the unit has no
    frequency. Some units answer 0 at all times (issue 615). So the user turns
    the frequency on as a feature, and a repair issue tells the user when the
    frequency stays 0.
    """

    def __init__(self, column: GreeProp = GreeProp.SENSOR_COMPRESSOR_FREQUENCY) -> None:
        """Use this column."""
        super().__init__([column])
        self.column = column
        # True once the frequency was above 0. The coordinator uses it to
        # raise a repair issue for a unit that always answers 0 (issue 615).
        self.seen = False

    @override
    def adopt(self, previous: Self) -> None:
        """Keep whether the frequency was ever above 0."""
        self.seen = previous.seen

    @property
    def has_data(self) -> bool:
        """Return True if the device answers the column."""
        return self.state.supports(self.column)

    @property
    def value(self) -> int | None:
        """Return the frequency in Hz, or None without compressor data."""
        if not self.has_data:
            return None
        return self.state.get(self.column)

    @property
    def running(self) -> bool | None:
        """Return True while the compressor runs, None without compressor data.

        A 0 means "stopped" at once, also before the frequency was ever above
        0 (issue 687).
        """
        frequency = self.value
        if frequency is None:
            return None
        return frequency > 0

    @override
    def on_status(self, status: Mapping[str, Any]) -> None:
        """Note a frequency above 0. None when the unit does not send the column."""
        if (self.value or 0) > 0:
            self.seen = True


class _TelemetryTemperature(Feature):
    """A compressor or coil temperature in Celsius, kept only when it is not 0."""

    def __init__(self, column: GreeProp) -> None:
        """Use this column, with the plausible window of its sensor."""
        super().__init__([column])
        self.column = column
        low, high = TELEMETRY_TEMPERATURE_WINDOWS_C[column]
        self.resolver = TempOffsetResolver(
            indoor_min=low, indoor_max=high, assume_offset=True
        )

    @override
    def adopt(self, previous: Self) -> None:
        """Keep the lowest and highest value seen."""
        self.resolver = previous.resolver

    @override
    def prune(self) -> None:
        """Drop the column when the unit answers 0: a unit without it does that."""
        self.state.invalidate_missing_property_group([self.column])

    @property
    def value(self) -> int | None:
        """Return the temperature if available."""
        if not self.state.supports(self.column):
            return None
        raw_c = self.state.get(self.column)
        if raw_c is None:
            return None
        return int(self.resolver.evaluate(raw_c, assume_offset=_room_has_offset(self)))


class CompressorTemperature(_TelemetryTemperature):
    """The temperature of the compressor."""

    def __init__(
        self, column: GreeProp = GreeProp.SENSOR_COMPRESSOR_TEMPERATURE
    ) -> None:
        """Use this column."""
        super().__init__(column)


class IndoorCoilTemperature(_TelemetryTemperature):
    """The temperature of the coil of the indoor unit."""

    def __init__(
        self, column: GreeProp = GreeProp.SENSOR_INDOOR_COIL_TEMPERATURE
    ) -> None:
        """Use this column."""
        super().__init__(column)


class OutdoorCoilTemperature(_TelemetryTemperature):
    """The temperature of the coil of the outdoor unit."""

    def __init__(
        self, column: GreeProp = GreeProp.SENSOR_OUTDOOR_COIL_TEMPERATURE
    ) -> None:
        """Use this column."""
        super().__init__(column)


class EnergyTotal(Feature):
    """The cumulative energy use, in kWh."""

    def __init__(
        self,
        enabled_column: GreeProp = GreeProp.SENSOR_ENERGY_ENABLED,
        total_column: GreeProp = GreeProp.SENSOR_ENERGY_TOTAL,
    ) -> None:
        """Use the flag that says the unit has a meter, and the total."""
        super().__init__([enabled_column, total_column])
        self.enabled_column = enabled_column
        self.total_column = total_column

    @override
    def prune(self) -> None:
        """Keep or drop the energy columns after the bind status.

        The flag is kept only when it is not 0: it says that the unit has an
        energy meter. With it, the total is kept at 0 too, because a new unit
        starts at 0. Without it, a total of 0 is dropped: a unit without a
        meter can answer 0 for the column, like the compressor telemetry.
        Some units answer the flag as 1 in status polls while sending the
        total only in unsolicited MQTT status pushes (seen on firmware 2.07,
        protocol 3.2.M). So with the flag at 1 a pushed total is accepted even
        when the status poll of the bind left it out, but only over a
        transport that delivers pushes. Over UDP no total would ever arrive,
        so the flag is dropped too and the unit gets no energy sensor.
        """
        state = self.state
        state.invalidate_missing_property_group([self.enabled_column])
        if not state.detects(self.enabled_column):
            state.invalidate_missing_property_group([self.total_column])
        elif not state.detects(self.total_column):
            transport = self.device.transport
            if transport is not None and transport.pushes_status:
                state.accept_pushed(self.total_column)
            else:
                state.remove(self.enabled_column)

    @property
    def value(self) -> float | None:
        """Return the total in kWh if available."""
        if not self.state.supports(self.total_column):
            return None
        raw = self.state.get(self.total_column)
        if raw is None or raw < 0:
            return None
        return round(raw * ENERGY_SCALE, 1)
