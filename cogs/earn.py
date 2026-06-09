import discord
from discord.ext import commands
from discord import app_commands
import random
from datetime import datetime, date

# action: base cooldown in seconds
COOLDOWNS = {
    'daily':  86400,
    'work':    3600,
    'fish':    1800,
    'mine':    2700,
    'crime':   7200,
    'rob':     3600,
    'beg':      300,
}

JOBS = [
    ('💻 프로그래머',    500,  1500),
    ('🏥 의사',          800,  2000),
    ('🍳 요리사',        300,   900),
    ('🛵 배달부',        200,   600),
    ('🎥 유튜버',        100,  3000),
    ('📈 주식 트레이더', -500, 2500),
    ('🧹 청소부',        150,   450),
    ('⚖️ 변호사',        700,  1800),
    ('🚧 건설 노동자',   250,   700),
    ('🎮 프로게이머',    50,   4000),
]

FISH = [
    ('🐟 작은 물고기',      50,   150, 0.38),
    ('🐠 열대어',           150,  400, 0.24),
    ('🐡 복어',             200,  500, 0.15),
    ('🦈 상어',             500, 1500, 0.08),
    ('🐙 문어',             400, 1200, 0.07),
    ('🦞 랍스터',           600, 1800, 0.05),
    ('💎 다이아몬드 물고기', 2000, 5000, 0.02),
    ('👟 낡은 신발',        -50,  -10, 0.01),
]

MINE = [
    ('🪨 돌멩이',    20,   80, 0.33),
    ('⛏️ 석탄',      80,  200, 0.25),
    ('🔩 철광석',   150,  350, 0.20),
    ('🥇 금광석',   300,  700, 0.12),
    ('💎 다이아몬드', 500, 2000, 0.08),
    ('🌟 별똥돌',  1500, 5000, 0.02),
]

BEG = [
    ('행인이 동전을 던져줬습니다', 10, 50),
    ('아저씨가 지폐를 쥐어줬습니다', 50, 150),
    ('아무도 관심을 안 줬습니다', 0, 0),
    ('아주머니가 빵을 줬습니다', 30, 80),
    ('부자가 지나가며 돈을 뿌렸습니다', 100, 300),
    ('강아지가 쫓아와 도망쳤습니다', -50, -10),
]

CRIMES = [
    ('🏪 편의점 털기',  500,  1500,  600),
    ('🏦 은행 강도',   2000,  5000, 3600),
    ('💻 해킹',        1000,  3000, 1800),
    ('🚗 차량 절도',    800,  2000,  900),
    ('💊 밀수',        1500,  4000, 2400),
    ('🏠 주택 침입',    400,  1200,  720),
]


def weighted_choice(table):
    rand = random.random()
    cum = 0.0
    for row in table:
        cum += row[-1]
        if rand <= cum:
            return row
    return table[-1]


