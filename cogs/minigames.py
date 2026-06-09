"""일/돈벌기 클릭 미니게임 4종: 반응속도 · 기억력 · 수학퀴즈 · 빠른클릭.
베팅이 아니라 실력으로 돈을 버는 게임. 각 게임마다 쿨타임이 있다.
"""
import discord
from discord.ext import commands
from discord import app_commands
import random
import asyncio
import time

COOLDOWNS = {
    'reaction': 300,
    'memory':   300,
    'math':     300,
    'clicker':  600,
}


# ════════════════════════════════════════════════════════════════════════════
#  반응속도
# ════════════════════════════════════════════════════════════════════════════
class ReactionView(discord.ui.View):
    def __init__(self, cog, uid, gid):
        super().__init__(timeout=15)
        self.cog = cog
        self.uid, self.gid = uid, gid
        self.green_at = None
        self.over = False
        self.btn = discord.ui.Button(label='🔴 기다리세요...', style=discord.ButtonStyle.danger)
        self.btn.callback = self.click
        self.add_item(self.btn)

    async def arm(self, message):
        self.message = message
        await asyncio.sleep(random.uniform(2.0, 5.0))
        if self.over:
            return
        self.btn.label = '🟢 지금 클릭!'
        self.btn.style = discord.ButtonStyle.success
        self.green_at = time.monotonic()
        try:
            await message.edit(embed=discord.Embed(
                title='⚡ 반응속도', description='# 🟢 지금 클릭하세요!', color=discord.Color.green()), view=self)
        except Exception:
            pass

    async def click(self, interaction: discord.Interaction):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('당신의 게임이 아닙니다.', ephemeral=True)
        if self.over:
            return await interaction.response.defer()
        self.over = True
        self.btn.disabled = True
        if self.green_at is None:
            # 초록 전에 누름 = 실패 (보상 없음, 쿨타임도 없음)
            e = discord.Embed(title='❌ 너무 빨라요!', color=discord.Color.red(),
                              description='초록불이 켜지기 전에 눌렀습니다. 다시 시도하세요.')
            return await interaction.response.edit_message(embed=e, view=self)
        rt = (time.monotonic() - self.green_at) * 1000   # ms
        reward = max(300, int(3000 - rt * 2))
        self.cog.bot.db.update_balance(self.uid, self.gid, reward)
        self.cog.bot.db.set_cooldown(self.uid, self.gid, 'reaction')
        await self.cog.check_speed_achievement(self.uid, self.gid, rt, interaction)
        e = discord.Embed(title='⚡ 반응속도 결과', color=discord.Color.green())
        e.add_field(name='반응 시간', value=f'{rt:.0f} ms')
        e.add_field(name='보상', value=f'₩{reward:,}')
        await interaction.response.edit_message(embed=e, view=self)
        self.stop()

    async def on_timeout(self):
        self.over = True


# ════════════════════════════════════════════════════════════════════════════
#  기억력 (색 순서)
# ════════════════════════════════════════════════════════════════════════════
class MemoryView(discord.ui.View):
    COLORS = [('🔴', 'red'), ('🟢', 'green'), ('🔵', 'blue'), ('🟡', 'yellow')]

    def __init__(self, cog, uid, gid, sequence):
        super().__init__(timeout=30)
        self.cog = cog
        self.uid, self.gid = uid, gid
        self.sequence = sequence
        self.progress = 0
        self.over = False
        for emoji, name in self.COLORS:
            btn = discord.ui.Button(label=emoji, style=discord.ButtonStyle.secondary)
            btn.callback = self._make_cb(name)
            self.add_item(btn)

    def _make_cb(self, name):
        async def cb(interaction: discord.Interaction):
            if interaction.user.id != self.uid:
                return await interaction.response.send_message('당신의 게임이 아닙니다.', ephemeral=True)
            if self.over:
                return await interaction.response.defer()
            if name == self.sequence[self.progress]:
                self.progress += 1
                if self.progress == len(self.sequence):
                    self.over = True
                    reward = 500 + len(self.sequence) * 400
                    self.cog.bot.db.update_balance(self.uid, self.gid, reward)
                    self.cog.bot.db.set_cooldown(self.uid, self.gid, 'memory')
                    for c in self.children:
                        c.disabled = True
                    e = discord.Embed(title='🧠 기억력 성공!', color=discord.Color.green(),
                                      description=f'{len(self.sequence)}개 순서를 모두 맞혔습니다!')
                    e.add_field(name='보상', value=f'₩{reward:,}')
                    return await interaction.response.edit_message(embed=e, view=self)
                e = discord.Embed(title='🧠 기억력', color=discord.Color.blue(),
                                  description=f'좋아요! ({self.progress}/{len(self.sequence)})\n계속 입력하세요.')
                await interaction.response.edit_message(embed=e, view=self)
            else:
                self.over = True
                for c in self.children:
                    c.disabled = True
                correct = ' '.join(dict(self.COLORS)[c] for c in self.sequence)
                e = discord.Embed(title='🧠 기억력 실패', color=discord.Color.red(),
                                  description=f'틀렸습니다! 정답: {correct}')
                self.cog.bot.db.set_cooldown(self.uid, self.gid, 'memory')
                await interaction.response.edit_message(embed=e, view=self)
            return None
        return cb

    async def on_timeout(self):
        self.over = True


