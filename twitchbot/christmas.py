"""The Christmas card: posted once per alert channel on December 24, from 09:00 in the host's local time."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from .bot import TwitchNotifierBot

log = logging.getLogger(__name__)

CARD_PATH = Path(__file__).resolve().parent / "assets" / "christmas-card.jpg"
CARD_TEXT = "Merry Christmas! \N{CHRISTMAS TREE}"
CARD_FROM_HOUR = 9  # from this hour until midnight, so a bot that was down catches up the same day


def card_due(now: datetime) -> bool:
    return now.month == 12 and now.day == 24 and now.hour >= CARD_FROM_HOUR


async def send_christmas_cards(bot: TwitchNotifierBot, now: datetime) -> None:
    """Post the card in every alert channel that has not had it this year.

    A channel is recorded only after a successful send, so a failed one is tried again on the next check.
    """
    if not card_due(now):
        return
    for guild_id, state in list(bot.store.guilds.items()):
        channel_id = state.channel_id
        if channel_id is None or state.christmas_cards.get(channel_id) == now.year:
            continue
        try:
            guild = bot.get_guild(guild_id)
            channel = guild.get_channel(channel_id) if guild else None
            if not isinstance(channel, discord.abc.Messageable):
                log.warning("Christmas card: channel %s of guild %s is not available", channel_id, guild_id)
                continue
            await channel.send(CARD_TEXT, file=discord.File(CARD_PATH), allowed_mentions=discord.AllowedMentions.none())
            state.christmas_cards[channel_id] = now.year
            bot.store.save()
            log.info("Sent the Christmas card in guild %s", guild_id)
        except discord.Forbidden:
            log.warning(
                "Christmas card: missing permission (Send Messages / Attach Files) in channel %s of guild %s",
                channel_id,
                guild_id,
            )
        except Exception:
            log.exception("Christmas card: sending to channel %s of guild %s failed", channel_id, guild_id)
