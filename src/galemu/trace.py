# SPDX-License-Identifier: MIT
"""Canonical JSON evidence for deterministic Galaxian board execution."""

from __future__ import annotations

import json
from collections.abc import Iterable

from galemu.board import BoardEvent, BoardSnapshot


def serialize_events(events: Iterable[BoardEvent]) -> str:
    """Serialize typed board events without timestamps or unordered fields."""

    return _serialize([event.as_dict() for event in events])


def serialize_snapshot(snapshot: BoardSnapshot) -> str:
    """Serialize an immutable board snapshot using the same canonical policy."""

    return _serialize(snapshot.as_dict())


def serialize_run(events: Iterable[BoardEvent], snapshot: BoardSnapshot) -> str:
    """Serialize the complete observable result of one deterministic board run."""

    return _serialize(
        {
            "events": [event.as_dict() for event in events],
            "snapshot": snapshot.as_dict(),
        }
    )


def _serialize(value: object) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)
