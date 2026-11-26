"""Tests for sounds.py (run: python test_sounds.py). Nothing is played."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sounds as S

DISCORD = r"C:#Users#me#AppData#Local#Discord#app-1.0.9270#Discord.exe"
OLD_DISCORD = r"C:#Users#me#AppData#Local#Discord#app-1.0.9227#Discord.exe"
BROADCAST = r"C:#Program Files#NVIDIA Corporation#NVIDIA Broadcast#NVIDIA Broadcast.exe"


def _exe(name):
    return os.path.normcase(name.replace("#", "\\"))


def test_call_app_with_the_mic_open_is_a_call():
    assert S.in_call([(DISCORD, False)], {_exe(DISCORD)})
    assert S.in_call([("MSTeams_8wekyb3d8bbwe", True)], set())   # Store Teams: no exe to check


def test_always_on_mic_tools_are_not_a_call():
    assert not S.in_call([(BROADCAST, False), (r"C:#Tools#Retarvis.exe", False)],
                         {_exe(BROADCAST), _exe(r"C:#Tools#Retarvis.exe")})


def test_stale_entry_from_an_old_discord_is_not_a_call():
    """Windows leaves 'in use' behind for a Discord folder an update replaced."""
    assert not S.in_call([(OLD_DISCORD, False)], {_exe(DISCORD)})


def test_ding_ships_as_wav_and_scales():
    assert S.DING_FILE.endswith("ding.wav") and os.path.exists(S.DING_FILE)
    full, half = S.ding_wav(100), S.ding_wav(50)
    assert full[:4] == b"RIFF" and len(full) == len(half)
    at = full.find(b"data") + 8
    loud = max(abs(v) for v in struct.unpack(f"<{(len(full) - at) // 2}h", full[at:]))
    quiet = max(abs(v) for v in struct.unpack(f"<{(len(half) - at) // 2}h", half[at:]))
    assert abs(quiet - loud / 2) <= 1, (loud, quiet)


def test_nothing_plays_during_a_call():
    import winsound
    played = []
    real_play, real_in_call = winsound.PlaySound, S.in_call
    winsound.PlaySound = lambda data, flags: played.append(data)
    try:
        S.in_call = lambda: True
        S._play_blocking("chime", 60)
        S._play_blocking("ding", 60)
        assert not played
        S.in_call = lambda: False
        S._play_blocking("chime", 60)
        S._play_blocking("ding", 60)
        assert len(played) == 2
    finally:
        winsound.PlaySound, S.in_call = real_play, real_in_call


def test_no_pygame_mixer_anywhere():
    """pygame.mixer kept the speakers open for good: Bluetooth headphones then
    can't drop into call mode, so a Discord call goes silent."""
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("sounds.py", "StatsUI.py", "deck_confirm.py", "TCGLiveMonitor.py", "OverlayUI.py"):
        with open(os.path.join(here, name), encoding="utf-8") as fh:
            assert "mixer.init" not in fh.read(), name


if __name__ == "__main__":
    failures = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {name}: {exc}")
    print(f"\n{'All passed' if not failures else f'{failures} failed'}")
    sys.exit(1 if failures else 0)
