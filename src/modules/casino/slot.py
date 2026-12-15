import asyncio
import random

import disnake
from disnake.ext import commands
from src.utils.error import error_embed as error
from src.utils.lang import get_language_file
from src.utils.logger import Log
from src.utils.saver import Saver

slotEmojis = ["🍒", "7️⃣", "💰", "💎", "💵", "💳", "💿", "📀", "🎉"]


class Slot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.dataTable = "economy"

    @commands.Cog.listener()
    async def on_ready(self):
        Log.info('🔩 /slot has been loaded')

    @commands.slash_command(name="slot", description="Play a slot machine")
    async def slot(self, ctx, bet: int):
        try:
            lang = get_language_file(ctx.guild.preferred_locale)
            texts = lang["Casino"]["slot"]
            user = ctx.author
            guild = ctx.guild
            presision = [f"userID = {user.id}", f"guildID = {guild.id}"]

            if bet < 1:
                embed = disnake.Embed(title=texts["errors"]["title"], description=texts["errors"]["invalidAmount"], color=disnake.Color.red())
                return await ctx.send(embed=embed)

            if not Saver.fetch(self.dataTable, presision):
                Saver.save(self.dataTable, {"guildID": guild.id, "userID": user.id, "coins": 0})
                embed = disnake.Embed(
                    title=lang["Casino"]["created"]["title"],
                    description=lang["Casino"]["created"]["description"],
                    color=disnake.Color.green()
                )
                return await ctx.send(embed=embed)

            userBal = Saver.fetch(self.dataTable, presision, "coins")[0][0]
            if userBal < bet:
                embed = disnake.Embed(title=texts["errors"]["title"], description=texts["errors"]["noCoins"], color=disnake.Color.red())
                return await ctx.send(embed=embed)

            userBal -= bet
            slot1, slot2, slot3 = (random.choice(slotEmojis) for _ in range(3))

            embed = disnake.Embed(title=texts["title"], description=texts["spinning"], color=disnake.Color.blurple())
            embed.set_image(url="https://media.tenor.com/exsQ1OPTGKUAAAAi/maquina-traga-monedas.gif")
            await ctx.send(embed=embed, delete_after=2)

            if slot1 == slot2 == slot3:
                multiplier = 10
            elif slot1 == slot2 or slot1 == slot3 or slot2 == slot3:
                multiplier = 3
            else:
                multiplier = 0
            if multiplier:
                userBal += bet * multiplier
                message = texts["win"].format(win=bet * multiplier)
            else:
                message = texts["lose"].format(bet=bet)

            Saver.update(self.dataTable, presision, {"coins": userBal})
            await asyncio.sleep(2)

            embed = disnake.Embed(title=texts["title"], description=message, color=disnake.Color.blurple())
            embed.add_field(name=texts["result"], value=f"{slot1} {slot2} {slot3}")
            embed.set_image(url="https://media1.tenor.com/m/WUWygJ0Fwz8AAAAd/jago33-slot-machine.gif")
            embed.set_footer(text=texts["footer"].format(displayName=user.display_name, userBal=userBal))
            await ctx.send(embed=embed)
            Log.log(f"CASINO on {guild.id} by {user.id} - {slot1} {slot2} {slot3} - {userBal}")
        except Exception as e:
            Log.error("Failed to execute /slot")
            Log.error(e)
            await ctx.send(embed=error(e))


def setup(bot):
    bot.add_cog(Slot(bot))
