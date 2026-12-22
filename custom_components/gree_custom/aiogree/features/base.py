"""The base of a feature component, and the set of features of one device.

A feature is one thing a unit can do or report: power, the mode, the fan
speed, turbo, a sensor. It owns its columns, how it reads and writes them, and
its rules. A kind of unit (a standalone AC, a VRF indoor unit, the ducted unit
of a zone controller, a zone) is a list of features with its own settings, see
kinds.py. See docs/architecture.md, section Feature components.
"""

from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import TYPE_CHECKING, Any, ClassVar, Self, TypeVar, override

from ..api import GreeProp, OperationMode
from ..errors import GreeFeatureUnavailable

if TYPE_CHECKING:
    from ..device import GreeDevice
    from ..device_state import DeviceState


class Feature:
    """One thing a unit can do or report.

    The columns are settings of the constructor, so a kind of unit can use
    other columns for the same feature. Every feature can be made without
    arguments. It then has its default columns: the poll list is made from
    those, before the bind tells the kind of unit.
    """

    # The operation modes in which the unit has this feature. None means every
    # mode. Ask in_its_modes() in mode.py.
    modes: ClassVar[tuple[OperationMode, ...] | None] = None
    # Features this one cannot work without. Their columns are polled with it,
    # and the options form only offers it when the unit has them too.
    needs: ClassVar[tuple[type[Feature], ...]] = ()

    def __init__(self, columns: Sequence[GreeProp] = ()) -> None:
        """Set up the feature with the columns it reads and writes."""
        self._columns: tuple[GreeProp, ...] = tuple(columns)
        self._device: GreeDevice | None = None

    @override
    def __repr__(self) -> str:
        """Name the feature and its columns, for the debug log."""
        return f"{type(self).__name__}({', '.join(self._columns)})"

    @property
    def columns(self) -> tuple[GreeProp, ...]:
        """The columns this feature reads and writes."""
        return self._columns

    @property
    def main_columns(self) -> tuple[GreeProp, ...]:
        """The columns that tell whether the unit has this feature.

        Every column by default. A feature with a helper column, such as the
        target of humidity control, leaves that one out.
        """
        return self._columns

    def attach(self, device: GreeDevice) -> None:
        """Connect the feature to the device whose state it reads and writes."""
        self._device = device

    @property
    def device(self) -> GreeDevice:
        """The device this feature belongs to."""
        if self._device is None:
            raise GreeFeatureUnavailable(f"{self!r} is not attached to a device")
        return self._device

    @property
    def state(self) -> DeviceState:
        """The state of the device this feature belongs to."""
        return self.device.state

    def adopt(self, previous: Self) -> None:
        """Take over what the same feature of the list before this one learned.

        The list is built again when a bind finds another kind of unit. A user
        option that was set before the bind must survive that. The default
        keeps nothing.
        """

    def prune(self) -> None:
        """Drop the columns the unit does not really use, after the bind status.

        Runs before the capabilities are applied, on the full poll list. The
        default drops nothing: the device already dropped every column the
        unit did not answer.
        """

    def answered(self) -> bool:
        """Return True if the unit answered a column of this feature at bind.

        This is detection, not support: the capabilities do not count. The
        filter after the bind keeps a feature only when this is True. A column
        that is only written, such as the beeper, always counts as answered.
        """
        return any(self.state.detects(column) for column in self._columns)

    def offered(self) -> bool:
        """Return True if the options form offers this feature to the user.

        This is detection too, so a feature the user turned off is still
        offered. It is stricter than answered(): the unit must answer every
        main column, and have the features this one needs.
        """
        return all(self.state.detects(column) for column in self.main_columns) and all(
            self.device.features.offers(needed) for needed in self.needs
        )

    def supported(self) -> bool:
        """Return True if the unit has this feature and the user configured it.

        Only then are its columns polled and written (issue 633). The entities
        and the rules that write a column of another feature ask this.
        """
        return any(self.state.supports(column) for column in self.main_columns)

    @property
    def overrides_fan_and_target(self) -> bool:
        """Return True while this feature makes the unit ignore the fan and the target."""
        return False

    def on_status(self, status: Mapping[str, Any]) -> None:
        """Look at a status that was polled or pushed. The default does nothing."""

    def on_user_write(self, source: Feature, value: object) -> None:
        """Apply the rules of this feature to a user write of another feature.

        A user write of a feature (its set()) calls this on every other feature
        of the device, in the order of the kind list. A rule writes only the
        own columns of this feature, through its write(), which tells nobody.
        So only a user write is passed on, never a write that a rule made. The
        default has no rules.
        """

    def tell_others(self, value: object) -> None:
        """Pass a user write of this feature on to the other features."""
        self.device.features.tell_others(self, value)


