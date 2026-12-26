"""Helpers without Discord nor database: durations, versions, texts..."""

import json
import re
import string
from pathlib import Path

import disnake
import pytest
from PIL import Image

from src.data import var
from src.utils import error
from src.utils.duration import format_duration, parse_duration
from src.utils.hints import option
from src.utils.images import circle
from src.utils.lang import get_language_file
from src.utils.version import BotVersion, VersionStatus, compare_versions
from tests.helpers import LANG


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("30s", 30),
        ("10m", 600),
        ("1d12h", 129600),
        ("1D 12H", 129600),
        ("1w", 604800),
        ("0s", None),
        ("", None),
        (None, None),
        ("10", None),
        ("10x", None),
        ("abc10m", None),
    ],
)
def test_parse_duration(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0, "0s"), (59, "59s"), (3600, "1h"), (93784, "1d 2h 3m 4s")],
)
def test_format_duration(seconds, text):
    assert format_duration(seconds) == text


@pytest.mark.parametrize(
    ("local", "online", "status"),
    [
        ("v1.2.3", "v1.2.3", VersionStatus.UP_TO_DATE),
        ("1.2", "v1.2.0", VersionStatus.UP_TO_DATE),
        ("BETA v1.2.3", "v1.2.3", VersionStatus.OUTDATED),
        ("v1.9.0", "v1.10.0", VersionStatus.OUTDATED),
        ("BETA v1.12.0", "v1.11.3", VersionStatus.AHEAD),
        ("v1.0.0", None, VersionStatus.OFFLINE),
        ("v1.0.0", "404: Not Found", VersionStatus.INVALID),
        ("GAMMA v1.0.0", "v1.0.0", VersionStatus.INVALID),
    ],
)
def test_compare_versions(local, online, status):
    assert compare_versions(local, online) is status


def test_version_equality_and_hash():
    short, full = BotVersion.parse("1.2"), BotVersion.parse("v1.2.0")
    assert short == full
    assert hash(short) == hash(full)
    assert short != "1.2"


def test_repository_version_is_valid():
    assert BotVersion.parse(var.Version.get_local()) is not None


def test_language_falls_back_to_english():
    assert get_language_file("fr") != LANG
    assert get_language_file(disnake.Locale.fr) == get_language_file("FR")
    assert get_language_file("xx") == LANG
    assert get_language_file(None) == LANG


def flatten(value, path=""):
    """List the texts of a language file by path."""
    if isinstance(value, dict):
        return {
            k: v
            for key, item in value.items()
            for k, v in flatten(item, f"{path}/{key}").items()
        }
    return {path: value}


def test_languages_have_the_same_texts_and_placeholders():
    english, french = flatten(LANG), flatten(get_language_file("FR"))
    assert english.keys() == french.keys()

    def names(text):
        return {n for _, n, _, _ in string.Formatter().parse(text) if n}

    for path, text in english.items():
        if isinstance(text, str):
            assert names(text) == names(french[path]), path


def test_circle_makes_the_corners_transparent():
    result = circle(Image.new("RGB", (40, 40), "red"), (100, 100))
    assert result.size == (100, 100)
    assert result.getpixel((0, 0))[3] == 0
    assert result.getpixel((50, 50)) == (255, 0, 0, 255)


def test_option_keeps_its_settings():
    param = option(default=5, min_value=1, description="text")
    assert (param.default, param.min_value) == (5, 1)
    assert param.description == "text"


def test_report_error_logs_the_code_and_traceback(logs):
    with pytest.raises(ValueError, match="invalid literal") as caught:
        int("secret detail")
    code = error.report_error("/test", caught.value)
    assert re.fullmatch(r"[0-9a-f]{8}", code)
    assert f"[{code}] Failed to execute /test" in logs()
    assert "ValueError: invalid literal" in logs()

    embed = error.error_embed(LANG, code)
    assert code in embed.description
    assert code in embed.fields[0].value
    assert "secret detail" not in str(embed.to_dict())


def test_refused_embed():
    embed = error.refused_embed(LANG)
    assert embed.description == LANG["Error"]["refused"]


def test_rank_config_is_consistent():
    grades = var.get_rank_info_config("grade")
    assert list(grades.values()) == sorted(grades.values())
    liaison = var.get_rank_info_config("liaison")
    assert liaison.keys() == grades.keys()
    for icon in liaison.values():
        assert Path(var.folders["img"], "icon", f"{icon}.png").exists()
        assert icon in var.EMOJIS_ID
    assert var.get_rank_info_config("missing") == {}


def test_load_config(config_file, capsys):
    assert var.load_config("prefix") == "!"
    assert var.load_config("dbPass") is None
    assert "Invalid config key" in capsys.readouterr().out
    assert var.load_owner_id() == 42

    config_file.write_text(json.dumps({"ownerId": "me"}), encoding="utf-8")
    assert var.load_config("prefix") is None
    assert var.load_owner_id() is None

    config_file.write_text("{broken", encoding="utf-8")
    assert var.read_config() == {}
    config_file.unlink()
    assert var.read_config() == {}


def test_init_time(monkeypatch):
    monkeypatch.setattr(var.Run, "start_timestamp", "")
    monkeypatch.setattr(var.Run, "log_file", "")
    var.init_time(var.datetime(2024, 5, 1, 9, 7))
    assert var.Run.start_timestamp == "09h07_01-05-2024"
    assert var.Run.log_file.endswith("/09h07_01-05-2024.log")


def test_current_branch_without_git(monkeypatch):
    monkeypatch.setattr(
        var.subprocess, "check_output", lambda *_, **__: "dev\n"
    )
    assert var.current_branch() == "dev"

    def missing(*_, **__):
        raise OSError

    monkeypatch.setattr(var.subprocess, "check_output", missing)
    assert var.current_branch() == "main"


class Response:
    """Answer of GitHub."""

    def __init__(self, text, ok=True):
        self.text, self.ok = text, ok


def test_online_version(monkeypatch):
    urls = []

    def get(url, timeout):
        assert timeout
        urls.append(url)
        return Response(" v2.0.0\n", ok="/main/" in url)

    monkeypatch.setattr(var.requests, "get", get)
    monkeypatch.setattr(var.Git, "branch", "/feature/x")
    assert var.Version.get_online() == "v2.0.0"
    assert ["/feature/x/" in url for url in urls] == [True, False]

    monkeypatch.setattr(var.Git, "branch", "/main")
    monkeypatch.setattr(
        var.requests, "get", lambda *_, **__: Response("", ok=False)
    )
    assert var.Version.get_online() is None

    def offline(*_, **__):
        raise var.requests.ConnectionError

    monkeypatch.setattr(var.requests, "get", offline)
    assert var.Version.get_online() is None
