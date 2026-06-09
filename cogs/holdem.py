"""멀티플레이 텍사스 홀덤 포커.

/홀덤 으로 로비를 열고, 다른 유저가 버튼으로 참가하면 방장이 시작합니다.
프리플롭 → 플롭 → 턴 → 리버 → 쇼다운, 폴드/체크/콜/레이즈/올인, 사이드팟까지 지원합니다.
"""
import discord
from discord.ext import commands
from discord import app_commands
import random
import asyncio
from itertools import combinations
from collections import Counter

RANKS = {'2': 2, '3': 3, '4': 4, '5': 5, '6': 6, '7': 7, '8': 8, '9': 9,
         '10': 10, 'J': 11, 'Q': 12, 'K': 13, 'A': 14}
CATEGORY_NAMES = {
    9: '로열 플러시', 8: '스트레이트 플러시', 7: '포카드', 6: '풀하우스',
    5: '플러시', 4: '스트레이트', 3: '트리플', 2: '투페어', 1: '원페어', 0: '하이카드',
}

MIN_PLAYERS, MAX_PLAYERS = 2, 8
TURN_TIMEOUT = 120  # 초


# ════════════════════════════════════════════════════════════════════════════
#  핸드 평가
# ════════════════════════════════════════════════════════════════════════════
def hand_rank_5(cards):
    """5장 카드 -> 비교 가능한 튜플(첫 요소가 등급). 클수록 강함."""
    vals = sorted((RANKS[c[:-1]] for c in cards), reverse=True)
    suits = [c[-1] for c in cards]
    is_flush = len(set(suits)) == 1

    distinct = sorted(set(vals), reverse=True)
    is_straight, straight_high = False, None
    if len(distinct) == 5:
        if distinct[0] - distinct[4] == 4:
            is_straight, straight_high = True, distinct[0]
        elif distinct == [14, 5, 4, 3, 2]:          # A-2-3-4-5 (휠)
            is_straight, straight_high = True, 5

    cnt = Counter(vals)
    by = sorted(cnt.items(), key=lambda x: (x[1], x[0]), reverse=True)
    counts = [c for _, c in by]
    ov = [v for v, _ in by]                          # 빈도순 정렬된 끗수

    if is_straight and is_flush:
        return (9 if straight_high == 14 else 8, straight_high)
    if counts[0] == 4:
        return (7, ov[0], ov[1])
    if counts[0] == 3 and counts[1] == 2:
        return (6, ov[0], ov[1])
    if is_flush:
        return (5, *vals)
    if is_straight:
        return (4, straight_high)
    if counts[0] == 3:
        return (3, ov[0], ov[1], ov[2])
    if counts[0] == 2 and counts[1] == 2:
        return (2, ov[0], ov[1], ov[2])
    if counts[0] == 2:
        return (1, ov[0], ov[1], ov[2], ov[3])
    return (0, *vals)


def best_hand(seven):
    """7장 중 최고 5장 조합의 평가 튜플을 반환."""
    return max(hand_rank_5(list(c)) for c in combinations(seven, 5))


def make_deck():
    suits = ['♠', '♥', '♦', '♣']
    deck = [f'{r}{s}' for s in suits for r in RANKS]
    random.shuffle(deck)
    return deck


# ════════════════════════════════════════════════════════════════════════════
#  플레이어 / 게임 상태
# ════════════════════════════════════════════════════════════════════════════
class Player:
    def __init__(self, uid, name, chips):
        self.uid = uid
        self.name = name
        self.chips = chips          # 현재 스택
        self.hole = []              # 홀 카드 2장
        self.bet = 0                # 이번 라운드 베팅액
        self.committed = 0          # 이번 핸드 총 베팅액(사이드팟용)
        self.folded = False
        self.all_in = False
        self.acted = False          # 이번 라운드 액션 완료 여부


