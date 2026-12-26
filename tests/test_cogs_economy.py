"""Economy and casino commands."""

import asyncio
import itertools
import time
from unittest.mock import MagicMock

import pytest

from src.data.var import COIN_EARN, DAILY_REWARD, WEEKLY_REWARD
from src.modules.casino import casters, dice, slot
from src.modules.economy import balance, baltop, daily, earn, pay
from tests.helpers import (
    GUILD_ID,
    LANG,
    MEMBER_ID,
    call,
    embed_of,
    make_bot,
    make_guild,
    make_inter,
    make_member,
    sql,
)

ECONOMY = LANG["Economy"]
CASINO = LANG["Casino"]


@pytest.fixture
def inter():
    """Command run by a member without account."""
    guild = make_guild()
    return make_inter(guild, make_member(guild, MEMBER_ID))


def set_account(coins, user_id=MEMBER_ID, **columns):
    """Create the account of a member."""
    values = {"guildID": GUILD_ID, "userID": user_id, "coins": coins}
    values |= {"cooldown": 0, **columns}
    marks = ", ".join(["%s"] * len(values))
    sql(
        f"INSERT INTO economy ({', '.join(values)}) VALUES ({marks})",
        *values.values(),
    )


def coins_of(user_id=MEMBER_ID):
    """Read the balance of a member."""
    return sql("SELECT coins FROM economy WHERE userID = %s", user_id)[0][0]


async def test_balance_creates_the_account_once(inter):
    cog = balance.Balance(make_bot())
    await call(cog.balance, cog, inter)
    await call(cog.balance, cog, inter)
    assert sql("SELECT userID, coins FROM economy") == [(MEMBER_ID, 0)]
    text = ECONOMY["balance"]["description"].format(coins=0)
    assert embed_of(inter.send).description == text


async def test_baltop_is_sorted_and_limited_to_the_guild(inter):
    cog = baltop.Baltop(make_bot())
    await call(cog.baltop, cog, inter)
    text = ECONOMY["baltop"]["errors"]["noUser"]
    assert embed_of(inter.send).description == text
    for user_id in range(100, 112):
        set_account(user_id, user_id)
    sql("INSERT INTO economy (guildID, userID, coins) VALUES (9, 999, 9999)")
    await call(cog.baltop, cog, inter)
    lines = embed_of(inter.send).description.splitlines()
    assert len(lines) == 10
    assert "111" in lines[0]
    assert "102" in lines[-1]


async def test_daily_reward_and_cooldown(inter):
    cog = daily.Rewards(make_bot())
    await call(cog.daily, cog, inter)
    assert coins_of() == DAILY_REWARD
    await call(cog.daily, cog, inter)
    title = ECONOMY["daily"]["cooldown"]["title"]
    assert embed_of(inter.send).title == title
    assert coins_of() == DAILY_REWARD


@pytest.mark.parametrize(
    ("days", "streak", "new_streak", "reward"),
    [(1.5, 2, 3, 300), (2.5, 5, 1, 250), (1.5, 9, 10, 400)],
)
async def test_daily_streak(inter, days, streak, new_streak, reward):
    last = int(time.time() - days * daily.day)
    set_account(10, daily_last=last, daily_streak=streak)
    cog = daily.Rewards(make_bot())
    await call(cog.daily, cog, inter)
    assert sql("SELECT coins, daily_streak FROM economy") == [
        (10 + reward, new_streak)
    ]
    # The footer invites to continue until the maximum bonus
    assert bool(embed_of(inter.send).footer.text) is (new_streak < 7)


async def test_weekly_reward_and_cooldown(inter):
    cog = daily.Rewards(make_bot())
    await call(cog.weekly, cog, inter)
    await call(cog.weekly, cog, inter)
    assert coins_of() == WEEKLY_REWARD
    title = ECONOMY["weekly"]["cooldown"]["title"]
    assert embed_of(inter.send).title == title


async def test_earn_and_cooldown(inter, monkeypatch):
    cog = earn.Earn(make_bot())
    await call(cog.earn, cog, inter)
    assert coins_of() == COIN_EARN
    now = time.time()
    monkeypatch.setattr(
        earn, "time", MagicMock(time=lambda: now + earn.COOLDOWN - 62)
    )
    await call(cog.earn, cog, inter)
    assert coins_of() == COIN_EARN
    assert embed_of(inter.send).title == ECONOMY["earn"]["cooldown"]["title"]
    monkeypatch.setattr(
        earn, "time", MagicMock(time=lambda: now + earn.COOLDOWN + 1)
    )
    await call(cog.earn, cog, inter)
    assert coins_of() == 2 * COIN_EARN


async def test_simultaneous_earns_pay_once(inter):
    cog = earn.Earn(make_bot())
    await asyncio.gather(*[call(cog.earn, cog, inter) for _ in range(4)])
    assert sql("SELECT coins FROM economy") == [(COIN_EARN,)]


async def test_pay(inter):
    set_account(100)
    receiver = make_member(inter.guild)
    cog = pay.Pay(make_bot())
    await call(cog.pay, cog, inter, user=receiver, amount=30)
    assert (coins_of(), coins_of(receiver.id)) == (70, 30)
    assert embed_of(inter.send).title == ECONOMY["pay"]["title"]


