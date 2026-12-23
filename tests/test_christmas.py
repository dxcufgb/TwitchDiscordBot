"""The December 24 Christmas card, with fake Discord objects."""

from datetime import datetime
from types import SimpleNamespace

import discord
import pytest

from twitchbot import christmas
from twitchbot.bot import BOT_PERMISSIONS, TwitchNotifierBot
from twitchbot.christmas import CARD_PATH, card_due, send_christmas_cards
from twitchbot.config import Config
from twitchbot.storage import StateStore

DUE = datetime(2026, 12, 24, 9, 5)


class FakeChannel(discord.abc.Messageable):
    def __init__(self, error=None):
        self.error = error
        self.sent = []

    async def _get_channel(self):
        return self

    async def send(self, content=None, *, file=None, allowed_mentions=None):
        if self.error:
            raise self.error
        self.sent.append((content, file.filename, allowed_mentions))
        file.close()


def forbidden():
    return discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Permissions")


def make_bot(tmp_path, channels):
    """``channels``: guild id -> channel (or None for a missing one)."""
    config = Config("tok", "id", "secret", tmp_path, tmp_path, "INFO", 60, None, None, tmp_path / ".env", {})
    bot = TwitchNotifierBot(config)
    for guild_id in channels:
        bot.store.guild(guild_id).channel_id = guild_id * 10
    bot.get_guild = lambda guild_id: SimpleNamespace(get_channel=lambda _: channels[guild_id])
    return bot


@pytest.mark.parametrize(
    ("now", "due"),
    [
        (datetime(2026, 12, 24, 8, 59), False),
        (datetime(2026, 12, 24, 9, 0), True),
        (datetime(2026, 12, 24, 23, 59), True),
        (datetime(2026, 12, 23, 12, 0), False),
        (datetime(2026, 12, 25, 12, 0), False),
        (datetime(2026, 11, 24, 12, 0), False),
    ],
)
def test_due_only_on_december_24_from_nine(now, due):
    assert card_due(now) is due


def test_card_is_shipped_and_invite_asks_to_attach_files():
    assert CARD_PATH.read_bytes().startswith(b"\xff\xd8\xff")
    assert BOT_PERMISSIONS.attach_files


async def test_sends_once_per_channel_per_year_across_restarts(tmp_path):
    channel = FakeChannel()
    bot = make_bot(tmp_path, {1: channel})
    await send_christmas_cards(bot, datetime(2026, 12, 24, 8, 0))
    assert channel.sent == []

    await send_christmas_cards(bot, DUE)
    await send_christmas_cards(bot, DUE)
    [(content, filename, mentions)] = channel.sent
    assert content == "Merry Christmas! \N{CHRISTMAS TREE}" and filename == "christmas-card.jpg"
    assert mentions.to_dict() == discord.AllowedMentions.none().to_dict()

    bot.store = StateStore(bot.store.path)  # restart
    assert bot.store.load()
    await send_christmas_cards(bot, DUE)
    assert len(channel.sent) == 1
    await send_christmas_cards(bot, datetime(2027, 12, 24, 10, 0))
    assert len(channel.sent) == 2


async def test_failures_are_retried_and_do_not_stop_other_channels(tmp_path):
    channels = {1: FakeChannel(forbidden()), 2: None, 3: FakeChannel(OSError("boom")), 4: FakeChannel()}
    bot = make_bot(tmp_path, channels)
    bot.store.guild(5)  # no alert channel set up
    await send_christmas_cards(bot, DUE)
    assert len(channels[4].sent) == 1
    assert [bool(bot.store.guilds[g].christmas_cards) for g in (1, 2, 3, 4, 5)] == [False, False, False, True, False]

    channels[1].error = channels[3].error = None
    await send_christmas_cards(bot, DUE)
    assert [len(channels[g].sent) for g in (1, 3, 4)] == [1, 1, 1]


async def test_loop_survives_errors(tmp_path, monkeypatch):
    async def broken(bot, now):
        raise RuntimeError("boom")

    monkeypatch.setattr("twitchbot.bot.send_christmas_cards", broken)
    bot = make_bot(tmp_path, {})
    await bot.christmas_card.coro(bot)  # must not raise
    assert bot.christmas_card.minutes == 10
    assert christmas.CARD_FROM_HOUR == 9
