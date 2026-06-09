"""추가 도박 게임 7종: 크래시 · 마인즈 · 하이로우 · 림보 · 바카라 · 가위바위보 · 경마.
모두 패배 시 베팅액의 1.5배 손실(loss_penalty) + 통계 기록(record_gamble)을 적용한다.
"""
import discord
from discord.ext import commands
from discord import app_commands
import random
import asyncio

CARD_SUITS = ['♠', '♥', '♦', '♣']
CARD_NAMES = {1: 'A', 11: 'J', 12: 'Q', 13: 'K'}


def card_str(rank):
    name = CARD_NAMES.get(rank, str(rank))
    return f'{name}{random.choice(CARD_SUITS)}'


# ════════════════════════════════════════════════════════════════════════════
#  공통 베팅 헬퍼 (Cog가 제공, View가 참조)
# ════════════════════════════════════════════════════════════════════════════
class BetMixin:
    def check_bet(self, uid, gid, bet):
        if bet < 100:
            return '❌ 최소 베팅액은 ₩100입니다.'
        u = self.bot.db.get_user(uid, gid)
        if u['balance'] < bet:
            return f'❌ 잔액이 부족합니다. (보유 ₩{u["balance"]:,})'
        return None

    def win(self, uid, gid, bet, payout_total):
        """payout_total = 돌려받는 총액(베팅 포함)."""
        self.bot.db.update_balance(uid, gid, payout_total)
        self.bot.db.record_gamble(uid, gid, bet, True, payout_total)

    def lose(self, uid, gid, bet):
        self.bot.db.loss_penalty(uid, gid, bet)
        self.bot.db.record_gamble(uid, gid, bet, False)

    def push(self, uid, gid, bet):
        """무승부 — 베팅 반환, 통계엔 미집계."""
        self.bot.db.update_balance(uid, gid, bet)


# ════════════════════════════════════════════════════════════════════════════
#  크래시 (실시간 배율 상승)
# ════════════════════════════════════════════════════════════════════════════
class CrashView(discord.ui.View):
    def __init__(self, cog, uid, gid, bet):
        super().__init__(timeout=60)
        self.cog = cog
        self.uid, self.gid, self.bet = uid, gid, bet
        self.mult = 1.00
        # 공정 크래시 포인트 (house edge ~3%)
        r = random.random()
        self.crash_at = max(1.00, round(0.97 / (1 - r), 2))
        self.cashed = False
        self.over = False

    def embed(self, status='running'):
        if status == 'running':
            c = discord.Color.green()
            title = '🚀 크래시 — 상승 중!'
            desc = f'## 📈 {self.mult:.2f}x\n캐시아웃을 누르면 **₩{int(self.bet*self.mult):,}** 획득!'
        elif status == 'cashed':
            c = discord.Color.gold()
            title = '💰 캐시아웃 성공!'
            net = int(self.bet * self.mult) - self.bet
            desc = f'## ✅ {self.mult:.2f}x 에서 탈출!\n획득 ₩{int(self.bet*self.mult):,} (순익 +₩{net:,})'
        else:
            c = discord.Color.red()
            title = '💥 크래시!'
            desc = f'## 💥 {self.crash_at:.2f}x 에서 폭발!\n베팅 ₩{self.bet:,}의 1.5배 손실 (-₩{int(self.bet*1.5):,})'
        e = discord.Embed(title=title, description=desc, color=c)
        return e

    @discord.ui.button(label='💰 캐시아웃', style=discord.ButtonStyle.success)
    async def cashout(self, interaction: discord.Interaction, _btn):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('당신의 게임이 아닙니다.', ephemeral=True)
        if self.over:
            return await interaction.response.send_message('이미 종료됐습니다.', ephemeral=True)
        self.cashed = True
        self.over = True
        payout = int(self.bet * self.mult)
        self.cog.win(self.uid, self.gid, self.bet, payout)
        _btn.disabled = True
        await interaction.response.edit_message(embed=self.embed('cashed'), view=self)
        self.stop()

    async def run(self, message):
        self.message = message
        await asyncio.sleep(1.0)
        while not self.over:
            # 배율 지수 상승
            self.mult = round(self.mult * random.uniform(1.06, 1.15), 2)
            if self.mult >= self.crash_at:
                self.over = True
                self.cog.lose(self.uid, self.gid, self.bet)
                for c in self.children:
                    c.disabled = True
                try:
                    await message.edit(embed=self.embed('crashed'), view=self)
                except Exception:
                    pass
                self.stop()
                return
            try:
                await message.edit(embed=self.embed('running'), view=self)
            except Exception:
                pass
            await asyncio.sleep(max(0.45, 0.9 - self.mult * 0.05))

    async def on_timeout(self):
        if not self.over:           # 안전장치: 방치 시 폭발 처리
            self.over = True
            self.cog.lose(self.uid, self.gid, self.bet)