class HoldemGame:
    def __init__(self, bot, channel, guild_id, host, buyin):
        self.bot = bot
        self.channel = channel
        self.gid = guild_id
        self.host = host            # discord.Member
        self.buyin = buyin
        self.bb = max(10, buyin // 50)
        self.sb = max(5, self.bb // 2)

        self.players = []           # list[Player]  (순서 = 좌석)
        self.state = 'lobby'        # lobby/preflop/flop/turn/river/showdown/done
        self.deck = []
        self.community = []
        self.current_bet = 0
        self.min_raise = self.bb
        self.dealer_idx = 0
        self.turn_idx = 0
        self.message = None         # 게임 진행 메시지
        self.view = None
        self.lock = asyncio.Lock()

    # ── 좌석 헬퍼 ──────────────────────────────────────────────────────────
    def find(self, uid):
        return next((p for p in self.players if p.uid == uid), None)

    def current(self):
        return self.players[self.turn_idx]

    def alive(self):
        return [p for p in self.players if not p.folded]

    def actable(self):
        return [p for p in self.players if not p.folded and not p.all_in and p.chips > 0]

    def _next_idx(self, start):
        n = len(self.players)
        i = (start + 1) % n
        for _ in range(n):
            p = self.players[i]
            if not p.folded and not p.all_in and p.chips > 0:
                return i
            i = (i + 1) % n
        return start

    # ── 시작 ───────────────────────────────────────────────────────────────
    def start_hand(self):
        self.deck = make_deck()
        self.community = []
        self.state = 'preflop'
        for p in self.players:
            p.hole = [self.deck.pop(), self.deck.pop()]
            p.bet = p.committed = 0
            p.folded = p.all_in = p.acted = False

        n = len(self.players)
        sb_idx = (self.dealer_idx + 1) % n
        bb_idx = (self.dealer_idx + 2) % n
        self._post(self.players[sb_idx], self.sb)
        self._post(self.players[bb_idx], self.bb)
        self.current_bet = self.bb
        self.min_raise = self.bb
        # 프리플롭 첫 액션 = 빅블라인드 다음
        self.turn_idx = self._next_idx(bb_idx)

    def _post(self, p, amount):
        pay = min(amount, p.chips)
        p.chips -= pay
        p.bet += pay
        p.committed += pay
        if p.chips == 0:
            p.all_in = True

    # ── 액션 처리 ──────────────────────────────────────────────────────────
    def act_fold(self, p):
        p.folded = True
        p.acted = True

    def act_check_call(self, p):
        to_call = self.current_bet - p.bet
        if to_call > 0:
            pay = min(to_call, p.chips)
            p.chips -= pay
            p.bet += pay
            p.committed += pay
            if p.chips == 0:
                p.all_in = True
        p.acted = True

    def act_raise(self, p, raise_to):
        """raise_to: 이번 라운드 누적 베팅 목표액."""
        raise_to = min(raise_to, p.bet + p.chips)      # 올인 상한
        pay = raise_to - p.bet
        p.chips -= pay
        p.bet += pay
        p.committed += pay
        if p.chips == 0:
            p.all_in = True
        if p.bet > self.current_bet:
            self.min_raise = max(self.min_raise, p.bet - self.current_bet)
            self.current_bet = p.bet
            # 레이즈 발생 -> 나머지 재액션 필요
            for o in self.players:
                if o is not p and not o.folded and not o.all_in:
                    o.acted = False
        p.acted = True

    def act_allin(self, p):
        self.act_raise(p, p.bet + p.chips)

    # ── 라운드/스트리트 진행 ───────────────────────────────────────────────
    def round_complete(self):
        contenders = self.actable()
        if not contenders:
            return True
        return all(p.acted and p.bet == self.current_bet for p in contenders)

    def reset_betting(self):
        for p in self.players:
            p.bet = 0
            p.acted = False
        self.current_bet = 0
        self.min_raise = self.bb
        self.turn_idx = self._next_idx(self.dealer_idx)

    def deal_community(self, n):
        for _ in range(n):
            self.community.append(self.deck.pop())

    NEXT_STREET = {'preflop': 'flop', 'flop': 'turn', 'turn': 'river'}
    STREET_CARDS = {'flop': 3, 'turn': 1, 'river': 1}

    def advance_street(self):
        nxt = self.NEXT_STREET.get(self.state)
        if nxt is None:
            self.state = 'showdown'
            return
        self.state = nxt
        self.deal_community(self.STREET_CARDS[nxt])
        self.reset_betting()

    def runout(self):
        """더 베팅할 수 없을 때 남은 커뮤니티 카드를 끝까지 깐다."""
        while len(self.community) < 5:
            self.deal_community(1)
        self.state = 'showdown'

    # ── 사이드팟 분배 ──────────────────────────────────────────────────────
    def settle(self):
        """폴드 안 한 플레이어들에게 사이드팟 단위로 분배. 결과 텍스트 리스트 반환."""
        contrib = {p: p.committed for p in self.players}
        pots = []                                       # (금액, [자격 플레이어])
        while any(v > 0 for v in contrib.values()):
            positive = [p for p, v in contrib.items() if v > 0]
            lvl = min(contrib[p] for p in positive)
            amount = lvl * len(positive)
            eligible = [p for p in positive if not p.folded]
            pots.append((amount, eligible))
            for p in positive:
                contrib[p] -= lvl

        scores = {p: best_hand(p.hole + self.community) for p in self.alive()}
        logs = []
        for amount, eligible in pots:
            if not eligible:
                continue
            best = max(scores[p] for p in eligible)
            winners = [p for p in eligible if scores[p] == best]
            share = amount // len(winners)
            rem = amount - share * len(winners)
            for i, w in enumerate(winners):
                w.chips += share + (1 if i < rem else 0)
            cat = CATEGORY_NAMES[best[0]]
            names = ', '.join(w.name for w in winners)
            logs.append(f'팟 ₩{amount:,} → **{names}** ({cat})')
        return logs


# ════════════════════════════════════════════════════════════════════════════
#  UI — 로비
# ════════════════════════════════════════════════════════════════════════════
class LobbyView(discord.ui.View):
    def __init__(self, cog, game):
        super().__init__(timeout=300)
        self.cog = cog
        self.game = game

    def embed(self):
        g = self.game
        e = discord.Embed(title='🎲 텍사스 홀덤 — 참가자 모집', color=discord.Color.green())
        e.description = (f'방장 {g.host.mention} 이(가) 홀덤 판을 열었습니다!\n'
                         f'**참가하기** 를 눌러 입장하세요.')
        e.add_field(name='💰 바이인', value=f'₩{g.buyin:,}', inline=True)
        e.add_field(name='🎰 블라인드', value=f'SB ₩{g.sb:,} / BB ₩{g.bb:,}', inline=True)
        names = '\n'.join(f'{i+1}. {p.name}' for i, p in enumerate(g.players)) or '아직 없음'
        e.add_field(name=f'👥 참가자 ({len(g.players)}/{MAX_PLAYERS})', value=names, inline=False)
        e.set_footer(text='방장이 "시작하기"를 누르면 게임이 시작됩니다')
        return e

    @discord.ui.button(label='참가하기 ✅', style=discord.ButtonStyle.success)
    async def join(self, interaction: discord.Interaction, _btn):
        g = self.game
        if g.find(interaction.user.id):
            return await interaction.response.send_message('이미 참가 중입니다.', ephemeral=True)
        if len(g.players) >= MAX_PLAYERS:
            return await interaction.response.send_message('정원이 가득 찼습니다.', ephemeral=True)
        u = self.cog.bot.db.get_user(interaction.user.id, g.gid)
        if u is None:
            return await interaction.response.send_message('먼저 `/가입` 을 해주세요.', ephemeral=True)
        if u['balance'] < g.buyin:
            return await interaction.response.send_message(
                f'잔액 부족 (바이인 ₩{g.buyin:,} / 보유 ₩{u["balance"]:,})', ephemeral=True)
        # 바이인 차감(잠금)
        self.cog.bot.db.update_balance(interaction.user.id, g.gid, -g.buyin)
        g.players.append(Player(interaction.user.id, interaction.user.display_name, g.buyin))
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label='나가기 🚪', style=discord.ButtonStyle.secondary)
    async def leave(self, interaction: discord.Interaction, _btn):
        g = self.game
        p = g.find(interaction.user.id)
        if not p:
            return await interaction.response.send_message('참가하지 않았습니다.', ephemeral=True)
        if interaction.user.id == g.host.id:
            return await interaction.response.send_message('방장은 나갈 수 없습니다. "취소"를 사용하세요.', ephemeral=True)
        self.cog.bot.db.update_balance(interaction.user.id, g.gid, p.chips)  # 환급
        g.players.remove(p)
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label='시작하기 ▶️', style=discord.ButtonStyle.primary)
    async def start(self, interaction: discord.Interaction, _btn):
        g = self.game
        if interaction.user.id != g.host.id:
            return await interaction.response.send_message('방장만 시작할 수 있습니다.', ephemeral=True)
        if len(g.players) < MIN_PLAYERS:
            return await interaction.response.send_message(f'최소 {MIN_PLAYERS}명이 필요합니다.', ephemeral=True)
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(view=self)
        self.stop()
        await self.cog.begin_game(g)

    @discord.ui.button(label='취소 ❌', style=discord.ButtonStyle.danger)
    async def cancel(self, interaction: discord.Interaction, _btn):
        g = self.game
        if interaction.user.id != g.host.id:
            return await interaction.response.send_message('방장만 취소할 수 있습니다.', ephemeral=True)
        for p in g.players:                                  # 전원 환급
            self.cog.bot.db.update_balance(p.uid, g.gid, p.chips)
        self.cog.games.pop(g.channel.id, None)
        for item in self.children:
            item.disabled = True
        e = discord.Embed(title='🎲 홀덤 취소됨', description='바이인이 모두 환급되었습니다.', color=discord.Color.red())
        await interaction.response.edit_message(embed=e, view=self)
        self.stop()

    async def on_timeout(self):
        g = self.game
        if g.state == 'lobby':
            for p in g.players:
                self.cog.bot.db.update_balance(p.uid, g.gid, p.chips)
            self.cog.games.pop(g.channel.id, None)


