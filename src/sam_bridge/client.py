"""Pythonic wrappers around the Steam client interfaces, mirroring SAM.API.

Sequencing follows SAM.API/Client.cs's Initialize(): load steamclient,
CreateInterface("SteamClient018"), create a pipe, connect to the global
user, fetch SteamUtils/SteamUser/SteamUserStats/SteamApps off of that.
"""

from __future__ import annotations

import ctypes
import os
from typing import Callable

from . import interfaces
from .exceptions import ClientInitializeError
from .native import SteamNative, vtable_function


def _encode(name: str) -> bytes:
    return name.encode("utf-8")


class InterfaceWrapper:
    _VTABLE: list[str] = []

    def __init__(self, address: int):
        if not address:
            raise RuntimeError(f"{type(self).__name__}: null interface pointer")
        self.address = address

    def _fn(self, name: str, restype, *argtypes) -> Callable:
        slot = self._VTABLE.index(name)
        return vtable_function(self.address, slot, restype, *argtypes)

    def _call(self, name: str, restype, argtypes: list, args: tuple):
        fn = self._fn(name, restype, *argtypes)
        return fn(self.address, *args)


class SteamUtils(InterfaceWrapper):
    _VTABLE = interfaces.STEAMUTILS005

    def get_app_id(self) -> int:
        return self._call("GetAppID", ctypes.c_uint32, [], ())


class SteamUser(InterfaceWrapper):
    _VTABLE = interfaces.STEAMUSER012

    def get_steam_id(self) -> int:
        # SAM's C# delegate models this as `void GetSteamID(out ulong)`, matching
        # MSVC's ABI for returning the small CSteamID struct via a hidden output
        # pointer. On macOS's System V ABI a trivial 8-byte struct is returned
        # directly in a register instead, so we call it as a plain uint64 return.
        return self._call("GetSteamID", ctypes.c_uint64, [], ())


class SteamApps(InterfaceWrapper):
    """Wraps ISteamApps001 (GetAppData) and ISteamApps008 (IsSubscribedApp, etc).

    Valve's real client exposes both versions side by side on the same
    object in practice for this vtable range; SAM keeps them as separate
    wrapper classes fetched from two different version strings. We do the
    same to stay honest about which methods came from which version.
    """

    _VTABLE = interfaces.STEAMAPPS008

    def is_subscribed_app(self, app_id: int) -> bool:
        return self._call("IsSubscribedApp", ctypes.c_bool, [ctypes.c_uint32], (app_id,))

    def get_current_game_language(self) -> str:
        ptr = self._call("GetCurrentGameLanguage", ctypes.c_char_p, [], ())
        return ptr.decode("utf-8") if ptr else ""


class SteamAppsData(InterfaceWrapper):
    _VTABLE = interfaces.STEAMAPPS001

    def get_app_data(self, app_id: int, key: str) -> str | None:
        buf = ctypes.create_string_buffer(1024)
        result = self._call(
            "GetAppData",
            ctypes.c_int32,
            [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int32],
            (app_id, _encode(key), buf, 1024),
        )
        return buf.value.decode("utf-8", errors="replace") if result else None