# ════════════════════════════════════════════════════════════════════════════
#  마인즈 (4x4 지뢰밭)
# ════════════════════════════════════════════════════════════════════════════
class MinesView(discord.ui.View):
    SIZE = 16

    def __init__(self, cog, uid, gid, bet, mines):
        super().__init__(timeout=120)
        self.cog = cog
        self.uid, self.gid, self.bet = uid, gid, bet
        self.mines = mines
        self.bomb_positions = set(random.sample(range(self.SIZE), mines))
        self.opened = set()
        self.over = False
        self.mult = 1.0
        for i in range(self.SIZE):
            btn = discord.ui.Button(label='⬜', style=discord.ButtonStyle.secondary, row=i // 4)
            btn.callback = self._make_cb(i)
            self.add_item(btn)
        cash = discord.ui.Button(label='💰 캐시아웃', style=discord.ButtonStyle.success, row=4)
        cash.callback = self.cashout
        self.add_item(cash)

    def _recalc_mult(self):
        safe = self.SIZE - self.mines
        k = len(self.opened)
        m = 1.0
        for i in range(k):
            m *= (self.SIZE - i) / (safe - i)
        self.mult = round(m * 0.97, 2)

    def _make_cb(self, idx):
        async def cb(interaction: discord.Interaction):
            if interaction.user.id != self.uid:
                return await interaction.response.send_message('당신의 게임이 아닙니다.', ephemeral=True)
            if self.over or idx in self.opened:
                return await interaction.response.defer()
            if idx in self.bomb_positions:
                self.over = True
                self.cog.lose(self.uid, self.gid, self.bet)
                self._reveal()
                e = discord.Embed(title='💥 지뢰 폭발!', color=discord.Color.red(),
                                  description=f'베팅 ₩{self.bet:,}의 1.5배 손실 (-₩{int(self.bet*1.5):,})')
                return await interaction.response.edit_message(embed=e, view=self)
            self.opened.add(idx)
            self._recalc_mult()
            for c in self.children:
                pass
            self.children[idx].label = '💎'
            self.children[idx].style = discord.ButtonStyle.primary
            self.children[idx].disabled = True
            if len(self.opened) == self.SIZE - self.mines:   # 전부 개봉 = 자동 캐시아웃
                return await self._do_cashout(interaction)
            await interaction.response.edit_message(embed=self.embed(), view=self)
        return cb

    def _reveal(self):
        for i in range(self.SIZE):
            if i in self.bomb_positions:
                self.children[i].label = '💣'
                self.children[i].style = discord.ButtonStyle.danger
            self.children[i].disabled = True

    def embed(self):
        nxt = self.mult
        # 다음 칸 배율 미리보기
        safe = self.SIZE - self.mines
        k = len(self.opened)
        if k < safe:
            nm = 1.0
            for i in range(k + 1):
                nm *= (self.SIZE - i) / (safe - i)
            nxt = round(nm * 0.97, 2)
        e = discord.Embed(title='💎 마인즈', color=discord.Color.blue())
        e.description = (f'지뢰 {self.mines}개 · 개봉 {len(self.opened)}칸\n'
                         f'현재 배율 **{self.mult:.2f}x** (₩{int(self.bet*self.mult):,})\n'
                         f'다음 칸 성공 시 **{nxt:.2f}x**')
        e.set_footer(text='💎=안전 / 💣=지뢰 · 캐시아웃으로 확정')
        return e

    async def _do_cashout(self, interaction):
        self.over = True
        payout = int(self.bet * self.mult)
        self.cog.win(self.uid, self.gid, self.bet, payout)
        self._reveal()
        net = payout - self.bet
        e = discord.Embed(title='💰 캐시아웃!', color=discord.Color.gold(),
                          description=f'{self.mult:.2f}x → ₩{payout:,} 획득 (순익 +₩{net:,})')
        await interaction.response.edit_message(embed=e, view=self)
        self.stop()

    async def cashout(self, interaction: discord.Interaction):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('당신의 게임이 아닙니다.', ephemeral=True)
        if self.over or not self.opened:
            return await interaction.response.send_message('최소 1칸은 열어야 합니다.', ephemeral=True)
        await self._do_cashout(interaction)


# ════════════════════════════════════════════════════════════════════════════
#  하이로우 (다음 카드 높낮이 누적)
# ════════════════════════════════════════════════════════════════════════════
class HiLoView(discord.ui.View):
    def __init__(self, cog, uid, gid, bet):
        super().__init__(timeout=90)
        self.cog = cog
        self.uid, self.gid, self.bet = uid, gid, bet
        self.current = random.randint(2, 13)
        self.card = card_str(self.current)
        self.mult = 1.0
        self.over = False

    def _odds(self, higher):
        # 현재보다 높은/낮은 카드 비율 기반 배율(edge 5%)
        if higher:
            cnt = 13 - self.current      # 높은 카드 수
        else:
            cnt = self.current - 1       # 낮은 카드 수
        if cnt <= 0:
            return 0
        prob = cnt / 13
        return round(0.95 / prob, 2)

    def embed(self, msg=None):
        e = discord.Embed(title='🎴 하이로우', color=discord.Color.purple())
        e.description = (f'현재 카드: **{self.card}**\n'
                         f'누적 배율: **{self.mult:.2f}x** (₩{int(self.bet*self.mult):,})')
        hi, lo = self._odds(True), self._odds(False)
        e.add_field(name='⬆️ 높음', value=f'{hi:.2f}x' if hi else '불가', inline=True)
        e.add_field(name='⬇️ 낮음', value=f'{lo:.2f}x' if lo else '불가', inline=True)
        if msg:
            e.add_field(name='결과', value=msg, inline=False)
        e.set_footer(text='맞추면 배율 누적 · 캐시아웃으로 확정 · 틀리면 1.5배 손실')
        return e

    async def _guess(self, interaction, higher):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('당신의 게임이 아닙니다.', ephemeral=True)
        if self.over:
            return await interaction.response.defer()
        odds = self._odds(higher)
        if odds == 0:
            return await interaction.response.send_message('그 방향은 선택할 수 없습니다.', ephemeral=True)
        nxt = random.randint(2, 13)
        win = (higher and nxt > self.current) or (not higher and nxt < self.current)
        tie = nxt == self.current
        old = self.card
        self.current = nxt
        self.card = card_str(nxt)
        if tie:
            return await interaction.response.edit_message(
                embed=self.embed(f'🟰 {old} → {self.card} 동점! 무효, 다시 선택하세요.'), view=self)
        if win:
            self.mult = round(self.mult * odds, 2)
            await interaction.response.edit_message(
                embed=self.embed(f'✅ {old} → {self.card} 적중! 배율 누적'), view=self)
        else:
            self.over = True
            self.cog.lose(self.uid, self.gid, self.bet)
            for c in self.children:
                c.disabled = True
            e = discord.Embed(title='🎴 하이로우 — 실패', color=discord.Color.red(),
                              description=f'{old} → {self.card} 빗나감!\n베팅 ₩{self.bet:,}의 1.5배 손실 (-₩{int(self.bet*1.5):,})')
            await interaction.response.edit_message(embed=e, view=self)
            self.stop()

    @discord.ui.button(label='⬆️ 높음', style=discord.ButtonStyle.primary)
    async def higher(self, interaction, _b): await self._guess(interaction, True)

    @discord.ui.button(label='⬇️ 낮음', style=discord.ButtonStyle.primary)
    async def lower(self, interaction, _b): await self._guess(interaction, False)

    @discord.ui.button(label='💰 캐시아웃', style=discord.ButtonStyle.success)
    async def cashout(self, interaction, _b):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('당신의 게임이 아닙니다.', ephemeral=True)
        if self.over:
            return await interaction.response.defer()
        if self.mult <= 1.0:
            return await interaction.response.send_message('최소 1회는 맞춰야 캐시아웃할 수 있습니다.', ephemeral=True)
        self.over = True
        payout = int(self.bet * self.mult)
        self.cog.win(self.uid, self.gid, self.bet, payout)
        for c in self.children:
            c.disabled = True
        net = payout - self.bet
        e = discord.Embed(title='💰 하이로우 — 캐시아웃!', color=discord.Color.gold(),
                          description=f'{self.mult:.2f}x → ₩{payout:,} 획득 (순익 +₩{net:,})')
        await interaction.response.edit_message(embed=e, view=self)
        self.stop()


# ════════════════════════════════════════════════════════════════════════════
#  가위바위보
# ════════════════════════════════════════════════════════════════════════════
class RPSView(discord.ui.View):
    EMOJI = {'rock': '✊', 'scissors': '✌️', 'paper': '✋'}
    KO = {'rock': '바위', 'scissors': '가위', 'paper': '보'}
    BEATS = {'rock': 'scissors', 'scissors': 'paper', 'paper': 'rock'}

    def __init__(self, cog, uid, gid, bet):
        super().__init__(timeout=30)
        self.cog = cog
        self.uid, self.gid, self.bet = uid, gid, bet
        self.over = False

    async def _play(self, interaction, choice):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('당신의 게임이 아닙니다.', ephemeral=True)
        if self.over:
            return await interaction.response.defer()
        self.over = True
        bot_choice = random.choice(list(self.EMOJI))
        for c in self.children:
            c.disabled = True
        if choice == bot_choice:
            self.cog.push(self.uid, self.gid, self.bet)
            res, color, net = '🤝 무승부! 베팅금 반환', discord.Color.light_gray(), 0
        elif self.BEATS[choice] == bot_choice:
            self.cog.win(self.uid, self.gid, self.bet, self.bet * 2)
            res, color, net = '🎉 승리! 2배 획득', discord.Color.green(), self.bet
        else:
            self.cog.lose(self.uid, self.gid, self.bet)
            res, color, net = '😔 패배! 1.5배 손실', discord.Color.red(), -int(self.bet * 1.5)
        e = discord.Embed(title='✊✌️✋ 가위바위보', color=color)
        e.add_field(name='나', value=f'{self.EMOJI[choice]} {self.KO[choice]}')
        e.add_field(name='봇', value=f'{self.EMOJI[bot_choice]} {self.KO[bot_choice]}')
        e.add_field(name='결과', value=res, inline=False)
        e.add_field(name='손익', value=f'{"+" if net>=0 else ""}₩{net:,}', inline=False)
        await interaction.response.edit_message(embed=e, view=self)
        self.stop()

    @discord.ui.button(label='바위 ✊', style=discord.ButtonStyle.primary)
    async def rock(self, i, _b): await self._play(i, 'rock')

    @discord.ui.button(label='가위 ✌️', style=discord.ButtonStyle.primary)
    async def scissors(self, i, _b): await self._play(i, 'scissors')

    @discord.ui.button(label='보 ✋', style=discord.ButtonStyle.primary)
    async def paper(self, i, _b): await self._play(i, 'paper')


# ════════════════════════════════════════════════════════════════════════════
#  Cog
# ════════════════════════════════════════════════════════════════════════════
class Gambling2(commands.Cog, BetMixin):
    def __init__(self, bot):
        self.bot = bot

    # ── /크래시 ───────────────────────────────────────────────────────────
    @app_commands.command(name='크래시', description='배율이 폭발하기 전에 캐시아웃하세요!')
    @app_commands.describe(bet='베팅 금액')
    async def crash(self, interaction: discord.Interaction, bet: int):
        err = self.check_bet(interaction.user.id, interaction.guild_id, bet)
        if err:
            return await interaction.response.send_message(err, ephemeral=True)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        view = CrashView(self, interaction.user.id, interaction.guild_id, bet)
        await interaction.response.send_message(embed=view.embed('running'), view=view)
        msg = await interaction.original_response()
        asyncio.create_task(view.run(msg))

    # ── /마인즈 ───────────────────────────────────────────────────────────
    @app_commands.command(name='마인즈', description='지뢰를 피해 다이아를 캐세요! (4x4)')
    @app_commands.describe(bet='베팅 금액', mines='지뢰 개수 (1~10, 기본 3)')
    async def mines(self, interaction: discord.Interaction, bet: int, mines: int = 3):
        err = self.check_bet(interaction.user.id, interaction.guild_id, bet)
        if err:
            return await interaction.response.send_message(err, ephemeral=True)
        if not 1 <= mines <= 10:
            return await interaction.response.send_message('❌ 지뢰는 1~10개 사이여야 합니다.', ephemeral=True)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        view = MinesView(self, interaction.user.id, interaction.guild_id, bet, mines)
        await interaction.response.send_message(embed=view.embed(), view=view)

    # ── /하이로우 ─────────────────────────────────────────────────────────
    @app_commands.command(name='하이로우', description='다음 카드의 높낮이를 연속으로 맞춰 배율을 쌓으세요!')
    @app_commands.describe(bet='베팅 금액')
    async def hilo(self, interaction: discord.Interaction, bet: int):
        err = self.check_bet(interaction.user.id, interaction.guild_id, bet)
        if err:
            return await interaction.response.send_message(err, ephemeral=True)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        view = HiLoView(self, interaction.user.id, interaction.guild_id, bet)
        await interaction.response.send_message(embed=view.embed(), view=view)

    # ── /림보 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='림보', description='목표 배율을 정하고 그 이상이 나오면 승리!')
    @app_commands.describe(bet='베팅 금액', target='목표 배율 (예: 2.0 = 2배, 최소 1.01)')
    async def limbo(self, interaction: discord.Interaction, bet: int, target: float):
        err = self.check_bet(interaction.user.id, interaction.guild_id, bet)
        if err:
            return await interaction.response.send_message(err, ephemeral=True)
        if target < 1.01 or target > 1000:
            return await interaction.response.send_message('❌ 목표 배율은 1.01 ~ 1000 사이여야 합니다.', ephemeral=True)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        r = random.random()
        roll = max(1.00, round(0.99 / (1 - r), 2))
        won = roll >= target
        if won:
            payout = int(bet * target)
            self.win(interaction.user.id, interaction.guild_id, bet, payout)
            net = payout - bet
        else:
            self.lose(interaction.user.id, interaction.guild_id, bet)
            net = -int(bet * 1.5)
        e = discord.Embed(title='🚀 림보', color=discord.Color.gold() if won else discord.Color.red())
        e.add_field(name='목표 배율', value=f'{target:.2f}x', inline=True)
        e.add_field(name='결과 배율', value=f'**{roll:.2f}x**', inline=True)
        e.add_field(name='판정', value='🎉 승리!' if won else '😔 폭락!', inline=True)
        e.add_field(name='손익', value=f'{"+" if net>=0 else ""}₩{net:,}', inline=False)
        if not won:
            e.set_footer(text='💢 패배 시 베팅액의 1.5배 손실')
        await interaction.response.send_message(embed=e)

    # ── /바카라 ───────────────────────────────────────────────────────────
    @app_commands.command(name='바카라', description='플레이어 vs 뱅커 — 9에 가까운 쪽 승리')
    @app_commands.describe(bet='베팅 금액', side='베팅 대상')
    @app_commands.choices(side=[
        app_commands.Choice(name='플레이어 (2배)', value='player'),
        app_commands.Choice(name='뱅커 (1.95배)', value='banker'),
        app_commands.Choice(name='타이/무승부 (8배)', value='tie'),
    ])
    async def baccarat(self, interaction: discord.Interaction, bet: int, side: str):
        err = self.check_bet(interaction.user.id, interaction.guild_id, bet)
        if err:
            return await interaction.response.send_message(err, ephemeral=True)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)

        def draw():
            return [random.randint(1, 13) for _ in range(2)]

        def baccarat_total(cards):
            # 10/J/Q/K = 0점, A=1, 나머지는 끗수, 합의 끝자리
            s = sum(0 if c >= 10 else c for c in cards)
            return s % 10

        ph, bh = draw(), draw()
        pt, bt = baccarat_total(ph), baccarat_total(bh)
        if pt > bt:
            winner = 'player'
        elif bt > pt:
            winner = 'banker'
        else:
            winner = 'tie'

        won = side == winner
        mult = {'player': 2.0, 'banker': 1.95, 'tie': 8.0}[side]
        if won:
            payout = int(bet * mult)
            self.win(interaction.user.id, interaction.guild_id, bet, payout)
            net = payout - bet
        else:
            self.lose(interaction.user.id, interaction.guild_id, bet)
            net = -int(bet * 1.5)

        def show(cards):
            return ' '.join(card_str(c) for c in cards)

        labels = {'player': '플레이어', 'banker': '뱅커', 'tie': '타이'}
        e = discord.Embed(title='🃏 바카라', color=discord.Color.gold() if won else discord.Color.red())
        e.add_field(name=f'플레이어 ({pt})', value=show(ph), inline=True)
        e.add_field(name=f'뱅커 ({bt})', value=show(bh), inline=True)
        e.add_field(name='승자', value=labels[winner], inline=False)
        e.add_field(name='내 베팅', value=labels[side], inline=True)
        e.add_field(name='손익', value=f'{"+" if net>=0 else ""}₩{net:,}', inline=True)
        if not won:
            e.set_footer(text='💢 패배 시 베팅액의 1.5배 손실')
        await interaction.response.send_message(embed=e)

    # ── /가위바위보 ───────────────────────────────────────────────────────
    @app_commands.command(name='가위바위보', description='봇과 가위바위보! 이기면 2배, 비기면 반환, 지면 1.5배 손실')
    @app_commands.describe(bet='베팅 금액')
    async def rps(self, interaction: discord.Interaction, bet: int):
        err = self.check_bet(interaction.user.id, interaction.guild_id, bet)
        if err:
            return await interaction.response.send_message(err, ephemeral=True)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        view = RPSView(self, interaction.user.id, interaction.guild_id, bet)
        e = discord.Embed(title='✊✌️✋ 가위바위보', description='무엇을 낼까요?', color=discord.Color.blurple())
        e.add_field(name='베팅', value=f'₩{bet:,}')
        await interaction.response.send_message(embed=e, view=view)

    # ── /경마 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='경마', description='말 4마리 중 1등을 맞추세요! (적중 시 약 3.8배)')
    @app_commands.describe(bet='베팅 금액', horse='응원할 말 번호 (1~4)')
    async def horserace(self, interaction: discord.Interaction, bet: int, horse: int):
        err = self.check_bet(interaction.user.id, interaction.guild_id, bet)
        if err:
            return await interaction.response.send_message(err, ephemeral=True)
        if not 1 <= horse <= 4:
            return await interaction.response.send_message('❌ 말 번호는 1~4 사이여야 합니다.', ephemeral=True)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)

        TRACK = 20
        emojis = ['🐎', '🦄', '🐴', '🏇']
        pos = [0, 0, 0, 0]

        def render(finished=False):
            lines = ''
            for i in range(4):
                track = '─' * (TRACK - pos[i])
                done = '🏁' if pos[i] >= TRACK else ''
                mark = ' 👈' if (i + 1) == horse else ''
                lines += f'{i+1}{emojis[i]}|{"·"*pos[i]}{track}{done}{mark}\n'
            return lines

        e = discord.Embed(title='🏇 경마 출발!', description=f'```\n{render()}\n```', color=discord.Color.green())
        e.set_footer(text=f'{horse}번 말에 ₩{bet:,} 베팅')
        await interaction.response.send_message(embed=e)
        msg = await interaction.original_response()

        winner = None
        while winner is None:
            await asyncio.sleep(1.1)
            for i in range(4):
                pos[i] = min(TRACK, pos[i] + random.randint(0, 3))
            finishers = [i + 1 for i in range(4) if pos[i] >= TRACK]
            if finishers:
                winner = random.choice(finishers)        # 동시 도착 시 무작위
            e.description = f'```\n{render()}\n```'
            try:
                await msg.edit(embed=e)
            except Exception:
                pass

        won = winner == horse
        if won:
            payout = int(bet * 3.8)
            self.win(interaction.user.id, interaction.guild_id, bet, payout)
            net = payout - bet
        else:
            self.lose(interaction.user.id, interaction.guild_id, bet)
            net = -int(bet * 1.5)
        e2 = discord.Embed(
            title=f'🏁 {winner}번 말 우승!',
            color=discord.Color.gold() if won else discord.Color.red()
        )
        e2.description = f'```\n{render(True)}\n```'
        e2.add_field(name='내 선택', value=f'{horse}번', inline=True)
        e2.add_field(name='결과', value='🎉 적중!' if won else '😔 빗나감', inline=True)
        e2.add_field(name='손익', value=f'{"+" if net>=0 else ""}₩{net:,}', inline=False)
        if not won:
            e2.set_footer(text='💢 패배 시 베팅액의 1.5배 손실')
        await interaction.followup.send(embed=e2)


async def setup(bot):
    await bot.add_cog(Gambling2(bot))