# ════════════════════════════════════════════════════════════════════════════
#  UI — 레이즈 입력 모달
# ════════════════════════════════════════════════════════════════════════════
class RaiseModal(discord.ui.Modal, title='레이즈 금액'):
    def __init__(self, cog, game, player):
        super().__init__()
        self.cog = cog
        self.game = game
        self.player = player
        to_call = game.current_bet - player.bet
        min_to = game.current_bet + game.min_raise
        self.amount = discord.ui.TextInput(
            label=f'얼마로 올릴까요? (콜 ₩{to_call:,})',
            placeholder=f'누적 베팅 목표액 (최소 ₩{min_to:,}, 보유 ₩{player.chips:,})',
        )
        self.add_item(self.amount)

    async def on_submit(self, interaction: discord.Interaction):
        g = self.game
        async with g.lock:
            if g.view is None or g.current().uid != interaction.user.id:
                return await interaction.response.send_message('이미 차례가 지났습니다.', ephemeral=True)
            try:
                raise_to = int(str(self.amount.value).replace(',', '').strip())
            except ValueError:
                return await interaction.response.send_message('숫자를 입력하세요.', ephemeral=True)
            min_to = g.current_bet + g.min_raise
            max_to = self.player.bet + self.player.chips
            if raise_to > max_to:
                return await interaction.response.send_message(f'보유 칩을 초과합니다 (최대 ₩{max_to:,}).', ephemeral=True)
            if raise_to < min_to and raise_to != max_to:
                return await interaction.response.send_message(
                    f'최소 ₩{min_to:,} 이상이어야 합니다 (또는 올인 ₩{max_to:,}).', ephemeral=True)
            g.act_raise(self.player, raise_to)
            await interaction.response.defer()
            await self.cog.advance(g)