class ColumnFeature(Feature):
    """A feature that is one column."""

    default_column: ClassVar[GreeProp]

    def __init__(self, column: GreeProp | None = None) -> None:
        """Use this column, or the default column of the feature."""
        self.column = self.default_column if column is None else column
        super().__init__([self.column])


class OnOffFeature(ColumnFeature):
    """A feature that is one on/off column: 0 is off, 1 is on, no rules."""

    @property
    def value(self) -> bool:
        """Return True if the feature is on."""
        return self.state.get_bool(self.column)

    def set(self, value: bool) -> None:
        """Turn the feature on or off."""
        self.tell_others(value)
        self.state.set_bool(self.column, value)


F = TypeVar("F", bound=Feature)


class FeatureSet:
    """The features of one device, looked up by their class.

    `get(X)` returns the feature, or None when the unit does not have it.
    `[X]` returns it or raises GreeFeatureUnavailable. `supported(X)` also
    needs the user to have configured it. A lookup by a base class also finds
    a subclass.
    """

    def __init__(self, features: Sequence[Feature] = ()) -> None:
        """Keep the features in their order. The order is the order of the rules."""
        self._features: tuple[Feature, ...] = tuple(features)
        # True while a user write is passed on. See tell_others.
        self._telling = False

    def __iter__(self) -> Iterator[Feature]:
        """Go over the features in their order."""
        return iter(self._features)

    def __contains__(self, kind: object) -> bool:
        """Return True if a feature of this class is in the set."""
        return isinstance(kind, type) and self._find(kind) is not None

    @override
    def __repr__(self) -> str:
        """List the features, for the debug log."""
        return f"[{', '.join(repr(f) for f in self._features)}]"

    def _find(self, kind: type) -> Feature | None:
        return next((f for f in self._features if isinstance(f, kind)), None)

    def get(self, kind: type[F]) -> F | None:
        """Return the feature of this class, or None when the unit has none."""
        found = self._find(kind)
        return found if isinstance(found, kind) else None

    def supported(self, kind: type[F]) -> F | None:
        """Return the feature when the unit has it and the user configured it."""
        found = self.get(kind)
        return found if found is not None and found.supported() else None

    def offers(self, kind: type[Feature]) -> bool:
        """Return True if the options form offers this feature, see Feature.offered."""
        found = self.get(kind)
        return found is not None and found.offered()

    @property
    def fan_and_target_ignored(self) -> bool:
        """Return True while energy saving or smart heat is on.

        The unit then ignores the fan speed, turbo, quiet and the target.
        """
        return any(feature.overrides_fan_and_target for feature in self._features)

    def __getitem__(self, kind: type[F]) -> F:
        """Return the feature of this class, or raise GreeFeatureUnavailable."""
        found = self._find(kind)
        if not isinstance(found, kind):
            raise GreeFeatureUnavailable(f"The device has no {kind.__name__}")
        return found

    def tell_others(self, source: Feature, value: object) -> None:
        """Call on_user_write on every feature but the source, in their order.

        The guard: while one user write is passed on, a second one is not.
        A rule should only use write(), which tells nobody, but if a rule
        calls set() of another feature by mistake, that write does not start
        a second round of rules.
        """
        if self._telling:
            return
        self._telling = True
        try:
            for feature in self._features:
                if feature is not source:
                    feature.on_user_write(source, value)
        finally:
            self._telling = False

    def keep(self, keep: Callable[[Feature], bool]) -> FeatureSet:
        """Return a new set with the features for which `keep` is True."""
        return FeatureSet([f for f in self._features if keep(f)])
