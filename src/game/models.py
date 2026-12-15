"""Game record schema and Redis serialization.

Redis conventions (docs/SPEC.md §6):

- ``game:{game_id}`` — a Redis HASH, one game record. Integers are
  stored as decimal strings; ``players`` is a JSON array (join order);
  ``menu_message_id`` is empty string when unset.
- ``group:{chat_id}:active_game`` — STRING holding the game_id of the
  group's active game (the authoritative "does this group have a game"
  index; checked atomically with SET NX on creation).
- Game ids are 4 chars from a Crockford-style base32 alphabet
  (e.g. ``7F3A``) — unambiguous, safe in callback_data.

Phase 1 uses ``state = "configuring"``; later phases add lobby/auction/
finished states. All deadlines are unix timestamps (``last_activity_ts``),
never in-process tasks.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field

#: Inactivity timeout for the setup phase (seconds) — unix-timestamp based.
SETUP_INACTIVITY_SECONDS = 300

#: Unambiguous base32 alphabet (no I, L, O, U).
GAME_ID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

STATE_CONFIGURING = "configuring"

MODES = ("classic", "scenario", "random")
AUCTION_TYPES = ("open", "turn")

# Setup-menu value domains (Phase 1 uses preset buttons, no free input).
CAPACITY_MIN = 2
CAPACITY_MAX = 8
TEAM_SIZE_MIN = 1
TEAM_SIZE_MAX = 6
BUDGET_PRESETS = (500, 1000, 1500, 2000, 3000, 5000)


def generate_game_id(length: int = 4) -> str:
    """Short, URL/callback-safe random game id, e.g. ``7F3A``."""
    return "".join(secrets.choice(GAME_ID_ALPHABET) for _ in range(length))


@dataclass
class Game:
    """One auction game record (see module docstring for storage rules)."""

    game_id: str
    chat_id: int
    host_id: int
    state: str = STATE_CONFIGURING
    # --- setup settings (defaults from docs/SPEC.md §10) ---
    capacity: int = 4
    budget: int = 1000
    team_size: int = 3
    rounds: int = 12
    mode: str = "classic"  # classic | scenario | random
    auction_type: str = "open"  # open | turn
    # --- bookkeeping ---
    group_member_count: int = 2  # snapshot taken at /startgame
    players: list[int] = field(default_factory=list)  # join order (Phase 3)
    menu_message_id: int | None = None
    last_activity_ts: int = 0

    # -- derived -------------------------------------------------------
    @property
    def min_rounds(self) -> int:
        """Minimum rounds = capacity × team size (auto-raised with both)."""
        return self.capacity * self.team_size

    @property
    def joined_count(self) -> int:
        return len(self.players)

    # -- serialization -------------------------------------------------
    def to_redis(self) -> dict[str, str]:
        return {
            "game_id": self.game_id,
            "chat_id": str(self.chat_id),
            "host_id": str(self.host_id),
            "state": self.state,
            "capacity": str(self.capacity),
            "budget": str(self.budget),
            "team_size": str(self.team_size),
            "rounds": str(self.rounds),
            "mode": self.mode,
            "auction_type": self.auction_type,
            "group_member_count": str(self.group_member_count),
            "players": json.dumps(self.players),
            "menu_message_id": ""
            if self.menu_message_id is None
            else str(self.menu_message_id),
            "last_activity_ts": str(self.last_activity_ts),
        }

    @classmethod
    def from_redis(cls, mapping: dict[str, str]) -> Game | None:
        """Parse a Redis hash; returns None if required fields are missing."""
        try:
            if not mapping or "game_id" not in mapping:
                return None
            menu_raw = mapping.get("menu_message_id", "")
            return cls(
                game_id=mapping["game_id"],
                chat_id=int(mapping["chat_id"]),
                host_id=int(mapping["host_id"]),
                state=mapping.get("state", STATE_CONFIGURING),
                capacity=int(mapping.get("capacity", 4)),
                budget=int(mapping.get("budget", 1000)),
                team_size=int(mapping.get("team_size", 3)),
                rounds=int(mapping.get("rounds", 12)),
                mode=mapping.get("mode", "classic"),
                auction_type=mapping.get("auction_type", "open"),
                group_member_count=int(mapping.get("group_member_count", 2)),
                players=json.loads(mapping.get("players", "[]")),
                menu_message_id=int(menu_raw) if menu_raw else None,
                last_activity_ts=int(mapping.get("last_activity_ts", 0)),
            )
        except (KeyError, ValueError, TypeError, json.JSONDecodeError):
            return None
