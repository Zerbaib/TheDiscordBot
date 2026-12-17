"""Embed shown when a command fails."""

import disnake


def error_embed(e: Exception | str) -> disnake.Embed:
    """Create an embed with an error message.

    Args:
        e (Exception): The exception

    Returns:
        disnake.Embed: The embed
    """
    head = "An error has occurred!"
    body = f"The exception is\n\n```{e}```"
    issue_link = "https://github.com/Zerbaib/CleanDiscordBot/issues/new?assignees=Zerbaib&labels=bug&projects=&template=bug_report.md&title=%5BBUG%5D"
    embed = disnake.Embed(
        title=head, description=body, color=disnake.Color.red()
    )
    embed.add_field(
        name="You can now create an issue on GitHub",
        value=(
            "Tell us which command failed and the exception "
            f"[**here**]({issue_link})"
        ),
    )
    return embed
