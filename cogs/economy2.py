"""경제 보완: 복권(/로또) · 도박 통계(/통계) · 업적(/업적)."""
import discord
from discord.ext import commands
from discord import app_commands
import random

TICKET_PRICE = 1000

ACHIEVEMENTS = {
    'first_steps': ('🎫 첫 발걸음',   '게임에 가입했다'),
    'gambler':     ('🎰 도박 중독자', '도박을 100회 플레이했다'),
    'high_roller': ('💎 하이롤러',    '누적 베팅 ₩1,000,000 이상'),
    'millionaire': ('🏰 백만장자',    '총 자산 ₩1,000,000 달성'),
    'big_win':     ('💰 대박',        '한 게임에서 ₩100,000 이상 획득'),
    'fast_reflex': ('⚡ 번개 반사신경', '반응속도 400ms 미만 기록'),
    'lucky7':      ('🍀 럭키 세븐',   '도박 50승 달성'),
    'streak7':     ('📅 개근상',      '7일 연속 출석'),
}


class Economy2(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ════════════════════════════════════════════════════════════════════════
    #  복권
    # ════════════════════════════════════════════════════════════════════════
    @app_commands.command(name='로또', description='복권 현황을 봅니다 (구매는 /로또구매)')
    async def lotto(self, interaction: discord.Interaction):
        gid = interaction.guild_id
        pot = self.bot.db.get_lottery_pot(gid)
        entries = self.bot.db.get_lottery_entries(gid)
        my = self.bot.db.get_tickets(interaction.user.id, gid)
        total_tickets = sum(t for _, t in entries)

        e = discord.Embed(title='🎟️ 복권', color=discord.Color.gold())
        e.add_field(name='💰 누적 상금', value=f'₩{pot:,}', inline=True)
        e.add_field(name='🎫 내 티켓', value=f'{my}장', inline=True)
        e.add_field(name='👥 참가자', value=f'{len(entries)}명 (총 {total_tickets}장)', inline=True)
        if my and total_tickets:
            e.add_field(name='내 당첨 확률', value=f'{my/total_tickets*100:.1f}%', inline=False)
        e.set_footer(text=f'티켓 1장 = ₩{TICKET_PRICE:,} · /로또구매 [개수] · /로또추첨')
        await interaction.response.send_message(embed=e)

    @app_commands.command(name='로또구매', description='복권 티켓을 구매합니다 (1장 ₩1,000)')
    @app_commands.describe(count='구매할 티켓 수')
    async def buy_lotto(self, interaction: discord.Interaction, count: int):
        if count < 1:
            return await interaction.response.send_message('❌ 1장 이상 구매하세요.', ephemeral=True)
        if count > 100:
            return await interaction.response.send_message('❌ 한 번에 최대 100장까지 구매할 수 있습니다.', ephemeral=True)
        cost = count * TICKET_PRICE
        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        if u['balance'] < cost:
            return await interaction.response.send_message(
                f'❌ 잔액 부족 (필요 ₩{cost:,} / 보유 ₩{u["balance"]:,})', ephemeral=True)

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -cost)
        self.bot.db.buy_tickets(interaction.user.id, interaction.guild_id, count, cost)
        my = self.bot.db.get_tickets(interaction.user.id, interaction.guild_id)

        e = discord.Embed(title='🎟️ 티켓 구매 완료!', color=discord.Color.green())
        e.add_field(name='구매', value=f'{count}장 (₩{cost:,})')
        e.add_field(name='보유 티켓', value=f'{my}장')
        e.add_field(name='누적 상금', value=f'₩{self.bot.db.get_lottery_pot(interaction.guild_id):,}', inline=False)
        await interaction.response.send_message(embed=e)

    @app_commands.command(name='로또추첨', description='복권을 추첨합니다! (참가자 2명 이상 필요)')
    async def draw_lotto(self, interaction: discord.Interaction):
        gid = interaction.guild_id
        entries = self.bot.db.get_lottery_entries(gid)
        pot = self.bot.db.get_lottery_pot(gid)
        if len(entries) < 2:
            return await interaction.response.send_message(
                '❌ 참가자가 2명 이상이어야 추첨할 수 있습니다.', ephemeral=True)

        # 티켓 수 가중 추첨
        pool = []
        for uid, tickets in entries:
            pool.extend([uid] * tickets)
        winner_id = random.choice(pool)
        self.bot.db.update_balance(winner_id, gid, pot)
        self.bot.db.reset_lottery(gid)

        try:
            member = interaction.guild.get_member(winner_id) or await interaction.guild.fetch_member(winner_id)
            name = member.mention
        except Exception:
            name = f'유저 #{winner_id}'
        total_tickets = sum(t for _, t in entries)
        winner_tickets = next(t for u, t in entries if u == winner_id)

        e = discord.Embed(title='🎉 복권 추첨 결과!', color=discord.Color.gold())
        e.description = f'당첨자: {name}'
        e.add_field(name='💰 당첨금', value=f'₩{pot:,}', inline=True)
        e.add_field(name='당첨 확률', value=f'{winner_tickets/total_tickets*100:.1f}%', inline=True)
        e.set_footer(text='복권이 초기화되었습니다. 새 회차를 시작하세요!')
        await interaction.response.send_message(embed=e)

    # ════════════════════════════════════════════════════════════════════════
    #  통계
    # ════════════════════════════════════════════════════════════════════════
    @app_commands.command(name='통계', description='도박 전적을 확인합니다')
    @app_commands.describe(member='확인할 유저 (생략 시 본인)')
    async def stats(self, interaction: discord.Interaction, member: discord.Member = None):
        target = member or interaction.user
        u = self.bot.db.get_user(target.id, interaction.guild_id)
        if u is None:
            return await interaction.response.send_message(
                f'❌ {target.display_name}님은 아직 가입하지 않았습니다.', ephemeral=True)

        played = u['games_played']
        won = u['games_won']
        rate = (won / played * 100) if played else 0
        net = u['total_won'] - u['total_wagered']

        e = discord.Embed(title=f'📊 {target.display_name}의 도박 전적', color=discord.Color.blurple())
        e.add_field(name='🎲 플레이 횟수', value=f'{played:,}회', inline=True)
        e.add_field(name='🏆 승리', value=f'{won:,}회', inline=True)
        e.add_field(name='📈 승률', value=f'{rate:.1f}%', inline=True)
        e.add_field(name='💸 누적 베팅', value=f'₩{u["total_wagered"]:,}', inline=True)
        e.add_field(name='💰 누적 상금', value=f'₩{u["total_won"]:,}', inline=True)
        e.add_field(name='🎯 최대 획득', value=f'₩{u["biggest_win"]:,}', inline=True)
        e.add_field(name='📉 도박 순손익',
                    value=f'{"+" if net>=0 else ""}₩{net:,}', inline=False)
        e.set_thumbnail(url=target.display_avatar.url)
        await interaction.response.send_message(embed=e)

    # ════════════════════════════════════════════════════════════════════════
    #  업적
    # ════════════════════════════════════════════════════════════════════════
    def _evaluate(self, uid, gid):
        """현재 상태로 달성 가능한 업적을 부여하고, 새로 딴 목록을 반환."""
        u = self.bot.db.get_user(uid, gid)
        total_asset = u['balance'] + u['bank']
        checks = {
            'first_steps': True,
            'gambler':     u['games_played'] >= 100,
            'high_roller': u['total_wagered'] >= 1_000_000,
            'millionaire': total_asset >= 1_000_000,
            'big_win':     u['biggest_win'] >= 100_000,
            'lucky7':      u['games_won'] >= 50,
            'streak7':     u['daily_streak'] >= 7,
        }
        newly = []
        for aid, ok in checks.items():
            if ok and self.bot.db.grant_achievement(uid, gid, aid):
                newly.append(aid)
        return newly

    @app_commands.command(name='업적', description='달성한 업적을 확인합니다')
    @app_commands.describe(member='확인할 유저 (생략 시 본인)')
    async def achievements(self, interaction: discord.Interaction, member: discord.Member = None):
        target = member or interaction.user
        if self.bot.db.get_user(target.id, interaction.guild_id) is None:
            return await interaction.response.send_message(
                f'❌ {target.display_name}님은 아직 가입하지 않았습니다.', ephemeral=True)

        # 본인 조회 시에만 신규 업적 자동 평가
        newly = self._evaluate(target.id, interaction.guild_id) if target.id == interaction.user.id else []
        owned = set(self.bot.db.get_achievements(target.id, interaction.guild_id))

        unlocked, locked = '', ''
        for aid, (name, desc) in ACHIEVEMENTS.items():
            if aid in owned:
                unlocked += f'{name} — {desc}\n'
            else:
                locked += f'🔒 ??? — {desc}\n'

        e = discord.Embed(title=f'🏆 {target.display_name}의 업적', color=discord.Color.gold())
        e.description = f'달성: **{len(owned)}/{len(ACHIEVEMENTS)}**'
        if unlocked:
            e.add_field(name='✅ 달성', value=unlocked, inline=False)
        if locked:
            e.add_field(name='🔒 미달성', value=locked, inline=False)
        await interaction.response.send_message(embed=e)
        if newly:
            names = ', '.join(ACHIEVEMENTS[a][0] for a in newly)
            await interaction.followup.send(f'🎉 새 업적 달성: {names}!')


async def setup(bot):
    await bot.add_cog(Economy2(bot))
