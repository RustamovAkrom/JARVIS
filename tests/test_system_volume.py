"""System volume: the same questions and commands on each system."""

from types import SimpleNamespace

import pytest

from core.system import volume


class Endpoint:
    level = 0.43

    def GetMasterVolumeLevelScalar(self):
        return self.level

    def SetMasterVolumeLevelScalar(self, value, _context):
        self.level = value


@pytest.fixture
def system(monkeypatch):
    calls = []

    def use(name, output="", code=0):
        def run(command, **_):
            calls.append(command)
            return SimpleNamespace(stdout=output, stderr="", returncode=code)

        monkeypatch.setattr(volume, "_OS", name)
        monkeypatch.setattr(volume.subprocess, "run", run)
        return calls

    return use


def test_windows_uses_the_number_of_the_slider(monkeypatch):
    endpoint = Endpoint()
    monkeypatch.setattr(volume, "_OS", "Windows")
    monkeypatch.setattr(volume, "_win_endpoint_volume", lambda: endpoint)
    assert volume.volume_get() == 43
    volume.volume_set(140)
    assert volume.volume_get() == 100


@pytest.mark.parametrize(
    ("name", "output"),
    [("Darwin", "37\n"), ("Linux", "Volume: front-left: 24248 /  37% / -25.9 dB")],
)
def test_other_systems_read_a_percentage(system, name, output):
    system(name, output)
    assert volume.volume_get() == 37


@pytest.mark.parametrize("name", ["Darwin", "Linux"])
def test_an_unreadable_volume_is_unknown_not_zero(system, name):
    system(name, "no sound server")
    assert volume.volume_get() is None


def test_a_missing_program_is_unknown(monkeypatch):
    def missing(*_, **__):
        raise FileNotFoundError("pactl")

    monkeypatch.setattr(volume, "_OS", "Linux")
    monkeypatch.setattr(volume.subprocess, "run", missing)
    assert volume.volume_get() is None
    assert volume.volume_mute_get() is None


@pytest.mark.parametrize("name", ["Darwin", "Linux"])
def test_a_rejected_mute_is_an_error(system, name):
    system(name, code=1)
    with pytest.raises(RuntimeError):
        volume.volume_mute(True)


def test_linux_sets_the_default_output(system):
    calls = system("Linux")
    volume.volume_set(20)
    volume.volume_mute(False)
    assert calls == [
        ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "20%"],
        ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"],
    ]
