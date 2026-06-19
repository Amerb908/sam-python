"""Callback payload structs, mirroring SAM.API/Types/*.cs.

These mirror C# structs declared with [StructLayout(Pack = 1)] -- no padding
between fields -- so ctypes needs `_pack_ = 1` too, or UserStatsReceivedMsg's
trailing uint64 would land at the wrong offset.
"""

import ctypes

USER_STATS_RECEIVED = 1101


class UserStatsReceivedMsg(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("game_id", ctypes.c_uint64),
        ("result", ctypes.c_int32),
        ("steam_id_user", ctypes.c_uint64),
    ]


def parse_user_stats_received(data: bytes) -> UserStatsReceivedMsg:
    return UserStatsReceivedMsg.from_buffer_copy(data)
