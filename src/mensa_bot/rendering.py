"""Discord menu and private detail rendering."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime

import discord

from mensa_ka.models import DailySnapshot

from .config import Settings
from .domain import TrackedMessage
from .layout import menu_layout


class MenuRenderer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def render(
        self, snapshot: DailySnapshot, state: TrackedMessage, now: datetime
    ) -> discord.ui.LayoutView:
        return menu_layout(self.settings, snapshot, state, now)

    def render_hash(self, layout: discord.ui.LayoutView) -> str:
        # A fresh fetch alone should not cause a Discord edit.
        payload = layout.to_components()
        for item in payload:
            for child in item.get("components", []):
                if child.get("content", "").startswith("-# ") and " · Stand " in child["content"]:
                    child["content"] = child["content"].split(" · Stand ")[0]
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(encoded.encode()).hexdigest()
