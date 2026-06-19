"""Runtime achievement/stat state, mirroring SAM.Game/Stats/*.cs.

Permission bit 2 (0x2) means "protected" -- SAM refuses to edit these.
Permission bits 0-1 nonzero on an achievement means "protected achievement,"
which SAM also refuses to toggle (see Manager.cs OnCheckAchievement).
"""

from __future__ import annotations

from dataclasses import dataclass


class StatIsProtectedError(RuntimeError):
    pass


@dataclass
class AchievementItem:
    id: str
    name: str
    description: str
    permission: int
    is_achieved: bool
    unlock_time: int = 0
    original_achieved: bool = False

    @property
    def is_protected(self) -> bool:
        return (self.permission & 3) != 0

    @property
    def is_modified(self) -> bool:
        return self.is_achieved != self.original_achieved


@dataclass
class IntStatItem:
    id: str
    display_name: str
    value: int
    original_value: int
    increment_only: bool
    permission: int

    @property
    def is_protected(self) -> bool:
        return (self.permission & 2) != 0

    @property
    def is_modified(self) -> bool:
        return self.value != self.original_value

    def set_value(self, new_value: int) -> None:
        if self.is_protected and new_value != self.value:
            raise StatIsProtectedError(self.id)
        self.value = new_value


@dataclass
class FloatStatItem:
    id: str
    display_name: str
    value: float
    original_value: float
    increment_only: bool
    permission: int

    @property
    def is_protected(self) -> bool:
        return (self.permission & 2) != 0

    @property
    def is_modified(self) -> bool:
        return self.value != self.original_value

    def set_value(self, new_value: float) -> None:
        if self.is_protected and new_value != self.value:
            raise StatIsProtectedError(self.id)
        self.value = new_value