# ════════════════════════════════════════════════════════════════════════════
#  UI — 게임 진행
# ════════════════════════════════════════════════════════════════════════════
class GameView(discord.ui.View):
    def __init__(self, cog, game):
        super().__init__(timeout=TURN_TIMEOUT)
        self.cog = cog
        self.game = game
        cur = game.current()
        to_call = game.current_bet - cur.bet
        self.children[1].label = f'체크 ✔' if to_call == 0 else f'콜 ₩{to_call:,} 📞'

    async def _guard(self, interaction):
        g = self.game
        if g.view is not self:
            await interaction.response.send_message('이미 차례가 지났습니다.', ephemeral=True)
            return None
        if interaction.user.id != g.current().uid:
            await interaction.response.send_message('아직 당신의 차례가 아닙니다.', ephemeral=True)
            return None
        return g.current()

    @discord.ui.button(label='내 패 보기 🃏', style=discord.ButtonStyle.secondary, row=0)
    async def peek(self, interaction: discord.Interaction, _btn):
        p = self.game.find(interaction.user.id)
        if not p:
            return await interaction.response.send_message('이 게임의 플레이어가 아닙니다.', ephemeral=True)
        score = best_hand(p.hole + self.game.community) if self.game.community else None
        txt = f'🃏 내 홀 카드: **{p.hole[0]}  {p.hole[1]}**'
        if score:
            txt += f'\n현재 최고 조합: **{CATEGORY_NAMES[score[0]]}**'
        await interaction.response.send_message(txt, ephemeral=True)

    @discord.ui.button(label='체크/콜', style=discord.ButtonStyle.primary, row=1)
    async def check_call(self, interaction: discord.Interaction, _btn):
        async with self.game.lock:
            p = await self._guard(interaction)
            if not p:
                return
            self.game.act_check_call(p)
            await interaction.response.defer()
            await self.cog.advance(self.game)

    @discord.ui.button(label='레이즈 ⬆️', style=discord.ButtonStyle.success, row=1)
    async def raise_btn(self, interaction: discord.Interaction, _btn):
        g = self.game
        if g.view is not self or interaction.user.id != g.current().uid:
            return await interaction.response.send_message('아직 당신의 차례가 아닙니다.', ephemeral=True)
        if g.current().chips <= g.current_bet - g.current().bet:
            return await interaction.response.send_message('레이즈할 칩이 부족합니다. 올인을 사용하세요.', ephemeral=True)
        await interaction.response.send_modal(RaiseModal(self.cog, g, g.current()))

    @discord.ui.button(label='올인 🔥', style=discord.ButtonStyle.danger, row=1)
    async def allin(self, interaction: discord.Interaction, _btn):
        async with self.game.lock:
            p = await self._guard(interaction)
            if not p:
                return
            self.game.act_allin(p)
            await interaction.response.defer()
            await self.cog.advance(self.game)

    @discord.ui.button(label='폴드 🏳️', style=discord.ButtonStyle.secondary, row=1)
    async def fold(self, interaction: discord.Interaction, _btn):
        async with self.game.lock:
            p = await self._guard(interaction)
            if not p:
                return
            self.game.act_fold(p)
            await interaction.response.defer()
            await self.cog.advance(self.game)

    async def on_timeout(self):
        g = self.game
        async with g.lock:
            if g.view is not self:
                return
            p = g.current()
            # 자동: 콜 0이면 체크, 아니면 폴드
            if g.current_bet - p.bet == 0:
                g.act_check_call(p)
            else:
                g.act_fold(p)
            try:
                await g.channel.send(f'⏰ {p.name} 님이 시간 초과로 자동 처리되었습니다.')
            except Exception:
                pass
            await self.cog.advance(g)