# ════════════════════════════════════════════════════════════════════════════
#  수학 퀴즈
# ════════════════════════════════════════════════════════════════════════════
class MathView(discord.ui.View):
    def __init__(self, cog, uid, gid, answer, options, reward):
        super().__init__(timeout=15)
        self.cog = cog
        self.uid, self.gid = uid, gid
        self.answer = answer
        self.reward = reward
        self.over = False
        for opt in options:
            btn = discord.ui.Button(label=str(opt), style=discord.ButtonStyle.primary)
            btn.callback = self._make_cb(opt)
            self.add_item(btn)

    def _make_cb(self, opt):
        async def cb(interaction: discord.Interaction):
            if interaction.user.id != self.uid:
                return await interaction.response.send_message('당신의 게임이 아닙니다.', ephemeral=True)
            if self.over:
                return await interaction.response.defer()
            self.over = True
            self.cog.bot.db.set_cooldown(self.uid, self.gid, 'math')
            for c in self.children:
                c.disabled = True
            if opt == self.answer:
                self.cog.bot.db.update_balance(self.uid, self.gid, self.reward)
                e = discord.Embed(title='🧮 정답!', color=discord.Color.green(),
                                  description=f'정답은 **{self.answer}** 이었습니다.')
                e.add_field(name='보상', value=f'₩{self.reward:,}')
            else:
                e = discord.Embed(title='🧮 오답!', color=discord.Color.red(),
                                  description=f'정답은 **{self.answer}** 이었습니다. 선택: {opt}')
            await interaction.response.edit_message(embed=e, view=self)
        return cb

    async def on_timeout(self):
        self.over = True


# ════════════════════════════════════════════════════════════════════════════
#  빠른 클릭 (연타)
# ════════════════════════════════════════════════════════════════════════════
class ClickerView(discord.ui.View):
    DURATION = 10

    def __init__(self, cog, uid, gid):
        super().__init__(timeout=self.DURATION + 10)
        self.cog = cog
        self.uid, self.gid = uid, gid
        self.count = 0
        self.started = False
        self.over = False

    @discord.ui.button(label='👆 클릭!', style=discord.ButtonStyle.success)
    async def click(self, interaction: discord.Interaction, _btn):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('당신의 게임이 아닙니다.', ephemeral=True)
        if self.over:
            return await interaction.response.defer()
        self.count += 1
        await interaction.response.defer()

    async def run(self, message):
        self.message = message
        self.started = True
        await asyncio.sleep(self.DURATION)
        self.over = True
        for c in self.children:
            c.disabled = True
        reward = self.count * 120
        self.cog.bot.db.update_balance(self.uid, self.gid, reward)
        self.cog.bot.db.set_cooldown(self.uid, self.gid, 'clicker')
        e = discord.Embed(title='👆 빠른 클릭 종료!', color=discord.Color.green())
        e.add_field(name='클릭 수', value=f'{self.count}회')
        e.add_field(name='보상', value=f'₩{reward:,} (회당 ₩120)')
        try:
            await message.edit(embed=e, view=self)
        except Exception:
            pass
        self.stop()


