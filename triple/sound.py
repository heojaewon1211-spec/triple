"""The volume as a number, and music that stops when it plays (Windows).

The keys cannot do either: a volume key goes one step from wherever it is, and the play key is one switch for both,
so "노래 멈춰" while nothing plays would start it. Raises OSError when this PC cannot say (no speaker, no player).
"""

from __future__ import annotations

import sys


def _volume():
    """The master volume of the speaker in use (IAudioEndpointVolume)."""
    if sys.platform != "win32":
        raise OSError("the volume is for Windows")
    from ctypes import HRESULT, POINTER, c_float, c_uint, c_void_p
    from ctypes.wintypes import BOOL, DWORD

    import comtypes
    from comtypes import COMMETHOD, GUID, IUnknown

    class Volume(IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], c_void_p, "n")),
                     COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], c_void_p, "n")),
                     COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(c_uint), "n")),
                     COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], c_float, "db"), (["in"], c_void_p, "who")),
                     COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float, "part"), (["in"], c_void_p, "who")),
                     COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(c_float), "db")),
                     COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float), "part")),
                     COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], c_uint, "c"), (["in"], c_float, "db"), (["in"], c_void_p, "who")),
                     COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], c_uint, "c"), (["in"], c_float, "part"), (["in"], c_void_p, "who")),
                     COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], c_uint, "c"), (["out"], POINTER(c_float), "db")),
                     COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], c_uint, "c"), (["out"], POINTER(c_float), "part")),
                     COMMETHOD([], HRESULT, "SetMute", (["in"], BOOL, "mute"), (["in"], c_void_p, "who")),
                     COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(BOOL), "mute"))]

    class Device(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], DWORD, "ctx"),
                               (["in"], c_void_p, "with"), (["out"], POINTER(POINTER(IUnknown)), "it"))]

    class Devices(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], DWORD, "flow"), (["in"], DWORD, "state"),
                               (["out"], POINTER(c_void_p), "all")),
                     COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], DWORD, "flow"), (["in"], DWORD, "role"),
                               (["out"], POINTER(POINTER(Device)), "it"))]

    try:
        comtypes.CoInitialize()
        found = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), Devices, comtypes.CLSCTX_ALL)
        speaker = found.GetDefaultAudioEndpoint(0, 1)  # what plays, for music
        return speaker.Activate(Volume._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(Volume)
    except comtypes.COMError as exc:
        raise OSError(f"no speaker to set ({exc.hresult & 0xFFFFFFFF:#x})") from None


def volume() -> int:
    return round(_volume().GetMasterVolumeLevelScalar() * 100)


def set_volume(percent: int) -> int:
    """Sets it, also when it was muted; what it was before."""
    v = _volume()
    before = round(v.GetMasterVolumeLevelScalar() * 100)
    v.SetMasterVolumeLevelScalar(percent / 100, None)
    v.SetMute(percent == 0, None)
    return before


def set_mute(on: bool) -> None:
    v = _volume()
    v.SetMute(bool(on), None)
    if not on and v.GetMasterVolumeLevelScalar() < 0.02:  # not muted, and still nothing to hear
        v.SetMasterVolumeLevelScalar(0.2, None)


def music(play: bool) -> bool:
    """Pause every player that plays, or go on with the one that was paused last. False: there was none."""
    if sys.platform != "win32":
        raise OSError("players are for Windows")
    import asyncio

    try:
        from winrt.windows.media.control import (GlobalSystemMediaTransportControlsSessionManager as Players,
                                                 GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status)
    except ImportError as exc:
        raise OSError(str(exc)) from None

    async def go() -> bool:
        players = await Players.request_async()
        want = Status.PAUSED if play else Status.PLAYING
        those = [p for p in players.get_sessions() if p.get_playback_info().playback_status == want]
        if play:
            now = players.get_current_session()
            mine = [p for p in those if now is not None and p.source_app_user_model_id == now.source_app_user_model_id]
            those = (mine or those)[:1]
        did = [await (p.try_play_async() if play else p.try_pause_async()) for p in those]
        return any(did)

    return asyncio.run(go())
