"""Shared constants and enums for SmartCrop application logic."""

from __future__ import annotations

from enum import IntEnum


class Status(IntEnum):
    """Enumeration matching legacy .NET Status values."""

    OPERATOR = 1
    QA = 2
    COMPLETED = 3


class CurrentState(IntEnum):
    """Enumeration mirroring .NET CurrentState values."""

    NEW = 0
    IN_PROGRESS = 1
    REJECTED = 99