class Earn(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _cd(self, uid, gid, action, inv):
        return self.bot.db.remaining_cd(uid, gid, action, COOLDOWNS[action], inv)

    def _prison(self, uid, gid):
        return self.bot.db.in_prison(uid, gid)

    # ── /출석 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='출석', description='매일 출석 보상! 연속 출석할수록 보너스가 커집니다')
    async def daily(self, interaction: discord.Interaction):
        uid, gid = interaction.user.id, interaction.guild_id
        u = self.bot.db.get_user(uid, gid)
        if u['last_daily'] == date.today().isoformat():
            return await interaction.response.send_message(
                '⏰ 오늘은 이미 출석했습니다. 내일 다시 오세요!', ephemeral=True)

        streak = self.bot.db.update_streak(uid, gid)
        base, bonus = 1000, u['level'] * 100
        streak_bonus = min(streak * 300, 9000)           # 연속일×300, 최대 9000
        total = base + bonus + streak_bonus
        self.bot.db.update_balance(uid, gid, total)

        embed = discord.Embed(title='📅 출석 완료!', color=discord.Color.green())
        embed.add_field(name='기본 보상',     value=f'₩{base:,}')
        embed.add_field(name='레벨 보너스',   value=f'₩{bonus:,}')
        embed.add_field(name='🔥 연속 출석',  value=f'{streak}일째 (+₩{streak_bonus:,})')
        embed.add_field(name='총 획득',       value=f'₩{total:,}', inline=False)
        if streak >= 7:
            embed.set_footer(text='🔥 일주일 연속 출석 달성! 대단해요!')
        else:
            embed.set_footer(text=f'연속 {7-streak}일 더 출석하면 최대 보너스!')
        await interaction.response.send_message(embed=embed)

    # ── /일 ───────────────────────────────────────────────────────────────
    @app_commands.command(name='일', description='일해서 돈을 법니다 (쿨타임 1시간)')
    async def work(self, interaction: discord.Interaction):
        p = self._prison(interaction.user.id, interaction.guild_id)
        if p:
            return await interaction.response.send_message(f'⛓️ 감옥에 있습니다. **{p}** 후 석방됩니다.', ephemeral=True)
        inv = self.bot.db.get_inv(interaction.user.id, interaction.guild_id)
        cd = self._cd(interaction.user.id, interaction.guild_id, 'work', inv)
        if cd:
            return await interaction.response.send_message(f'⏰ 아직 일할 수 없습니다. **{cd}** 후에 다시 시도하세요.', ephemeral=True)

        name, lo, hi = random.choice(JOBS)
        earned = random.randint(lo, hi)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, earned)
        self.bot.db.set_cooldown(interaction.user.id, interaction.guild_id, 'work')

        color = discord.Color.blue() if earned >= 0 else discord.Color.red()
        embed = discord.Embed(title='💼 근무 완료!', color=color)
        embed.description = f'**{name}** 으로 일했습니다.'
        embed.add_field(name='손익', value=f'{"+" if earned>=0 else ""}₩{earned:,}')
        await interaction.response.send_message(embed=embed)

    # ── /낚시 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='낚시', description='낚시로 돈을 법니다 (쿨타임 30분)')
    async def fish(self, interaction: discord.Interaction):
        p = self._prison(interaction.user.id, interaction.guild_id)
        if p:
            return await interaction.response.send_message(f'⛓️ 감옥에 있습니다. **{p}** 후 석방됩니다.', ephemeral=True)
        inv = self.bot.db.get_inv(interaction.user.id, interaction.guild_id)
        cd = self._cd(interaction.user.id, interaction.guild_id, 'fish', inv)
        if cd:
            return await interaction.response.send_message(f'⏰ 낚싯대를 준비 중입니다. **{cd}** 후에 다시 시도하세요.', ephemeral=True)

        mult = 1.5 if 'fishing_rod' in inv else 1.0
        name, lo, hi, _ = weighted_choice(FISH)
        earned = int(random.randint(lo, hi) * mult)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, earned)
        self.bot.db.set_cooldown(interaction.user.id, interaction.guild_id, 'fish')

        color = discord.Color.blue() if earned >= 0 else discord.Color.red()
        embed = discord.Embed(title='🎣 낚시 결과', color=color)
        embed.add_field(name='잡은 것', value=name)
        embed.add_field(name='가치',    value=f'₩{earned:,}')
        if mult > 1:
            embed.set_footer(text='🎣 낚싯대 보너스 적용')
        await interaction.response.send_message(embed=embed)

    # ── /채굴 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='채굴', description='광물을 캐서 돈을 법니다 (쿨타임 45분)')
    async def mine(self, interaction: discord.Interaction):
        p = self._prison(interaction.user.id, interaction.guild_id)
        if p:
            return await interaction.response.send_message(f'⛓️ 감옥에 있습니다. **{p}** 후 석방됩니다.', ephemeral=True)
        inv = self.bot.db.get_inv(interaction.user.id, interaction.guild_id)
        cd = self._cd(interaction.user.id, interaction.guild_id, 'mine', inv)
        if cd:
            return await interaction.response.send_message(f'⏰ 광산에서 쉬는 중입니다. **{cd}** 후에 다시 시도하세요.', ephemeral=True)

        mult = 1.5 if 'pickaxe' in inv else 1.0
        name, lo, hi, _ = weighted_choice(MINE)
        earned = int(random.randint(lo, hi) * mult)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, earned)
        self.bot.db.set_cooldown(interaction.user.id, interaction.guild_id, 'mine')

        embed = discord.Embed(title='⛏️ 채굴 결과', color=discord.Color.dark_gray())
        embed.add_field(name='발견',  value=name)
        embed.add_field(name='가치', value=f'₩{earned:,}')
        if mult > 1:
            embed.set_footer(text='⛏️ 곡괭이 보너스 적용')
        await interaction.response.send_message(embed=embed)

    # ── /구걸 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='구걸', description='동냥을 합니다 (쿨타임 5분)')
    async def beg(self, interaction: discord.Interaction):
        inv = self.bot.db.get_inv(interaction.user.id, interaction.guild_id)
        cd = self._cd(interaction.user.id, interaction.guild_id, 'beg', inv)
        if cd:
            return await interaction.response.send_message(f'⏰ **{cd}** 후에 다시 구걸하세요.', ephemeral=True)

        scenario, lo, hi = random.choice(BEG)
        earned = 0 if lo == hi == 0 else random.randint(lo, hi)
        if earned != 0:
            self.bot.db.update_balance(interaction.user.id, interaction.guild_id, earned)
        self.bot.db.set_cooldown(interaction.user.id, interaction.guild_id, 'beg')

        color = discord.Color.green() if earned > 0 else (discord.Color.light_gray() if earned == 0 else discord.Color.red())
        embed = discord.Embed(title='🙏 구걸', description=scenario, color=color)
        if earned != 0:
            embed.add_field(name='결과', value=f'{"+" if earned>0 else ""}₩{earned:,}')
        await interaction.response.send_message(embed=embed)

    # ── /범죄 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='범죄', description='범죄를 저질러 큰 돈을 법니다 — 실패 시 감옥!')
    async def crime(self, interaction: discord.Interaction):
        p = self._prison(interaction.user.id, interaction.guild_id)
        if p:
            return await interaction.response.send_message(f'⛓️ 이미 감옥에 있습니다. **{p}** 후 석방됩니다.', ephemeral=True)
        inv = self.bot.db.get_inv(interaction.user.id, interaction.guild_id)
        cd = self._cd(interaction.user.id, interaction.guild_id, 'crime', inv)
        if cd:
            return await interaction.response.send_message(f'⏰ 경찰이 수배 중입니다. **{cd}** 후에 다시 시도하세요.', ephemeral=True)

        mult = 1.3 if 'getaway_car' in inv else 1.0
        success_rate = min(0.5 * mult, 0.75)
        name, lo, hi, jail_sec = random.choice(CRIMES)
        self.bot.db.set_cooldown(interaction.user.id, interaction.guild_id, 'crime')

        if random.random() < success_rate:
            reward = random.randint(lo, hi)
            self.bot.db.update_balance(interaction.user.id, interaction.guild_id, reward)
            embed = discord.Embed(title='🦹 범죄 성공!', description=f'**{name}** 성공!', color=discord.Color.green())
            embed.add_field(name='획득', value=f'₩{reward:,}')
        else:
            fine = random.randint(lo // 4, lo // 2)
            self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -fine)
            until = datetime.now().timestamp() + jail_sec
            self.bot.db.set_prison(interaction.user.id, interaction.guild_id, until)
            embed = discord.Embed(title='👮 범죄 실패!', description=f'**{name}** 실패로 체포!', color=discord.Color.red())
            embed.add_field(name='벌금',     value=f'₩{fine:,}')
            embed.add_field(name='수감 시간', value=f'{jail_sec//60}분')
            embed.set_footer(text='/보석 또는 /탈옥 명령어를 사용하세요')
        await interaction.response.send_message(embed=embed)

    # ── /강도 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='강도', description='다른 유저에게 강도질합니다! (쿨타임 1시간)')
    @app_commands.describe(member='강도질할 유저')
    async def rob(self, interaction: discord.Interaction, member: discord.Member):
        if member.id == interaction.user.id or member.bot:
            return await interaction.response.send_message('❌ 대상이 올바르지 않습니다.', ephemeral=True)
        p = self._prison(interaction.user.id, interaction.guild_id)
        if p:
            return await interaction.response.send_message(f'⛓️ 감옥에 있습니다. **{p}** 후 석방됩니다.', ephemeral=True)
        inv = self.bot.db.get_inv(interaction.user.id, interaction.guild_id)
        cd = self._cd(interaction.user.id, interaction.guild_id, 'rob', inv)
        if cd:
            return await interaction.response.send_message(f'⏰ **{cd}** 후에 다시 시도하세요.', ephemeral=True)

        target = self.bot.db.get_user(member.id, interaction.guild_id)
        if target is None:
            return await interaction.response.send_message(
                f'❌ {member.display_name}님은 아직 가입하지 않았습니다.', ephemeral=True
            )
        if target['balance'] < 500:
            return await interaction.response.send_message('❌ 상대방 현금이 너무 적습니다 (최소 ₩500).', ephemeral=True)

        mult = 1.3 if 'getaway_car' in inv else 1.0
        success_rate = min(0.4 * mult, 0.65)
        self.bot.db.set_cooldown(interaction.user.id, interaction.guild_id, 'rob')

        if random.random() < success_rate:
            stolen = random.randint(int(target['balance'] * 0.1), int(target['balance'] * 0.3))
            self.bot.db.update_balance(interaction.user.id, interaction.guild_id,  stolen)
            self.bot.db.update_balance(member.id, interaction.guild_id, -stolen)
            embed = discord.Embed(title='🔫 강도 성공!', description=f'{member.mention}에게서 훔쳤습니다!', color=discord.Color.green())
            embed.add_field(name='훔친 금액', value=f'₩{stolen:,}')
        else:
            fine = random.randint(200, 700)
            until = datetime.now().timestamp() + 1800
            self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -fine)
            self.bot.db.set_prison(interaction.user.id, interaction.guild_id, until)
            embed = discord.Embed(title='👮 강도 실패!', description=f'{member.mention}의 반격으로 체포!', color=discord.Color.red())
            embed.add_field(name='벌금',     value=f'₩{fine:,}')
            embed.add_field(name='수감 시간', value='30분')
        await interaction.response.send_message(embed=embed)


async def setup(bot):
    await bot.add_cog(Earn(bot))
