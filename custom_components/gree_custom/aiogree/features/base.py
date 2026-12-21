"""The base of a feature component, and the set of features of one device.

A feature is one thing a unit can do or report: power, the mode, the fan
speed, turbo, a sensor. It owns its columns, how it reads and writes them, and
its rules. A kind of unit (a standalone AC, a VRF indoor unit, the ducted unit
of a zone controller, a zone) is a list of features with its own settings, see
kinds.py. See docs/architecture.md, section Feature components.
"""

from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import TYPE_CHECKING, Any, ClassVar, Self, TypeVar, overload, override

from ..api import GreeProp
from ..errors import GreeFeatureUnavailable

if TYPE_CHECKING:
    from ..device import GreeDevice
    from ..device_state import DeviceState


class Feature:
    """One thing a unit can do or report.

    The columns are settings of the constructor, so a kind of unit can use
    other columns for the same feature.
    """

    # True for a feature that is only written, never read: the beeper. A unit
    # never reports it, so the filter after the bind always keeps it.
    write_only: ClassVar[bool] = False

    def __init__(
        self,
        columns: Sequence[GreeProp] = (),
        *,
        hold_after_write: float | None = None,
    ) -> None:
        """Set up the feature.

        Args:
            columns: The columns the feature reads and writes.
            hold_after_write: Seconds to keep showing a value this feature
                wrote, until the unit reports it. None, the default, means no
                hold. No feature uses it yet. The hold of every value sent to
                a sub-unit comes from the connection, not from here.

        """
        self._columns: tuple[GreeProp, ...] = tuple(columns)
        self.hold_after_write = hold_after_write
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
    def aliases(self) -> Mapping[GreeProp, GreeProp]:
        """Columns that this feature answers for with another column.

        A zone controller has turbo as a fan speed: asked about Tur, the device
        looks at WdSpd. Empty for most features.
        """
        return {}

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

        The list is built again at every full bind. What a feature learned or
        was told outside the bind, such as a user option or the Quiet value
        the unit takes, must survive that. The default keeps nothing.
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
        filter after the bind keeps a feature only when this is True.
        """
        return any(self.state.detects(column) for column in self._columns)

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

    def supports(self, column: GreeProp) -> bool:
        """Return True if the device reads and writes this column (issue 633)."""
        return self.device.supports_property(column)


F = TypeVar("F", bound=Feature)


class FeatureSet:
    """The features of one device, looked up by their class.

    `get(X)` returns the feature or None. `[X]` returns it or raises
    GreeFeatureUnavailable. A lookup by a base class also finds a subclass, so
    `get(Power)` finds the damper of a zone.
    """

    def __init__(self, features: Sequence[Feature] = ()) -> None:
        """Keep the features in their order. The order is the order of the rules."""
        self._features: tuple[Feature, ...] = tuple(features)
        # True while a user write is passed on. See tell_others.
        self._telling = False

    def __iter__(self) -> Iterator[Feature]:
        """Go over the features in their order."""
        return iter(self._features)

    def __len__(self) -> int:
        """Return how many features there are."""
        return len(self._features)

    def __contains__(self, kind: object) -> bool:
        """Return True if a feature of this class is in the set."""
        return isinstance(kind, type) and self._find(kind) is not None

    @override
    def __repr__(self) -> str:
        """List the features, for the debug log."""
        return f"[{', '.join(repr(f) for f in self._features)}]"

    def _find(self, kind: type) -> Feature | None:
        return next((f for f in self._features if isinstance(f, kind)), None)

    @overload
    def get(self, kind: type[F]) -> F | None: ...

    @overload
    def get(self, kind: type[F], default: F) -> F: ...

    def get(self, kind: type[F], default: F | None = None) -> F | None:
        """Return the feature of this class, or the default when there is none."""
        found = self._find(kind)
        return found if isinstance(found, kind) else default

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
