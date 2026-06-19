"""Binary VDF parser + UserGameStatsSchema loader, mirroring SAM.Game/KeyValue.cs
and the schema-walking logic in SAM.Game/Manager.cs's LoadUserGameStatsSchema.

Schema files live at:
  <SteamInstallPath>/appcache/stats/UserGameStatsSchema_<appid>.bin
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field
from enum import IntEnum


class KVType(IntEnum):
    NONE = 0
    STRING = 1
    INT32 = 2
    FLOAT32 = 3
    POINTER = 4
    WIDE_STRING = 5
    COLOR = 6
    UINT64 = 7
    END = 8


@dataclass
class KeyValue:
    name: str = "<root>"
    type: KVType = KVType.NONE
    value: object = None
    valid: bool = False
    children: list["KeyValue"] | None = None

    def get(self, key: str) -> "KeyValue":
        if not self.children:
            return _INVALID
        key_lower = key.lower()
        for child in self.children:
            if child.name.lower() == key_lower:
                return child
        return _INVALID

    def __getitem__(self, key: str) -> "KeyValue":
        return self.get(key)

    def as_string(self, default: str = "") -> str:
        if not self.valid or self.value is None:
            return default
        return str(self.value)

    def as_integer(self, default: int = 0) -> int:
        if not self.valid:
            return default
        if self.type in (KVType.STRING, KVType.WIDE_STRING):
            try:
                return int(self.value)
            except (TypeError, ValueError):
                return default
        if self.type == KVType.INT32:
            return int(self.value)
        if self.type == KVType.FLOAT32:
            return int(self.value)
        if self.type == KVType.UINT64:
            return int(self.value) & 0xFFFFFFFF
        return default

    def as_float(self, default: float = 0.0) -> float:
        if not self.valid:
            return default
        if self.type in (KVType.STRING, KVType.WIDE_STRING):
            try:
                return float(self.value)
            except (TypeError, ValueError):
                return default
        if self.type in (KVType.INT32, KVType.FLOAT32):
            return float(self.value)
        if self.type == KVType.UINT64:
            return float(int(self.value) & 0xFFFFFFFF)
        return default

    def as_boolean(self, default: bool = False) -> bool:
        if not self.valid:
            return default
        if self.type in (KVType.STRING, KVType.WIDE_STRING):
            try:
                return int(self.value) != 0
            except (TypeError, ValueError):
                return default
        if self.type in (KVType.INT32, KVType.FLOAT32):
            return int(self.value) != 0
        if self.type == KVType.UINT64:
            return int(self.value) != 0
        return default


_INVALID = KeyValue()


def _read_cstring_utf8(data: bytes, pos: int) -> tuple[str, int]:
    end = data.index(b"\x00", pos)
    return data[pos:end].decode("utf-8", errors="replace"), end + 1


def _parse_binary(data: bytes, pos: int) -> tuple[KeyValue, int]:
    node = KeyValue(children=[])
    while True:
        type_byte = data[pos]
        pos += 1
        kv_type = KVType(type_byte)
        if kv_type == KVType.END:
            break

        name, pos = _read_cstring_utf8(data, pos)
        current = KeyValue(type=kv_type, name=name)

        if kv_type == KVType.NONE:
            child, pos = _parse_binary(data, pos)
            current.children = child.children
            current.valid = True
        elif kv_type == KVType.STRING:
            current.valid = True
            current.value, pos = _read_cstring_utf8(data, pos)
        elif kv_type == KVType.INT32:
            current.valid = True
            (current.value,) = struct.unpack_from("<i", data, pos)
            pos += 4
        elif kv_type == KVType.UINT64:
            current.valid = True
            (current.value,) = struct.unpack_from("<Q", data, pos)
            pos += 8
        elif kv_type == KVType.FLOAT32:
            current.valid = True
            (current.value,) = struct.unpack_from("<f", data, pos)
            pos += 4
        elif kv_type in (KVType.COLOR, KVType.POINTER):
            current.valid = True
            (current.value,) = struct.unpack_from("<I", data, pos)
            pos += 4
        elif kv_type == KVType.WIDE_STRING:
            raise ValueError("wstring is unsupported")
        else:
            raise ValueError(f"unknown KeyValue type {type_byte}")

        node.children.append(current)

    node.valid = True
    return node, pos


def load_binary_keyvalue(path: str) -> KeyValue | None:
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as f:
            data = f.read()
        node, pos = _parse_binary(data, 0)
        return node if pos == len(data) else None
    except Exception:
        return None


# --- schema -> achievement/stat definitions, mirroring Manager.cs -----------


class UserStatType(IntEnum):
    INVALID = 0
    INTEGER = 1
    FLOAT = 2
    AVERAGE_RATE = 3
    ACHIEVEMENTS = 4
    GROUP_ACHIEVEMENTS = 5


@dataclass
class AchievementDefinition:
    id: str
    name: str
    description: str
    icon_normal: str
    icon_locked: str
    is_hidden: bool
    permission: int


@dataclass
class IntegerStatDefinition:
    id: str
    display_name: str
    min_value: int
    max_value: int
    max_change: int
    increment_only: bool
    default_value: int
    permission: int


@dataclass
class FloatStatDefinition:
    id: str
    display_name: str
    min_value: float
    max_value: float
    max_change: float
    increment_only: bool
    default_value: float
    permission: int


@dataclass
class GameSchema:
    achievements: list[AchievementDefinition] = field(default_factory=list)
    stats: list = field(default_factory=list)  # Integer/FloatStatDefinition


def _localized_string(kv: KeyValue, language: str, default: str) -> str:
    name = kv[language].as_string("")
    if name:
        return name
    if language != "english":
        name = kv["english"].as_string("")
        if name:
            return name
    name = kv.as_string("")
    return name or default


def stats_schema_path(install_path: str, app_id: int) -> str:
    return os.path.join(install_path, "appcache", "stats", f"UserGameStatsSchema_{app_id}.bin")


def load_user_game_stats_schema(
    install_path: str, app_id: int, language: str = "english"
) -> GameSchema | None:
    path = stats_schema_path(install_path, app_id)
    root = load_binary_keyvalue(path)
    if root is None:
        return None

    stats_node = root[str(app_id)]["stats"]
    if not stats_node.valid or not stats_node.children:
        return None

    schema = GameSchema()

    for stat in stats_node.children:
        if not stat.valid:
            continue

        type_node = stat["type"]
        stat_type = UserStatType.INVALID
        if type_node.valid and type_node.type == KVType.STRING:
            try:
                stat_type = UserStatType[str(type_node.value).upper()]
            except KeyError:
                stat_type = UserStatType.INVALID

        if stat_type == UserStatType.INVALID:
            type_int_node = stat["type_int"]
            raw_type = (
                type_int_node.as_integer(0) if type_int_node.valid else type_node.as_integer(0)
            )
            try:
                stat_type = UserStatType(raw_type)
            except ValueError:
                stat_type = UserStatType.INVALID

        if stat_type == UserStatType.INVALID:
            continue

        if stat_type == UserStatType.INTEGER:
            stat_id = stat["name"].as_string("")
            name = _localized_string(stat["display"]["name"], language, stat_id)
            schema.stats.append(
                IntegerStatDefinition(
                    id=stat_id,
                    display_name=name,
                    min_value=stat["min"].as_integer(-(2**31)),
                    max_value=stat["max"].as_integer(2**31 - 1),
                    max_change=stat["maxchange"].as_integer(0),
                    increment_only=stat["incrementonly"].as_boolean(False),
                    default_value=stat["default"].as_integer(0),
                    permission=stat["permission"].as_integer(0),
                )
            )
        elif stat_type in (UserStatType.FLOAT, UserStatType.AVERAGE_RATE):
            stat_id = stat["name"].as_string("")
            name = _localized_string(stat["display"]["name"], language, stat_id)
            schema.stats.append(
                FloatStatDefinition(
                    id=stat_id,
                    display_name=name,
                    min_value=stat["min"].as_float(-3.4e38),
                    max_value=stat["max"].as_float(3.4e38),
                    max_change=stat["maxchange"].as_float(0.0),
                    increment_only=stat["incrementonly"].as_boolean(False),
                    default_value=stat["default"].as_float(0.0),
                    permission=stat["permission"].as_integer(0),
                )
            )
        elif stat_type in (UserStatType.ACHIEVEMENTS, UserStatType.GROUP_ACHIEVEMENTS):
            if not stat.children:
                continue
            for bits in stat.children:
                if bits.name.lower() != "bits" or not bits.valid or not bits.children:
                    continue
                for bit in bits.children:
                    bit_id = bit["name"].as_string("")
                    name = _localized_string(bit["display"]["name"], language, bit_id)
                    desc = _localized_string(bit["display"]["desc"], language, "")
                    schema.achievements.append(
                        AchievementDefinition(
                            id=bit_id,
                            name=name,
                            description=desc,
                            icon_normal=bit["display"]["icon"].as_string(""),
                            icon_locked=bit["display"]["icon_gray"].as_string(""),
                            is_hidden=bit["display"]["hidden"].as_boolean(False),
                            permission=bit["permission"].as_integer(0),
                        )
                    )

    return schema