class SteamUserStats(InterfaceWrapper):
    _VTABLE = interfaces.STEAMUSERSTATS013

    def request_user_stats(self, steam_id: int) -> int:
        return self._call("RequestUserStats", ctypes.c_uint64, [ctypes.c_uint64], (steam_id,))

    def get_achievement_and_unlock_time(self, name: str) -> tuple[bool, bool, int]:
        achieved = ctypes.c_bool()
        unlock_time = ctypes.c_uint32()
        ok = self._call(
            "GetAchievementAndUnlockTime",
            ctypes.c_bool,
            [ctypes.c_char_p, ctypes.POINTER(ctypes.c_bool), ctypes.POINTER(ctypes.c_uint32)],
            (_encode(name), ctypes.byref(achieved), ctypes.byref(unlock_time)),
        )
        return ok, achieved.value, unlock_time.value

    def set_achievement(self, name: str, state: bool) -> bool:
        method = "SetAchievement" if state else "ClearAchievement"
        return self._call(method, ctypes.c_bool, [ctypes.c_char_p], (_encode(name),))

    def get_stat_int(self, name: str) -> tuple[bool, int]:
        value = ctypes.c_int32()
        ok = self._call(
            "GetStatInteger",
            ctypes.c_bool,
            [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int32)],
            (_encode(name), ctypes.byref(value)),
        )
        return ok, value.value

    def get_stat_float(self, name: str) -> tuple[bool, float]:
        value = ctypes.c_float()
        ok = self._call(
            "GetStatFloat",
            ctypes.c_bool,
            [ctypes.c_char_p, ctypes.POINTER(ctypes.c_float)],
            (_encode(name), ctypes.byref(value)),
        )
        return ok, value.value

    def set_stat_int(self, name: str, value: int) -> bool:
        return self._call(
            "SetStatInteger", ctypes.c_bool, [ctypes.c_char_p, ctypes.c_int32], (_encode(name), value)
        )

    def set_stat_float(self, name: str, value: float) -> bool:
        return self._call(
            "SetStatFloat", ctypes.c_bool, [ctypes.c_char_p, ctypes.c_float], (_encode(name), value)
        )

    def store_stats(self) -> bool:
        return self._call("StoreStats", ctypes.c_bool, [], ())

    def reset_all_stats(self, achievements_too: bool) -> bool:
        return self._call(
            "ResetAllStats", ctypes.c_bool, [ctypes.c_bool], (achievements_too,)
        )


class SteamClient(InterfaceWrapper):
    _VTABLE = interfaces.STEAMCLIENT018

    def create_steam_pipe(self) -> int:
        return self._call("CreateSteamPipe", ctypes.c_int32, [], ())

    def release_steam_pipe(self, pipe: int) -> bool:
        return self._call("ReleaseSteamPipe", ctypes.c_bool, [ctypes.c_int32], (pipe,))

    def connect_to_global_user(self, pipe: int) -> int:
        return self._call("ConnectToGlobalUser", ctypes.c_int32, [ctypes.c_int32], (pipe,))

    def release_user(self, pipe: int, user: int) -> None:
        self._call("ReleaseUser", None, [ctypes.c_int32, ctypes.c_int32], (pipe, user))

    def _get_versioned(self, slot_name: str, version: str, *extra_args) -> int:
        argtypes = [ctypes.c_int32] * len(extra_args) + [ctypes.c_char_p]
        return self._call(
            slot_name, ctypes.c_void_p, argtypes, (*extra_args, _encode(version))
        )

    def get_steam_utils(self, pipe: int, version: str = "SteamUtils005") -> SteamUtils:
        return SteamUtils(self._get_versioned("GetISteamUtils", version, pipe))

    def get_steam_user(self, user: int, pipe: int, version: str = "SteamUser012") -> SteamUser:
        return SteamUser(self._get_versioned("GetISteamUser", version, user, pipe))

    def get_steam_user_stats(
        self, user: int, pipe: int, version: str = "STEAMUSERSTATS_INTERFACE_VERSION013"
    ) -> SteamUserStats:
        return SteamUserStats(self._get_versioned("GetISteamUserStats", version, user, pipe))

    def get_steam_apps(self, user: int, pipe: int, version: str) -> int:
        # NOTE: unlike GetISteamUser/Utils/UserStats, SAM's C# reference omits
        # the `self` argument here when calling this vtable slot (see
        # SAM.API/Wrappers/SteamClient018.cs GetISteamApps<T>) -- almost
        # certainly a latent bug upstream, harmless on Windows x64 by luck of
        # register layout but not something we should replicate. We pass
        # self consistently, matching the other Get* methods and the actual
        # C++ ABI.
        return self._call(
            "GetISteamApps",
            ctypes.c_void_p,
            [ctypes.c_int32, ctypes.c_int32, ctypes.c_char_p],
            (user, pipe, _encode(version)),
        )

    def get_steam_apps001(self, user: int, pipe: int) -> SteamAppsData:
        return SteamAppsData(self.get_steam_apps(user, pipe, "STEAMAPPS_INTERFACE_VERSION001"))

    def get_steam_apps008(self, user: int, pipe: int) -> SteamApps:
        return SteamApps(self.get_steam_apps(user, pipe, "STEAMAPPS_INTERFACE_VERSION008"))