# ════════════════════════════════════════════════════════════════════════════
#  Cog
# ════════════════════════════════════════════════════════════════════════════
class MiniGames(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _cd(self, uid, gid, action):
        inv = self.bot.db.get_inv(uid, gid)
        return self.bot.db.remaining_cd(uid, gid, action, COOLDOWNS[action], inv)

    async def check_speed_achievement(self, uid, gid, rt, interaction):
        if rt < 400 and self.bot.db.grant_achievement(uid, gid, 'fast_reflex'):
            try:
                await interaction.followup.send('🏆 업적 달성: **번개 반사신경** (반응속도 400ms 미만)!', ephemeral=True)
            except Exception:
                pass

    # ── /반응속도 ─────────────────────────────────────────────────────────
    @app_commands.command(name='반응속도', description='초록불이 켜지면 빠르게 클릭해 돈을 버세요!')
    async def reaction(self, interaction: discord.Interaction):
        cd = self._cd(interaction.user.id, interaction.guild_id, 'reaction')
        if cd:
            return await interaction.response.send_message(f'⏰ {cd} 후에 다시 시도하세요.', ephemeral=True)
        view = ReactionView(self, interaction.user.id, interaction.guild_id)
        e = discord.Embed(title='⚡ 반응속도', description='🔴 초록불이 켜질 때까지 기다리세요...',
                          color=discord.Color.red())
        await interaction.response.send_message(embed=e, view=view)
        msg = await interaction.original_response()
        asyncio.create_task(view.arm(msg))

    # ── /기억력 ───────────────────────────────────────────────────────────
    @app_commands.command(name='기억력', description='색 순서를 외워서 그대로 입력하세요!')
    async def memory(self, interaction: discord.Interaction):
        cd = self._cd(interaction.user.id, interaction.guild_id, 'memory')
        if cd:
            return await interaction.response.send_message(f'⏰ {cd} 후에 다시 시도하세요.', ephemeral=True)
        length = random.randint(3, 5)
        seq = [random.choice(['red', 'green', 'blue', 'yellow']) for _ in range(length)]
        emoji_map = {'red': '🔴', 'green': '🟢', 'blue': '🔵', 'yellow': '🟡'}
        shown = ' '.join(emoji_map[c] for c in seq)
        e = discord.Embed(title='🧠 기억력 — 순서를 외우세요!', color=discord.Color.gold(),
                          description=f'# {shown}\n{length}초 후에 사라집니다...')
        await interaction.response.send_message(embed=e)
        msg = await interaction.original_response()
        await asyncio.sleep(length + 1)
        view = MemoryView(self, interaction.user.id, interaction.guild_id, seq)
        e2 = discord.Embed(title='🧠 기억력 — 입력하세요!', color=discord.Color.blue(),
                           description=f'외운 순서대로 버튼을 누르세요. (0/{length})')
        await msg.edit(embed=e2, view=view)

    # ── /수학 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='수학', description='제한시간 안에 계산 문제를 풀어 돈을 버세요!')
    async def math(self, interaction: discord.Interaction):
        cd = self._cd(interaction.user.id, interaction.guild_id, 'math')
        if cd:
            return await interaction.response.send_message(f'⏰ {cd} 후에 다시 시도하세요.', ephemeral=True)
        op = random.choice(['+', '-', '×'])
        if op == '+':
            a, b = random.randint(10, 99), random.randint(10, 99); ans = a + b
        elif op == '-':
            a, b = random.randint(50, 99), random.randint(10, 49); ans = a - b
        else:
            a, b = random.randint(2, 12), random.randint(2, 12); ans = a * b
        options = {ans}
        while len(options) < 4:
            options.add(ans + random.randint(-10, 10))
        options = list(options)
        random.shuffle(options)
        reward = 1500
        view = MathView(self, interaction.user.id, interaction.guild_id, ans, options, reward)
        e = discord.Embed(title='🧮 수학 퀴즈', description=f'# {a} {op} {b} = ?',
                          color=discord.Color.purple())
        e.set_footer(text='15초 안에 정답을 고르세요!')
        await interaction.response.send_message(embed=e, view=view)

    # ── /빠른클릭 ─────────────────────────────────────────────────────────
    @app_commands.command(name='빠른클릭', description='10초 동안 최대한 많이 클릭해 돈을 버세요!')
    async def clicker(self, interaction: discord.Interaction):
        cd = self._cd(interaction.user.id, interaction.guild_id, 'clicker')
        if cd:
            return await interaction.response.send_message(f'⏰ {cd} 후에 다시 시도하세요.', ephemeral=True)
        view = ClickerView(self, interaction.user.id, interaction.guild_id)
        e = discord.Embed(title='👆 빠른 클릭!', color=discord.Color.green(),
                          description='**10초** 동안 버튼을 최대한 많이 누르세요!\n회당 ₩120')
        await interaction.response.send_message(embed=e, view=view)
        msg = await interaction.original_response()
        asyncio.create_task(view.run(msg))


async def setup(bot):
    await bot.add_cog(MiniGames(bot))