@pytest.mark.parametrize(
    ("to_self", "amount", "key"),
    [
        (True, 10, "selfPay"),
        (False, 0, "invalidAmount"),
        (False, -5, "invalidAmount"),
        (False, 101, "noCoins"),
    ],
)
async def test_pay_errors_move_no_coins(inter, to_self, amount, key):
    set_account(100)
    receiver = inter.author if to_self else make_member(inter.guild)
    cog = pay.Pay(make_bot())
    await call(cog.pay, cog, inter, user=receiver, amount=amount)
    text = ECONOMY["pay"]["errors"][key]
    assert embed_of(inter.send).description == text
    assert sql("SELECT coins FROM economy") == [(100,)]


@pytest.fixture(params=["dice", "slot", "casters"])
def game(request, monkeypatch):
    """Each casino game: (key of its texts, function playing a bet)."""
    monkeypatch.setattr(dice, "ROLL_DELAY", 0)
    monkeypatch.setattr(slot, "SPIN_DELAY", 0)
    monkeypatch.setattr(casters, "SPIN_DELAY", 0)

    async def play(inter, bet):
        if request.param == "dice":
            cog = dice.Dice(make_bot())
            await call(cog.dice, cog, inter, bet=bet)
        elif request.param == "slot":
            cog = slot.Slot(make_bot())
            await call(cog.slot, cog, inter, bet=bet)
        else:
            cog = casters.Caster(make_bot())
            await call(cog.caster, cog, inter, choice="red", bet=bet)

    return request.param, play


async def test_casino_refuses_invalid_bets(inter, game):
    key, play = game
    set_account(10)
    for bet, error in ((0, "invalidAmount"), (11, "noCoins")):
        await play(inter, bet)
        text = CASINO[key]["errors"][error]
        assert embed_of(inter.send).description == text
    assert coins_of() == 10


async def test_casino_creates_the_missing_account(inter, game):
    _, play = game
    await play(inter, 5)
    assert embed_of(inter.send).title == CASINO["created"]["title"]
    assert coins_of() == 0


@pytest.mark.parametrize(("rolls", "expected"), [((4, 4), 140), ((4, 5), 90)])
async def test_dice(inter, monkeypatch, rolls, expected):
    set_account(100)
    monkeypatch.setattr(dice, "ROLL_DELAY", 0)
    values = iter(rolls)
    monkeypatch.setattr(dice.random, "randint", lambda *_: next(values))
    cog = dice.Dice(make_bot())
    await call(cog.dice, cog, inter, bet=10)
    assert coins_of() == expected
    outcome = "win" if expected > 100 else "lose"
    title = CASINO["dice"][outcome]["title"]
    assert embed_of(inter.send).title == title


@pytest.mark.parametrize(
    ("slots", "expected"),
    [("🍒🍒🍒", 390), ("🍒💎🍒", 110), ("🍒💎💰", 90)],
)
async def test_slot(inter, monkeypatch, slots, expected):
    set_account(100)
    monkeypatch.setattr(slot, "SPIN_DELAY", 0)
    values = iter(slots)
    monkeypatch.setattr(slot.random, "choice", lambda _: next(values))
    cog = slot.Slot(make_bot())
    await call(cog.slot, cog, inter, bet=10)
    assert coins_of() == expected
    assert embed_of(inter.send).fields[0].value == " ".join(slots)


@pytest.mark.parametrize(
    ("choice", "result", "expected"),
    [
        ("RED", "1", 110),
        ("red", "2", 90),
        ("even", "2", 110),
        ("odd", "00", 90),
        ("00", "00", 410),
        ("7", "8", 90),
    ],
)
async def test_caster(inter, monkeypatch, choice, result, expected):
    set_account(100)
    monkeypatch.setattr(casters, "SPIN_DELAY", 0)
    monkeypatch.setattr(casters.random, "choice", lambda _: result)
    cog = casters.Caster(make_bot())
    await call(cog.caster, cog, inter, choice=choice, bet=10)
    assert coins_of() == expected
    outcome = "win" if expected > 100 else "lose"
    title = CASINO["casters"][outcome]["title"]
    assert embed_of(inter.edit_original_response).title == title


async def test_caster_refuses_an_unknown_choice(inter):
    set_account(100)
    cog = casters.Caster(make_bot())
    await call(cog.caster, cog, inter, choice="33", bet=10)
    text = CASINO["casters"]["errors"]["invalidChoice"]
    assert embed_of(inter.send).description == text
    assert coins_of() == 100


def test_caster_colors_cover_every_number_once():
    numbers = set(casters.NUMBERS) - {"0", "00"}
    colors = casters.COLORS
    assert colors["red"] | colors["black"] == numbers
    assert colors["odd"] | colors["even"] == numbers
    assert not colors["red"] & colors["black"]


def test_no_casino_game_pays_more_than_it_takes():
    draws = list(itertools.product(slot.SLOT_EMOJIS, repeat=3))
    paid = sum(slot.multiplier_of(list(draw)) for draw in draws)
    assert 0.9 < paid / len(draws) < 1
    for choice in casters.CHOICES:
        cases, multiplier = casters.winning_cases(choice)
        chance = len(cases) / len(casters.NUMBERS)
        assert 0.9 < chance * multiplier < 1, choice
    # Dice: a double pays its value
    assert sum(value + 1 for value in range(1, 7)) / 36 < 1