class Client:
    """High-level connection, mirroring SAM.API.Client."""

    def __init__(self, native: SteamNative | None = None):
        # Deliberately not loading steamclient.dylib here: it must not be
        # dlopen'd until *after* steam_appid.txt is written in initialize(),
        # since steamclient appears to read that file at load time.
        self._native_override = native
        self.native: SteamNative | None = None
        self.pipe = 0
        self.user = 0
        self.steam_client: SteamClient | None = None
        self.steam_utils: SteamUtils | None = None
        self.steam_user: SteamUser | None = None
        self.steam_user_stats: SteamUserStats | None = None
        self.steam_apps001: SteamAppsData | None = None
        self.steam_apps008: SteamApps | None = None
        self._wrote_appid_file = False

    def initialize(self, app_id: int = 0) -> None:
        # The C# reference only sets the SteamAppId env var, but on this macOS
        # Steam client build that alone leaves ConnectToGlobalUser's registered
        # AppID at 0 -- a steam_appid.txt in the current working directory is
        # what actually makes the impersonation take effect (confirmed by
        # testing against a real owned title). We write it here and clean it
        # up in close()/__exit__ so it doesn't linger.
        if app_id:
            os.environ["SteamAppId"] = str(app_id)
            appid_path = os.path.join(os.getcwd(), "steam_appid.txt")
            if not os.path.exists(appid_path):
                with open(appid_path, "w") as f:
                    f.write(str(app_id))
                self._wrote_appid_file = True

        self.native = self._native_override or SteamNative()
        address = self.native.create_interface("SteamClient018")
        if not address:
            raise ClientInitializeError("CreateSteamClient", "failed to create ISteamClient018")
        self.steam_client = SteamClient(address)

        self.pipe = self.steam_client.create_steam_pipe()
        if not self.pipe:
            raise ClientInitializeError("CreateSteamPipe", "failed to create pipe")

        self.user = self.steam_client.connect_to_global_user(self.pipe)
        if not self.user:
            raise ClientInitializeError(
                "ConnectToGlobalUser",
                "failed to connect to global user -- is Steam running and logged in?",
            )

        self.steam_utils = self.steam_client.get_steam_utils(self.pipe)
        actual_app_id = self.steam_utils.get_app_id()
        if app_id and actual_app_id != app_id:
            raise ClientInitializeError(
                "AppIdMismatch", f"appID mismatch: wanted {app_id}, steamclient reports {actual_app_id}"
            )

        self.steam_user = self.steam_client.get_steam_user(self.user, self.pipe)
        self.steam_user_stats = self.steam_client.get_steam_user_stats(self.user, self.pipe)
        self.steam_apps001 = self.steam_client.get_steam_apps001(self.user, self.pipe)
        self.steam_apps008 = self.steam_client.get_steam_apps008(self.user, self.pipe)

    def run_callbacks(self) -> list[tuple[int, bytes]]:
        """Drain pending callbacks, returning (id, raw_param_bytes) pairs.

        We copy the param bytes out *before* calling free_last_callback --
        the C# reference hands callers the raw pointer and frees immediately
        after on each loop iteration, but nothing stops a caller from reading
        that pointer after it's already been freed/reused. Copying here
        avoids reproducing that use-after-free risk in Python.
        """
        messages = []
        while True:
            ok, msg = self.native.get_callback(self.pipe)
            if not ok:
                break
            data = ctypes.string_at(msg.param, msg.size) if msg.param else b""
            messages.append((msg.id, data))
            self.native.free_last_callback(self.pipe)
        return messages

    def close(self) -> None:
        if self.steam_client and self.pipe:
            if self.user:
                self.steam_client.release_user(self.pipe, self.user)
                self.user = 0
            self.steam_client.release_steam_pipe(self.pipe)
            self.pipe = 0
        if self._wrote_appid_file:
            try:
                os.remove(os.path.join(os.getcwd(), "steam_appid.txt"))
            except OSError:
                pass
            self._wrote_appid_file = False

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