# ════════════════════════════════════════════════════════════════════════════
#  Cog
# ════════════════════════════════════════════════════════════════════════════
class Holdem(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.games = {}             # channel_id -> HoldemGame

    @app_commands.command(name='홀덤', description='멀티플레이 텍사스 홀덤 판을 엽니다')
    @app_commands.describe(buyin='바이인 금액 (각 참가자가 가져올 칩, 기본 5000)')
    async def holdem(self, interaction: discord.Interaction, buyin: int = 5000):
        if interaction.channel_id in self.games:
            return await interaction.response.send_message('❌ 이 채널에 이미 진행 중인 홀덤이 있습니다.', ephemeral=True)
        if buyin < 1000:
            return await interaction.response.send_message('❌ 바이인은 최소 ₩1,000 이상이어야 합니다.', ephemeral=True)
        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        if u['balance'] < buyin:
            return await interaction.response.send_message(
                f'❌ 잔액 부족 (바이인 ₩{buyin:,} / 보유 ₩{u["balance"]:,})', ephemeral=True)

        game = HoldemGame(self.bot, interaction.channel, interaction.guild_id, interaction.user, buyin)
        # 방장 자동 참가(바이인 차감)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -buyin)
        game.players.append(Player(interaction.user.id, interaction.user.display_name, buyin))
        self.games[interaction.channel_id] = game

        view = LobbyView(self, game)
        await interaction.response.send_message(embed=view.embed(), view=view)

    # ── 게임 시작 ──────────────────────────────────────────────────────────
    async def begin_game(self, game):
        game.start_hand()
        embed = self.render(game)
        game.view = GameView(self, game)
        game.message = await game.channel.send(embed=embed, view=game.view)

    # ── 한 액션 후 진행 ────────────────────────────────────────────────────
    async def advance(self, game):
        # 1명만 남으면 즉시 종료
        if len(game.alive()) == 1:
            return await self.end_hand(game)

        if game.round_complete():
            # 더 베팅 가능한 사람이 1명 이하면 끝까지 깔고 쇼다운
            if len(game.actable()) <= 1:
                game.runout()
                return await self.showdown(game)
            game.advance_street()
            if game.state == 'showdown':
                return await self.showdown(game)
        else:
            game.turn_idx = game._next_idx(game.turn_idx)

        await self.refresh(game)

    async def refresh(self, game):
        if game.view:
            game.view.stop()
        game.view = GameView(self, game)
        try:
            await game.message.edit(embed=self.render(game), view=game.view)
        except Exception:
            pass

    # ── 쇼다운 ─────────────────────────────────────────────────────────────
    async def showdown(self, game):
        game.state = 'showdown'
        logs = game.settle()
        if game.view:
            game.view.stop()
            game.view = None

        e = discord.Embed(title='🏆 쇼다운 결과', color=discord.Color.gold())
        e.add_field(name='커뮤니티 카드', value=' '.join(game.community), inline=False)
        reveal = ''
        for p in game.alive():
            sc = best_hand(p.hole + game.community)
            reveal += f'**{p.name}**: {p.hole[0]} {p.hole[1]} → {CATEGORY_NAMES[sc[0]]}\n'
        e.add_field(name='패 공개', value=reveal or '없음', inline=False)
        e.add_field(name='분배', value='\n'.join(logs), inline=False)
        try:
            await game.message.edit(embed=self.render(game, final=True), view=None)
        except Exception:
            pass
        await game.channel.send(embed=e)
        await self.end_hand(game, settled=True)

    # ── 핸드 종료 / 정산 ───────────────────────────────────────────────────
    async def end_hand(self, game, settled=False):
        if not settled:
            # 마지막 생존자가 팟 전부 차지
            winner = game.alive()[0]
            pot = sum(p.committed for p in game.players)
            winner.chips += pot
            if game.view:
                game.view.stop()
                game.view = None
            e = discord.Embed(title='🏆 핸드 종료', color=discord.Color.gold())
            e.description = f'모두 폴드하여 **{winner.name}** 님이 팟 ₩{pot:,} 을(를) 차지했습니다!'
            try:
                await game.message.edit(view=None)
            except Exception:
                pass
            await game.channel.send(embed=e)

        # 칩을 balance로 환급(시작 시 바이인 차감했으므로 순손익 정산됨)
        summary = ''
        for p in game.players:
            self.bot.db.update_balance(p.uid, game.gid, p.chips)
            net = p.chips - game.buyin
            summary += f'{p.name}: ₩{p.chips:,} ({"+" if net>=0 else ""}{net:,})\n'
        game.state = 'done'
        self.games.pop(game.channel.id, None)

        e2 = discord.Embed(title='💰 정산 완료', description=summary, color=discord.Color.blurple())
        e2.set_footer(text='다시 하려면 /홀덤 을 입력하세요')
        await game.channel.send(embed=e2)

    # ── 임베드 렌더링 ──────────────────────────────────────────────────────
    def render(self, game, final=False):
        e = discord.Embed(
            title=f'🎲 텍사스 홀덤 — {game.state.upper()}',
            color=discord.Color.dark_green()
        )
        pot = sum(p.committed for p in game.players)
        community = ' '.join(game.community) if game.community else '🂠 🂠 🂠 🂠 🂠'
        e.add_field(name='커뮤니티 카드', value=community, inline=False)
        e.add_field(name='💰 팟', value=f'₩{pot:,}', inline=True)
        e.add_field(name='현재 베팅', value=f'₩{game.current_bet:,}', inline=True)

        lines = ''
        cur_uid = game.current().uid if game.state not in ('showdown', 'done') else None
        for i, p in enumerate(game.players):
            tags = []
            if i == game.dealer_idx:
                tags.append('🔘D')
            if p.folded:
                tags.append('🏳️폴드')
            if p.all_in:
                tags.append('🔥올인')
            marker = '▶️ ' if p.uid == cur_uid else ''
            tag = ' '.join(tags)
            lines += f'{marker}**{p.name}** — 칩 ₩{p.chips:,} | 베팅 ₩{p.bet:,} {tag}\n'
        e.add_field(name='👥 플레이어', value=lines, inline=False)

        if not final and cur_uid is not None:
            cur = game.current()
            to_call = game.current_bet - cur.bet
            hint = '체크 가능' if to_call == 0 else f'콜 ₩{to_call:,}'
            e.set_footer(text=f"▶️ {cur.name} 님 차례 · {hint} · {TURN_TIMEOUT}초 안에 행동하세요")
        return e


async def setup(bot):
    await bot.add_cog(Holdem(bot))
