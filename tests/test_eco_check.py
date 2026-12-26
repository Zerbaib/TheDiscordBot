"""Hourly check of the duplicate economy accounts."""

import asyncio

from src.modules.events import ecoCheck
from tests.helpers import make_bot, sql


async def run_check(cog):
    """Run one pass of the hourly check."""
    task = asyncio.create_task(cog.check_index())
    done, _ = await asyncio.wait([task], timeout=0.3)
    assert not done
    task.cancel()


async def test_duplicate_accounts_are_removed(logs):
    for user_id, coins in ((4, 5), (4, 5), (4, 5), (99, 7)):
        sql(
            "INSERT INTO economy (guildID, userID, coins) VALUES (1, %s, %s)",
            user_id,
            coins,
        )
    await run_check(ecoCheck.EcoCheck(make_bot()))
    assert sql("SELECT userID, coins FROM economy ORDER BY userID") == [
        (4, 5),
        (99, 7),
    ]
    assert "count=3" in logs()


async def test_duplicate_check_survives_an_error(monkeypatch, logs):
    async def broken(_):
        await asyncio.sleep(0)
        msg = "broken"
        raise RuntimeError(msg)

    monkeypatch.setattr(ecoCheck.Saver, "query", broken)
    await run_check(ecoCheck.EcoCheck(make_bot()))
    assert "Error checking index: broken" in logs()


async def test_duplicate_check_starts_once_despite_reconnections():
    bot = make_bot()
    bot.loop = asyncio.get_running_loop()
    before = asyncio.all_tasks()
    cog = ecoCheck.EcoCheck(bot)
    cog.cog_unload()
    await cog.on_ready()
    await cog.on_ready()
    started = asyncio.all_tasks() - before
    assert len(started) == 1
    cog.cog_unload()
    await asyncio.wait(started)
    assert started.pop().cancelled()
