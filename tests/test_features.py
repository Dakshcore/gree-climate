"""Tests for the feature components: the lookup, the filter after bind, adopt."""

# pylint: disable=redefined-outer-name
# A test takes a fixture as an argument with the same name. That is the
# pytest pattern, not shadowing.

from collections.abc import AsyncIterator
from typing import ClassVar, Self, override

from aiogree import device as device_module
from aiogree.api import DeviceType, FanSpeed, GreeProp
from aiogree.device import GreeDevice
from aiogree.errors import GreeError, GreeFeatureUnavailable, GreeUnsupportedState
from aiogree.features import Feature, FeatureSet
from aiogree.features.fan import Fan
from aiogree.transport_udp import GreeUdpTransport
import pytest

from .fakes.device import FakeGreeDevice


class Answered(Feature):
    """A feature on a column the fake answers."""

    def __init__(self) -> None:
        """Use Tur."""
        super().__init__([GreeProp.FEAT_TURBO_MODE])
        self.told = 0

    @override
    def adopt(self, previous: Self) -> None:
        """Keep what the user told the old one."""
        self.told = previous.told


class NotAnswered(Feature):
    """A feature on a column the fake leaves out."""

    def __init__(self) -> None:
        """Use Air."""
        super().__init__([GreeProp.FEAT_FRESH_AIR])


class WriteOnly(Feature):
    """A feature that is only written, like the beeper."""

    write_only: ClassVar[bool] = True

    def __init__(self) -> None:
        """Use the beeper column."""
        super().__init__([GreeProp.BEEPER])


class SubAnswered(Answered):
    """A subclass, found by a lookup of its base class."""


def test_get_returns_the_feature_or_none() -> None:
    """get() is for filters and rules: None means the device has no such feature."""
    answered = Answered()
    features = FeatureSet([answered])

    assert features.get(Answered) is answered
    assert features.get(NotAnswered) is None
    assert Answered in features
    assert NotAnswered not in features


def test_indexing_a_missing_feature_raises_a_gree_error() -> None:
    """[X] is for code that needs the feature, and fails in a way it can catch."""
    with pytest.raises(GreeFeatureUnavailable) as raised:
        _ = FeatureSet([Answered()])[NotAnswered]

    assert isinstance(raised.value, GreeError)


def test_a_lookup_by_the_base_class_finds_a_subclass() -> None:
    """A kind can use a subclass with other settings, and get(Base) still finds it."""
    sub = SubAnswered()
    features = FeatureSet([NotAnswered(), sub])

    assert features.get(Answered) is sub
    assert features[Answered] is sub


def test_a_feature_without_a_device_says_so() -> None:
    """A feature only works once a device attached it."""
    with pytest.raises(GreeFeatureUnavailable):
        _ = Answered().state


