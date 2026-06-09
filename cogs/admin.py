"""관리자 전용 명령어 — 오직 봇 소유자(앱을 만든 계정)만 사용 가능.

서버 관리자/소유자라도 봇 소유자가 아니면 사용할 수 없다.
대상 유저의 돈/아이템을 지급·차감·설정한다.
"""
import discord
from discord.ext import commands
from discord import app_commands

# 상점 아이템 선택지
ITEM_CHOICES = [
    app_commands.Choice(name='낚싯대', value='fishing_rod'),
    app_commands.Choice(name='곡괭이', value='pickaxe'),
    app_commands.Choice(name='행운의 부적', value='lucky_charm'),
    app_commands.Choice(name='금고', value='safe'),
    app_commands.Choice(name='도주 차량', value='getaway_car'),
    app_commands.Choice(name='자물쇠 해제기', value='lockpick'),
    app_commands.Choice(name='VIP 패스', value='vip_pass'),
]
ITEM_NAMES = {c.value: c.name for c in ITEM_CHOICES}


class Admin(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _gate(self, interaction: discord.Interaction, member: discord.Member):
        """봇 소유자 권한 + 대상 가입 여부 확인. 통과 시 True."""
        if not await self.bot.is_owner(interaction.user):
            await interaction.response.send_message(
                '🚫 이 명령어는 **봇 소유자**만 사용할 수 있습니다.', ephemeral=True)
            return False
        if member.bot:
            await interaction.response.send_message('❌ 봇 계정은 대상이 될 수 없습니다.', ephemeral=True)
            return False
        if not self.bot.db.is_registered(member.id, interaction.guild_id):
            await interaction.response.send_message(
                f'❌ {member.display_name}님은 아직 `/가입` 하지 않았습니다.', ephemeral=True)
            return False
        return True

    def _result_embed(self, title, member, before, after, unit='₩'):
        e = discord.Embed(title=title, color=discord.Color.dark_red())
        e.add_field(name='대상', value=member.mention, inline=False)
        e.add_field(name='변경 전', value=f'{unit}{before:,}' if unit else f'{before:,}', inline=True)
        e.add_field(name='변경 후', value=f'{unit}{after:,}' if unit else f'{after:,}', inline=True)
        diff = after - before
        e.add_field(name='증감', value=f'{"+" if diff>=0 else ""}{unit}{diff:,}' if unit else f'{"+" if diff>=0 else ""}{diff:,}', inline=True)
        e.set_footer(text='🔒 봇 소유자 전용 명령')
        return e

    # ── /지급 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='지급', description='[관리자] 유저에게 돈을 지급합니다')
    @app_commands.describe(member='대상 유저', amount='지급할 금액')
    async def give(self, interaction: discord.Interaction, member: discord.Member, amount: int):
        if not await self._gate(interaction, member):
            return
        if amount <= 0:
            return await interaction.response.send_message('❌ 1 이상 금액을 입력하세요.', ephemeral=True)
        before = self.bot.db.get_user(member.id, interaction.guild_id)['balance']
        self.bot.db.update_balance(member.id, interaction.guild_id, amount)
        after = before + amount
        await interaction.response.send_message(embed=self._result_embed('💸 돈 지급', member, before, after))

    # ── /차감 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='차감', description='[관리자] 유저의 돈을 차감합니다')
    @app_commands.describe(member='대상 유저', amount='차감할 금액')
    async def take(self, interaction: discord.Interaction, member: discord.Member, amount: int):
        if not await self._gate(interaction, member):
            return
        if amount <= 0:
            return await interaction.response.send_message('❌ 1 이상 금액을 입력하세요.', ephemeral=True)
        before = self.bot.db.get_user(member.id, interaction.guild_id)['balance']
        self.bot.db.update_balance(member.id, interaction.guild_id, -amount)
        after = before - amount
        await interaction.response.send_message(embed=self._result_embed('➖ 돈 차감', member, before, after))

    # ── /잔액설정 ─────────────────────────────────────────────────────────
    @app_commands.command(name='잔액설정', description='[관리자] 유저의 잔액을 특정 값으로 설정합니다')
    @app_commands.describe(member='대상 유저', amount='설정할 잔액')
    async def setbalance(self, interaction: discord.Interaction, member: discord.Member, amount: int):
        if not await self._gate(interaction, member):
            return
        before = self.bot.db.get_user(member.id, interaction.guild_id)['balance']
        self.bot.db.set_balance(member.id, interaction.guild_id, amount)
        await interaction.response.send_message(embed=self._result_embed('⚙️ 잔액 설정', member, before, amount))

    # ── /아이템지급 ───────────────────────────────────────────────────────
    @app_commands.command(name='아이템지급', description='[관리자] 유저에게 아이템을 지급합니다')
    @app_commands.describe(member='대상 유저', item='아이템', count='지급 개수')
    @app_commands.choices(item=ITEM_CHOICES)
    async def giveitem(self, interaction: discord.Interaction, member: discord.Member,
                       item: app_commands.Choice[str], count: int = 1):
        if not await self._gate(interaction, member):
            return
        if count <= 0:
            return await interaction.response.send_message('❌ 1 이상 개수를 입력하세요.', ephemeral=True)
        before = self.bot.db.get_inv(member.id, interaction.guild_id).get(item.value, 0)
        self.bot.db.add_item(member.id, interaction.guild_id, item.value, count)
        after = before + count
        e = self._result_embed(f'🎁 아이템 지급 — {item.name}', member, before, after, unit='')
        await interaction.response.send_message(embed=e)

    # ── /아이템설정 ───────────────────────────────────────────────────────
    @app_commands.command(name='아이템설정', description='[관리자] 유저의 아이템 개수를 특정 값으로 설정합니다')
    @app_commands.describe(member='대상 유저', item='아이템', count='설정할 개수 (0이면 제거)')
    @app_commands.choices(item=ITEM_CHOICES)
    async def setitem(self, interaction: discord.Interaction, member: discord.Member,
                      item: app_commands.Choice[str], count: int):
        if not await self._gate(interaction, member):
            return
        if count < 0:
            return await interaction.response.send_message('❌ 0 이상 개수를 입력하세요.', ephemeral=True)
        before = self.bot.db.get_inv(member.id, interaction.guild_id).get(item.value, 0)
        self.bot.db.set_item(member.id, interaction.guild_id, item.value, count)
        e = self._result_embed(f'⚙️ 아이템 설정 — {item.name}', member, before, count, unit='')
        await interaction.response.send_message(embed=e)


async def setup(bot):
    await bot.add_cog(Admin(bot))
