import discord
from discord.ext import commands
from discord import app_commands


class Economy(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ── /가입 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='가입', description='게임에 가입하고 시작 자금 ₩50,000을 받습니다')
    async def register(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            return await interaction.response.send_message('❌ 서버 안에서만 가입할 수 있습니다.', ephemeral=True)
        if self.bot.db.is_registered(interaction.user.id, interaction.guild_id):
            return await interaction.response.send_message('✅ 이미 가입되어 있습니다! `/잔액` 으로 확인해보세요.', ephemeral=True)

        self.bot.db.register(interaction.user.id, interaction.guild_id, 50000)

        embed = discord.Embed(title='🎉 가입 완료!', color=discord.Color.gold())
        embed.description = f'{interaction.user.mention}님, 환영합니다!'
        embed.add_field(name='💵 시작 자금', value='₩50,000', inline=False)
        embed.add_field(name='다음 단계', value='`/도움말` 로 명령어를 확인하고\n`/출석` 으로 매일 보상을 받으세요!', inline=False)
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        await interaction.response.send_message(embed=embed)

    # ── /잔액 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='잔액', description='현재 지갑과 은행 잔액을 확인합니다')
    @app_commands.describe(member='확인할 유저 (생략하면 본인)')
    async def balance(self, interaction: discord.Interaction, member: discord.Member = None):
        target = member or interaction.user
        u = self.bot.db.get_user(target.id, interaction.guild_id)
        if u is None:
            return await interaction.response.send_message(
                f'❌ {target.display_name}님은 아직 가입하지 않았습니다.', ephemeral=True
            )

        embed = discord.Embed(title=f'💰 {target.display_name}의 자산', color=discord.Color.gold())
        embed.add_field(name='💵 현금',  value=f'₩{u["balance"]:,}',  inline=True)
        embed.add_field(name='🏦 은행',  value=f'₩{u["bank"]:,} / ₩{u["bank_limit"]:,}', inline=True)
        embed.add_field(name='📦 총 자산', value=f'₩{u["balance"]+u["bank"]:,}', inline=False)
        embed.add_field(name='⭐ 레벨',  value=f'Lv.{u["level"]} ({u["xp"]}/{u["level"]*100} XP)', inline=True)
        if u['loan'] > 0:
            embed.add_field(name='💸 대출금',
                            value=f'₩{u["loan"]:,} (이자 {u["loan_rate"]*100:.1f}%)', inline=True)
        embed.set_thumbnail(url=target.display_avatar.url)
        await interaction.response.send_message(embed=embed)

    # ── /송금 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='송금', description='다른 유저에게 현금을 보냅니다')
    @app_commands.describe(member='받을 유저', amount='보낼 금액')
    async def transfer(self, interaction: discord.Interaction, member: discord.Member, amount: int):
        if member.id == interaction.user.id:
            return await interaction.response.send_message('❌ 자신에게 송금할 수 없습니다.', ephemeral=True)
        if member.bot:
            return await interaction.response.send_message('❌ 봇에게 송금할 수 없습니다.', ephemeral=True)
        if amount <= 0:
            return await interaction.response.send_message('❌ 1 이상 금액을 입력하세요.', ephemeral=True)
        if not self.bot.db.is_registered(member.id, interaction.guild_id):
            return await interaction.response.send_message(
                f'❌ {member.display_name}님은 아직 가입하지 않아 송금할 수 없습니다.', ephemeral=True
            )

        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        if u['balance'] < amount:
            return await interaction.response.send_message('❌ 현금이 부족합니다.', ephemeral=True)

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -amount)
        self.bot.db.update_balance(member.id, interaction.guild_id, amount)

        embed = discord.Embed(title='💸 송금 완료', color=discord.Color.green())
        embed.add_field(name='보낸 사람', value=interaction.user.mention, inline=True)
        embed.add_field(name='받은 사람', value=member.mention,          inline=True)
        embed.add_field(name='금액',       value=f'₩{amount:,}',         inline=False)
        await interaction.response.send_message(embed=embed)

    # ── /입금 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='입금', description='현금을 은행에 입금합니다')
    @app_commands.describe(amount='금액 (all 입력 시 전액)')
    async def deposit(self, interaction: discord.Interaction, amount: str):
        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        amt = u['balance'] if amount.lower() == 'all' else (int(amount) if amount.isdigit() else -1)
        if amt <= 0:
            return await interaction.response.send_message('❌ 올바른 금액을 입력하세요.', ephemeral=True)
        if u['balance'] < amt:
            return await interaction.response.send_message('❌ 현금이 부족합니다.', ephemeral=True)
        space = u['bank_limit'] - u['bank']
        if space <= 0:
            return await interaction.response.send_message('❌ 은행이 꽉 찼습니다.', ephemeral=True)
        actual = min(amt, space)
        self.bot.db.move_to_bank(interaction.user.id, interaction.guild_id, actual)
        await interaction.response.send_message(
            f'🏦 ₩{actual:,} 입금 완료! 은행 잔액: ₩{u["bank"]+actual:,}'
        )

    # ── /출금 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='출금', description='은행에서 현금을 출금합니다')
    @app_commands.describe(amount='금액 (all 입력 시 전액)')
    async def withdraw(self, interaction: discord.Interaction, amount: str):
        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        amt = u['bank'] if amount.lower() == 'all' else (int(amount) if amount.isdigit() else -1)
        if amt <= 0:
            return await interaction.response.send_message('❌ 올바른 금액을 입력하세요.', ephemeral=True)
        if u['bank'] < amt:
            return await interaction.response.send_message('❌ 은행 잔액이 부족합니다.', ephemeral=True)
        self.bot.db.move_from_bank(interaction.user.id, interaction.guild_id, amt)
        await interaction.response.send_message(
            f'💵 ₩{amt:,} 출금 완료! 현금: ₩{u["balance"]+amt:,}'
        )

    # ── /순위 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='순위', description='서버 부자 순위를 확인합니다')
    async def leaderboard(self, interaction: discord.Interaction):
        await interaction.response.defer()
        lb = self.bot.db.get_leaderboard(interaction.guild_id)
        medals = ['🥇', '🥈', '🥉']
        desc = ''
        for i, entry in enumerate(lb):
            try:
                m = interaction.guild.get_member(entry['user_id']) or \
                    await interaction.guild.fetch_member(entry['user_id'])
                name = m.display_name
            except Exception:
                name = f'유저 #{entry["user_id"]}'
            tag = medals[i] if i < 3 else f'`{i+1}.`'
            desc += f'{tag} **{name}** — ₩{entry["total"]:,}\n'
        embed = discord.Embed(title='🏆 서버 부자 순위', description=desc or '아직 아무도 없습니다.', color=discord.Color.gold())
        await interaction.followup.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Economy(bot))