@pytest.fixture
def test_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every kind of unit the three test features, after its own ones."""

    real_features_for = device_module.features_for

    def features_for(kind: DeviceType) -> list[Feature]:
        return [*real_features_for(kind), Answered(), NotAnswered(), WriteOnly()]

    monkeypatch.setattr(device_module, "features_for", features_for)


@pytest.fixture
async def unit() -> AsyncIterator[FakeGreeDevice]:
    """Start a fake unit that leaves out Air."""
    fake = FakeGreeDevice(unsupported_props={GreeProp.FEAT_FRESH_AIR.value})
    await fake.start()
    try:
        yield fake
    finally:
        fake.close()


async def bind(device: GreeDevice, unit: FakeGreeDevice) -> GreeUdpTransport:
    """Bind the device to the fake unit."""
    transport = GreeUdpTransport(unit.host, unit.port, max_retries=1, timeout=0.3)
    await device.bind_with_transport(
        local_controller_mac=unit.mac, local_transport=transport
    )
    return transport


@pytest.mark.usefixtures("test_kind")
async def test_the_filter_keeps_what_the_unit_answered(unit: FakeGreeDevice) -> None:
    """After the bind, a feature stays when its column was answered, or it is write-only."""
    device = GreeDevice(name="Study", mac_addr=unit.mac)
    assert {Answered, NotAnswered, WriteOnly} <= {type(f) for f in device.features}

    transport = await bind(device, unit)
    try:
        kept = {type(f) for f in device.features}
        assert {Answered, WriteOnly} <= kept
        assert NotAnswered not in kept
        assert all(f.device is device for f in device.features)
    finally:
        await transport.disconnect()


@pytest.mark.usefixtures("test_kind")
async def test_the_filter_uses_detection_not_the_capabilities(
    unit: FakeGreeDevice,
) -> None:
    """A feature the user did not configure is still answered, so it stays."""
    capabilities = [p for p in GreeProp if p is not GreeProp.FEAT_TURBO_MODE]
    device = GreeDevice(name="Study", mac_addr=unit.mac, capabilities=capabilities)

    transport = await bind(device, unit)
    try:
        assert Answered in device.features
        assert not device.supports_property(GreeProp.FEAT_TURBO_MODE)
    finally:
        await transport.disconnect()


@pytest.mark.usefixtures("test_kind")
async def test_a_new_bind_builds_the_list_again_and_keeps_what_was_learned(
    unit: FakeGreeDevice,
) -> None:
    """The list is built at every full bind. What a feature learned is taken over."""
    device = GreeDevice(name="Study", mac_addr=unit.mac)
    device.features[Answered].told = 7

    transport = await bind(device, unit)
    try:
        first = device.features[Answered]
        assert first.told == 7

        await device.bind_with_transport(
            local_controller_mac=unit.mac, local_transport=transport
        )

        assert device.features[Answered] is not first
        assert device.features[Answered].told == 7
    finally:
        await transport.disconnect()


class HeldPower(Feature):
    """A feature that asks for a hold after each write, as a slow unit would."""

    def __init__(self) -> None:
        """Use Pow, held for a minute."""
        super().__init__([GreeProp.POWER], hold_after_write=60.0)


async def test_a_feature_with_a_hold_keeps_its_value_on_a_standalone_unit(
    unit: FakeGreeDevice, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The hold hook of a feature works without a gateway. No real feature uses it yet."""
    real_features_for = device_module.features_for
    monkeypatch.setattr(
        device_module,
        "features_for",
        lambda kind: [*real_features_for(kind), HeldPower()],
    )
    device = GreeDevice(name="Study", mac_addr=unit.mac)
    transport = await bind(device, unit)
    try:
        assert not device.is_sub_unit
        unit.stale_reads_after_cmd = 100
        device.state.set(GreeProp.POWER, 0)

        await device.push_device_status()

        assert device.gather_diagnostics()["state_held"] == {GreeProp.POWER.value: 0}
        assert device.state.get(GreeProp.POWER) == 0
    finally:
        await transport.disconnect()


def test_a_fan_speed_the_kind_does_not_allow_is_refused() -> None:
    """A kind can limit the fan speeds. The default allows every speed."""
    assert Fan().speeds == tuple(FanSpeed)

    fan = Fan(speeds=(FanSpeed.low, FanSpeed.high))
    fan.attach(GreeDevice(name="Study", mac_addr="a1b2c3d4e5f6"))

    with pytest.raises(GreeUnsupportedState):
        fan.set(FanSpeed.medium)


class Recorder(Feature):
    """Records the user writes it is told about, and can start one itself."""

    def __init__(self, features: FeatureSet | None = None) -> None:
        """Record into a list. With features, pass every write on again."""
        super().__init__()
        self.heard: list[tuple[type[Feature], object]] = []
        self.features = features

    @override
    def on_user_write(self, source: Feature, value: object) -> None:
        """Record the write, and (wrongly) start a second round."""
        self.heard.append((type(source), value))
        if self.features is not None:
            self.features.tell_others(self, value)


def test_a_user_write_is_told_to_every_other_feature_in_order() -> None:
    """The source is left out, and the others hear it in the order of the list."""
    first, second = Recorder(), Recorder()
    source = Answered()
    features = FeatureSet([first, source, second])

    features.tell_others(source, 1)

    assert first.heard == [(Answered, 1)]
    assert second.heard == [(Answered, 1)]


def test_a_rule_does_not_start_a_second_round() -> None:
    """The guard: while one user write is passed on, a second one is not."""
    loud, quiet, source = Recorder(), Recorder(), Answered()
    features = FeatureSet([loud, quiet, source])
    loud.features = features

    features.tell_others(source, 1)

    assert loud.heard == [(Answered, 1)]
    assert quiet.heard == [(Answered, 1)]
