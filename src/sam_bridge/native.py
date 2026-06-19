"""Low-level loading of Steam's internal steamclient.dylib and vtable plumbing.

This mirrors SAM.API/Steam.cs and NativeWrapper.cs, but for macOS: instead of
LoadLibraryEx + GetProcAddress against steamclient.dll, we dlopen
steamclient.dylib via ctypes.CDLL and pull the same three exports
(CreateInterface, Steam_BGetCallback, Steam_FreeLastCallback).

steamclient.dylib is loaded from the locally-installed Steam client (not the
Steamworks SDK) -- see project memory for why no Valve developer account is
needed for this approach.
"""

from __future__ import annotations

import ctypes
import os


class SteamClientNotFoundError(RuntimeError):
    pass


class CallbackMessage(ctypes.Structure):
    _fields_ = [
        ("user", ctypes.c_int32),
        ("id", ctypes.c_int32),
        ("param", ctypes.c_void_p),
        ("size", ctypes.c_int32),
    ]


def default_steam_install_path() -> str:
    return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Steam")


def steamclient_dylib_path(install_path: str | None = None) -> str:
    install_path = install_path or default_steam_install_path()
    path = os.path.join(
        install_path, "Steam.AppBundle", "Steam", "Contents", "MacOS", "steamclient.dylib"
    )
    if not os.path.isfile(path):
        raise SteamClientNotFoundError(f"steamclient.dylib not found at {path!r}")
    return path


_CreateInterfaceFn = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p)
_GetCallbackFn = ctypes.CFUNCTYPE(
    ctypes.c_bool, ctypes.c_int32, ctypes.POINTER(CallbackMessage), ctypes.POINTER(ctypes.c_int32)
)
_FreeLastCallbackFn = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_int32)


class SteamNative:
    """Owns the loaded steamclient.dylib and its few flat exports."""

    def __init__(self, dylib_path: str | None = None):
        self.path = dylib_path or steamclient_dylib_path()
        self._lib = ctypes.CDLL(self.path)

        self._create_interface = _CreateInterfaceFn(("CreateInterface", self._lib))
        self._get_callback = _GetCallbackFn(("Steam_BGetCallback", self._lib))
        self._free_last_callback = _FreeLastCallbackFn(("Steam_FreeLastCallback", self._lib))

    def create_interface(self, version: str) -> int:
        addr = self._create_interface(version.encode("ascii"), None)
        return addr or 0

    def get_callback(self, pipe: int) -> tuple[bool, CallbackMessage]:
        msg = CallbackMessage()
        call = ctypes.c_int32()
        ok = self._get_callback(pipe, ctypes.byref(msg), ctypes.byref(call))
        return bool(ok), msg

    def free_last_callback(self, pipe: int) -> bool:
        return bool(self._free_last_callback(pipe))


def _read_pointer(address: int, offset: int = 0) -> int:
    ptr = ctypes.cast(address + offset, ctypes.POINTER(ctypes.c_void_p))
    return ptr[0] or 0


def vtable_function(object_address: int, slot: int, restype, *argtypes):
    """Resolve a callable for vtable slot `slot` on the object at `object_address`.

    Equivalent to NativeWrapper<T>.SetupFunctions + GetFunction in the C#
    reference: read the object's vtable pointer, index into it, and bind a
    function pointer with `self` (the object address) as the first argument
    -- the C ABI on macOS/Linux makes "self first" the whole story; there is
    no separate __thiscall to worry about as there was on 32-bit Windows.
    """
    if not object_address:
        raise RuntimeError("null interface object address")

    vtable = _read_pointer(object_address)
    fn_addr = _read_pointer(vtable, slot * ctypes.sizeof(ctypes.c_void_p))
    if not fn_addr:
        raise RuntimeError(f"null function pointer at vtable slot {slot}")

    functype = ctypes.CFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return functype(fn_addr)
