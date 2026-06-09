import discord
from discord.ext import commands
from discord import app_commands
import random

SLOTS = ['🍒', '🍋', '🍊', '🍇', '💎', '⭐', '🎰']
SLOT_WEIGHTS = [0.30, 0.25, 0.20, 0.12, 0.05, 0.06, 0.02]
SLOT_MULT = {'🍒': 2, '🍋': 3, '🍊': 4, '🍇': 5, '⭐': 10, '💎': 20, '🎰': 50}

RED_NUMS = {1,3,5,7,9,12,14,16,18,19,21,23,25,27,30,32,34,36}


# ────────────────────────────────────────────────────────────────────────────
#  블랙잭 View
# ────────────────────────────────────────────────────────────────────────────
class BlackjackView(discord.ui.View):
    def __init__(self, bot, uid, gid, bet, deck, ph, dh):
        super().__init__(timeout=60)
        self.bot = bot
        self.uid, self.gid = uid, gid
        self.bet = bet
        self.deck, self.ph, self.dh = deck, ph, dh
        self.done = False

    @staticmethod
    def cv(card):
        r = card[:-1]
        if r in ('J', 'Q', 'K'): return 10
        if r == 'A': return 11
        return int(r)

    def hv(self, hand):
        v = sum(self.cv(c) for c in hand)
        aces = sum(1 for c in hand if c[:-1] == 'A')
        while v > 21 and aces:
            v -= 10; aces -= 1
        return v

    def fmt(self, hand, hide=False):
        if hide and len(hand) > 1:
            return f'{hand[0]} 🂠'
        return ' '.join(hand)

    def embed(self, result_txt=None):
        pv = self.hv(self.ph)
        dv = self.hv(self.dh)
        e = discord.Embed(title='🃏 블랙잭', color=discord.Color.dark_green())
        e.add_field(name=f'딜러 ({dv})', value=self.fmt(self.dh, not self.done), inline=False)
        e.add_field(name=f'플레이어 ({pv})', value=self.fmt(self.ph), inline=False)
        e.add_field(name='베팅', value=f'₩{self.bet:,}', inline=True)
        if result_txt:
            e.add_field(name='결과', value=result_txt, inline=False)
        return e

    async def finish(self, interaction, txt, payout):
        self.done = True
        self.bot.db.update_balance(self.uid, self.gid, payout)
        if payout == 0:                                   # 완전 패배 -> 1.5배 페널티
            self.bot.db.loss_penalty(self.uid, self.gid, self.bet)
        if payout != self.bet:                            # 무승부(push) 제외하고 통계 기록
            self.bot.db.record_gamble(self.uid, self.gid, self.bet, payout > self.bet, payout)
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(embed=self.embed(txt), view=self)
        self.stop()

    async def dealer_turn(self, interaction):
        while self.hv(self.dh) < 17:
            self.dh.append(self.deck.pop())
        pv, dv = self.hv(self.ph), self.hv(self.dh)
        if dv > 21:
            await self.finish(interaction, f'🎉 딜러 버스트! **+₩{self.bet:,}** 획득!', self.bet * 2)
        elif pv > dv:
            await self.finish(interaction, f'🏆 승리! **+₩{self.bet:,}** 획득!', self.bet * 2)
        elif pv < dv:
            await self.finish(interaction, f'😔 패배. **-₩{int(self.bet*1.5):,}** (1.5배)', 0)
        else:
            await self.finish(interaction, '🤝 무승부. 베팅금 반환.', self.bet)

    @discord.ui.button(label='히트 👊', style=discord.ButtonStyle.primary)
    async def hit(self, interaction: discord.Interaction, _btn):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('❌ 당신의 게임이 아닙니다.', ephemeral=True)
        self.ph.append(self.deck.pop())
        pv = self.hv(self.ph)
        if pv > 21:
            await self.finish(interaction, f'💥 버스트! **-₩{int(self.bet*1.5):,}** (1.5배)', 0)
        elif pv == 21:
            await self.dealer_turn(interaction)
        else:
            await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label='스탠드 ✋', style=discord.ButtonStyle.secondary)
    async def stand(self, interaction: discord.Interaction, _btn):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('❌ 당신의 게임이 아닙니다.', ephemeral=True)
        await self.dealer_turn(interaction)

    @discord.ui.button(label='더블다운 💰', style=discord.ButtonStyle.success)
    async def double_down(self, interaction: discord.Interaction, _btn):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('❌ 당신의 게임이 아닙니다.', ephemeral=True)
        if len(self.ph) != 2:
            return await interaction.response.send_message('❌ 처음 2장에서만 가능합니다.', ephemeral=True)
        u = self.bot.db.get_user(self.uid, self.gid)
        if u['balance'] < self.bet:
            return await interaction.response.send_message('❌ 잔액 부족.', ephemeral=True)
        self.bot.db.update_balance(self.uid, self.gid, -self.bet)
        self.bet *= 2
        self.ph.append(self.deck.pop())
        if self.hv(self.ph) > 21:
            await self.finish(interaction, f'💥 버스트! **-₩{int(self.bet*1.5):,}** (1.5배)', 0)
        else:
            await self.dealer_turn(interaction)


# ────────────────────────────────────────────────────────────────────────────
#  주사위 높낮이 View
# ────────────────────────────────────────────────────────────────────────────
class DiceView(discord.ui.View):
    def __init__(self, bot, uid, gid, bet, rolled):
        super().__init__(timeout=30)
        self.bot = bot
        self.uid, self.gid, self.bet, self.rolled = uid, gid, bet, rolled

    async def resolve(self, interaction, choice):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('❌ 당신의 게임이 아닙니다.', ephemeral=True)
        won = (choice == 'high' and self.rolled >= 4) or (choice == 'low' and self.rolled <= 3)
        for item in self.children:
            item.disabled = True
        if won:
            self.bot.db.update_balance(self.uid, self.gid, self.bet * 2)
            net = self.bet
        else:
            penalty = self.bot.db.loss_penalty(self.uid, self.gid, self.bet)
            net = -(self.bet + penalty)
        self.bot.db.record_gamble(self.uid, self.gid, self.bet, won, self.bet * 2 if won else 0)
        dice_emojis = ['⚀','⚁','⚂','⚃','⚄','⚅']
        e = discord.Embed(title='🎲 주사위 — 높낮이', color=discord.Color.green() if won else discord.Color.red())
        e.add_field(name='결과', value=f'{dice_emojis[self.rolled-1]} **{self.rolled}**')
        e.add_field(name='선택', value='높음(4~6)' if choice=='high' else '낮음(1~3)')
        e.add_field(name='판정', value='🎉 당첨!' if won else '😔 꽝!')
        e.add_field(name='손익', value=f'{"+" if net>=0 else ""}₩{net:,}', inline=False)
        if not won:
            e.set_footer(text='💢 패배 시 베팅액의 1.5배 손실')
        await interaction.response.edit_message(embed=e, view=self)
        self.stop()

    @discord.ui.button(label='높음 (4~6) ⬆️', style=discord.ButtonStyle.danger)
    async def high(self, interaction, _btn): await self.resolve(interaction, 'high')

    @discord.ui.button(label='낮음 (1~3) ⬇️', style=discord.ButtonStyle.primary)
    async def low(self, interaction, _btn): await self.resolve(interaction, 'low')


# ────────────────────────────────────────────────────────────────────────────
#  포커 핸드 (5장 드로우, 하우스 대전)
# ────────────────────────────────────────────────────────────────────────────
HAND_RANKS = [
    'Royal Flush', 'Straight Flush', 'Four of a Kind',
    'Full House', 'Flush', 'Straight', 'Three of a Kind',
    'Two Pair', 'One Pair', 'High Card'
]
HAND_PAYOUTS = [250, 50, 25, 9, 6, 4, 3, 2, 1, 0]  # multipliers (x bet)


def rank_index(hand):
    suits = [c[-1] for c in hand]
    ranks = sorted([{'A':14,'K':13,'Q':12,'J':11}.get(c[:-1], int(c[:-1])) for c in hand], reverse=True)
    flush = len(set(suits)) == 1
    straight = (max(ranks) - min(ranks) == 4 and len(set(ranks)) == 5) or ranks == [14,5,4,3,2]
    counts = sorted([ranks.count(r) for r in set(ranks)], reverse=True)
    if flush and straight and max(ranks) == 14: return 0   # royal flush
    if flush and straight:                       return 1   # straight flush
    if counts[0] == 4:                           return 2   # four of a kind
    if counts[:2] == [3,2]:                      return 3   # full house
    if flush:                                    return 4   # flush
    if straight:                                 return 5   # straight
    if counts[0] == 3:                           return 6   # three of a kind
    if counts[:2] == [2,2]:                      return 7   # two pair
    if counts[0] == 2:                           return 8   # one pair
    return 9                                               # high card


class PokerView(discord.ui.View):
    def __init__(self, bot, uid, gid, bet, deck, hand):
        super().__init__(timeout=60)
        self.bot = bot
        self.uid, self.gid, self.bet = uid, gid, bet
        self.deck, self.hand = deck, hand
        self.kept = [False] * 5
        self._add_card_buttons()
        self.drawn = False

    def _add_card_buttons(self):
        for i in range(5):
            btn = discord.ui.Button(label=f'카드{i+1} 버리기', style=discord.ButtonStyle.secondary, row=0, custom_id=f'card_{i}')
            btn.callback = self._make_toggle(i)
            self.add_item(btn)
        draw_btn = discord.ui.Button(label='🎴 교체 & 결과 확인', style=discord.ButtonStyle.success, row=1)
        draw_btn.callback = self.draw_callback
        self.add_item(draw_btn)

    def _make_toggle(self, idx):
        async def toggle(interaction: discord.Interaction):
            if interaction.user.id != self.uid:
                return await interaction.response.send_message('❌ 당신의 게임이 아닙니다.', ephemeral=True)
            self.kept[idx] = not self.kept[idx]
            for item in self.children:
                if hasattr(item, 'custom_id') and item.custom_id == f'card_{idx}':
                    item.label = f'카드{idx+1} {"유지✅" if self.kept[idx] else "버리기"}'
                    item.style = discord.ButtonStyle.primary if self.kept[idx] else discord.ButtonStyle.secondary
            await interaction.response.edit_message(embed=self.hand_embed(), view=self)
        return toggle

    def hand_embed(self, result=None):
        e = discord.Embed(title='🃏 포커 (5장 드로우)', color=discord.Color.dark_blue())
        e.add_field(name='내 패', value=' '.join(self.hand), inline=False)
        status = ['✅유지' if k else '🗑버릴 것' for k in self.kept]
        e.add_field(name='상태', value=' '.join(status), inline=False)
        e.add_field(name='베팅', value=f'₩{self.bet:,}', inline=True)
        if result:
            e.add_field(name='결과', value=result, inline=False)
        return e

    async def draw_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message('❌ 당신의 게임이 아닙니다.', ephemeral=True)
        if self.drawn:
            return
        self.drawn = True
        for i in range(5):
            if not self.kept[i]:
                self.hand[i] = self.deck.pop()
        for item in self.children:
            item.disabled = True
        ri = rank_index(self.hand)
        hand_name = HAND_RANKS[ri]
        mult = HAND_PAYOUTS[ri]
        payout = self.bet * mult
        penalty = 0
        if payout > 0:
            self.bot.db.update_balance(self.uid, self.gid, payout)
        else:
            penalty = self.bot.db.loss_penalty(self.uid, self.gid, self.bet)
        self.bot.db.record_gamble(self.uid, self.gid, self.bet, payout > self.bet, payout)
        net = payout - self.bet - penalty
        result = (
            f'**{hand_name}**\n'
            f'배율: {mult}x | 획득: ₩{payout:,}\n'
            f'손익: {"+" if net>=0 else ""}₩{net:,}'
            + ('\n💢 패배 — 베팅액의 1.5배 손실' if penalty else '')
        )
        await interaction.response.edit_message(embed=self.hand_embed(result), view=self)
        self.stop()


# ────────────────────────────────────────────────────────────────────────────
#  Cog
# ────────────────────────────────────────────────────────────────────────────
class Gambling(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _check(self, uid, gid, bet):
        if bet < 100:
            return '❌ 최소 베팅액은 ₩100입니다.'
        u = self.bot.db.get_user(uid, gid)
        if u['balance'] < bet:
            return '❌ 잔액이 부족합니다.'
        return None

    def _luck(self, uid, gid):
        inv = self.bot.db.get_inv(uid, gid)
        return 0.05 if 'lucky_charm' in inv else 0.0

    def _make_deck(self):
        suits = ['♠','♥','♦','♣']
        ranks = ['A','2','3','4','5','6','7','8','9','10','J','Q','K']
        deck = [f'{r}{s}' for s in suits for r in ranks]
        random.shuffle(deck)
        return deck

    # ── /슬롯 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='슬롯', description='슬롯머신을 돌립니다')
    @app_commands.describe(bet='베팅 금액')
    async def slots(self, interaction: discord.Interaction, bet: int):
        err = self._check(interaction.user.id, interaction.guild_id, bet)
        if err: return await interaction.response.send_message(err, ephemeral=True)

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        luck = self._luck(interaction.user.id, interaction.guild_id)
        weights = [w * (1 - luck) + (luck / len(SLOTS)) for w in SLOT_WEIGHTS]
        result = random.choices(SLOTS, weights=weights, k=3)

        if result[0] == result[1] == result[2]:
            mult = SLOT_MULT[result[0]]
            payout = bet * mult
            txt = f'🎊 **대박! {result[0]} x3 → {mult}배!**'
            color = discord.Color.gold()
        elif result[0] == result[1] or result[1] == result[2] or result[0] == result[2]:
            payout = int(bet * 1.5)
            txt = '✨ **2개 일치 → 1.5배!**'
            color = discord.Color.green()
        elif '💎' in result:
            payout = int(bet * 1.2)
            txt = '💎 **다이아몬드 등장 → 1.2배!**'
            color = discord.Color.blue()
        else:
            payout = 0
            txt = '😔 **꽝! 다음 기회에...**'
            color = discord.Color.red()

        penalty = 0
        if payout > 0:
            self.bot.db.update_balance(interaction.user.id, interaction.guild_id, payout)
        else:
            penalty = self.bot.db.loss_penalty(interaction.user.id, interaction.guild_id, bet)
        self.bot.db.record_gamble(interaction.user.id, interaction.guild_id, bet, payout > 0, payout)

        net = payout - bet - penalty
        e = discord.Embed(title='🎰 슬롯머신', color=color)
        e.add_field(name='결과', value=f'❮ {" ┃ ".join(result)} ❯', inline=False)
        e.add_field(name='판정', value=txt, inline=False)
        e.add_field(name='베팅', value=f'₩{bet:,}', inline=True)
        e.add_field(name='획득', value=f'₩{payout:,}', inline=True)
        e.add_field(name='손익', value=f'{"+" if net>=0 else ""}₩{net:,}', inline=True)
        if penalty:
            e.set_footer(text='💢 패배 시 베팅액의 1.5배 손실')
        await interaction.response.send_message(embed=e)

    # ── /동전 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='동전', description='동전 앞/뒷면을 맞춥니다 (2배)')
    @app_commands.describe(bet='베팅 금액', choice='앞면 또는 뒷면')
    @app_commands.choices(choice=[
        app_commands.Choice(name='앞면 🌕', value='앞면'),
        app_commands.Choice(name='뒷면 🌑', value='뒷면'),
    ])
    async def coinflip(self, interaction: discord.Interaction, bet: int, choice: str):
        err = self._check(interaction.user.id, interaction.guild_id, bet)
        if err: return await interaction.response.send_message(err, ephemeral=True)

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        luck = self._luck(interaction.user.id, interaction.guild_id)
        result = '앞면' if random.random() < 0.5 + luck else '뒷면'
        won = result == choice

        if won:
            self.bot.db.update_balance(interaction.user.id, interaction.guild_id, bet * 2)
            net = bet
        else:
            penalty = self.bot.db.loss_penalty(interaction.user.id, interaction.guild_id, bet)
            net = -(bet + penalty)
        self.bot.db.record_gamble(interaction.user.id, interaction.guild_id, bet, won, bet * 2 if won else 0)

        e = discord.Embed(title='🪙 동전 던지기', color=discord.Color.green() if won else discord.Color.red())
        e.add_field(name='결과', value=f'{"🌕" if result=="앞면" else "🌑"} {result}')
        e.add_field(name='선택', value=choice)
        e.add_field(name='판정', value='🎉 당첨!' if won else '😔 꽝!')
        e.add_field(name='손익', value=f'{"+" if net>=0 else ""}₩{net:,}', inline=False)
        if not won:
            e.set_footer(text='💢 패배 시 베팅액의 1.5배 손실')
        await interaction.response.send_message(embed=e)

    # ── /주사위 ───────────────────────────────────────────────────────────
    @app_commands.command(name='주사위', description='주사위 던지기 — 번호 지정 시 6배, 생략 시 높낮이 배팅')
    @app_commands.describe(bet='베팅 금액', number='맞출 숫자 1~6 (생략 시 높낮이 선택)')
    async def dice(self, interaction: discord.Interaction, bet: int, number: int = None):
        err = self._check(interaction.user.id, interaction.guild_id, bet)
        if err: return await interaction.response.send_message(err, ephemeral=True)
        if number is not None and not 1 <= number <= 6:
            return await interaction.response.send_message('❌ 1~6 사이 숫자를 입력하세요.', ephemeral=True)

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        rolled = random.randint(1, 6)
        dice_emojis = ['⚀','⚁','⚂','⚃','⚄','⚅']

        if number is not None:
            won = rolled == number
            if won:
                self.bot.db.update_balance(interaction.user.id, interaction.guild_id, bet * 6)
                net = bet * 5
            else:
                penalty = self.bot.db.loss_penalty(interaction.user.id, interaction.guild_id, bet)
                net = -(bet + penalty)
            self.bot.db.record_gamble(interaction.user.id, interaction.guild_id, bet, won, bet * 6 if won else 0)
            e = discord.Embed(title='🎲 주사위', color=discord.Color.gold() if won else discord.Color.red())
            e.add_field(name='결과', value=f'{dice_emojis[rolled-1]} **{rolled}**')
            e.add_field(name='예측', value=str(number))
            e.add_field(name='판정', value='🎉 정확! 6배!' if won else '😔 꽝!')
            e.add_field(name='손익', value=f'{"+" if net>=0 else ""}₩{net:,}', inline=False)
            if not won:
                e.set_footer(text='💢 패배 시 베팅액의 1.5배 손실')
            await interaction.response.send_message(embed=e)
        else:
            e = discord.Embed(title='🎲 주사위 던짐!', color=discord.Color.purple())
            e.add_field(name='나온 눈', value=f'{dice_emojis[rolled-1]} **{rolled}**', inline=False)
            e.description = '**높음(4~6)** 또는 **낮음(1~3)** 을 선택하세요!'
            view = DiceView(self.bot, interaction.user.id, interaction.guild_id, bet, rolled)
            await interaction.response.send_message(embed=e, view=view)

    # ── /블랙잭 ───────────────────────────────────────────────────────────
    @app_commands.command(name='블랙잭', description='딜러와 블랙잭 대결!')
    @app_commands.describe(bet='베팅 금액')
    async def blackjack(self, interaction: discord.Interaction, bet: int):
        err = self._check(interaction.user.id, interaction.guild_id, bet)
        if err: return await interaction.response.send_message(err, ephemeral=True)

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        deck = self._make_deck()
        ph = [deck.pop(), deck.pop()]
        dh = [deck.pop(), deck.pop()]
        view = BlackjackView(self.bot, interaction.user.id, interaction.guild_id, bet, deck, ph, dh)

        pv = view.hv(ph); dv = view.hv(dh)
        if pv == 21:
            view.done = True
            for item in view.children: item.disabled = True
            if dv == 21:
                self.bot.db.update_balance(interaction.user.id, interaction.guild_id, bet)
                return await interaction.response.send_message(embed=view.embed('🤝 둘 다 블랙잭! 무승부.'), view=view)
            payout = int(bet * 2.5)
            self.bot.db.update_balance(interaction.user.id, interaction.guild_id, payout)
            self.bot.db.record_gamble(interaction.user.id, interaction.guild_id, bet, True, payout)
            return await interaction.response.send_message(embed=view.embed(f'🃏 블랙잭! **+₩{payout-bet:,}** 획득!'), view=view)

        await interaction.response.send_message(embed=view.embed(), view=view)

    # ── /룰렛 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='룰렛', description='룰렛 베팅!')
    @app_commands.describe(bet='베팅 금액', bet_type='베팅 종류')
    @app_commands.choices(bet_type=[
        app_commands.Choice(name='빨강 (2배)',   value='red'),
        app_commands.Choice(name='검정 (2배)',   value='black'),
        app_commands.Choice(name='초록/0 (36배)', value='green'),
        app_commands.Choice(name='홀수 (2배)',   value='odd'),
        app_commands.Choice(name='짝수 (2배)',   value='even'),
        app_commands.Choice(name='1~18 (2배)',   value='low'),
        app_commands.Choice(name='19~36 (2배)',  value='high'),
    ])
    async def roulette(self, interaction: discord.Interaction, bet: int, bet_type: str):
        err = self._check(interaction.user.id, interaction.guild_id, bet)
        if err: return await interaction.response.send_message(err, ephemeral=True)

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        num = random.randint(0, 36)
        color_emoji = '🟢' if num == 0 else ('🔴' if num in RED_NUMS else '⚫')

        won = False; mult = 2
        if bet_type == 'red'   and num in RED_NUMS:              won = True
        elif bet_type == 'black' and num != 0 and num not in RED_NUMS: won = True
        elif bet_type == 'green' and num == 0:                   won = True; mult = 36
        elif bet_type == 'odd'   and num != 0 and num % 2 == 1:  won = True
        elif bet_type == 'even'  and num != 0 and num % 2 == 0:  won = True
        elif bet_type == 'low'   and 1 <= num <= 18:              won = True
        elif bet_type == 'high'  and 19 <= num <= 36:             won = True

        payout = bet * mult if won else 0
        penalty = 0
        if won:
            self.bot.db.update_balance(interaction.user.id, interaction.guild_id, payout)
        else:
            penalty = self.bot.db.loss_penalty(interaction.user.id, interaction.guild_id, bet)
        self.bot.db.record_gamble(interaction.user.id, interaction.guild_id, bet, won, payout)

        labels = {'red':'빨강','black':'검정','green':'초록/0','odd':'홀수','even':'짝수','low':'1~18','high':'19~36'}
        net = payout - bet - penalty
        e = discord.Embed(title='🎡 룰렛', color=discord.Color.green() if won else discord.Color.red())
        e.add_field(name='결과', value=f'{color_emoji} **{num}**', inline=False)
        e.add_field(name='베팅',   value=f'{labels[bet_type]} | ₩{bet:,}', inline=True)
        e.add_field(name='판정',   value='🎉 당첨!' if won else '😔 꽝!',   inline=True)
        e.add_field(name='손익',   value=f'{"+" if net>=0 else ""}₩{net:,}', inline=False)
        if not won:
            e.set_footer(text='💢 패배 시 베팅액의 1.5배 손실')
        await interaction.response.send_message(embed=e)

    # ── /포커 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='포커', description='5장 드로우 포커 — 유지할 카드를 선택하세요!')
    @app_commands.describe(bet='베팅 금액')
    async def poker(self, interaction: discord.Interaction, bet: int):
        err = self._check(interaction.user.id, interaction.guild_id, bet)
        if err: return await interaction.response.send_message(err, ephemeral=True)

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -bet)
        deck = self._make_deck()
        hand = [deck.pop() for _ in range(5)]
        view = PokerView(self.bot, interaction.user.id, interaction.guild_id, bet, deck, hand)

        e = discord.Embed(title='🃏 포커 (5장 드로우)', color=discord.Color.dark_blue())
        e.add_field(name='내 패', value=' '.join(hand), inline=False)
        e.add_field(name='상태', value='🗑버릴 것 ' * 5, inline=False)
        e.add_field(name='베팅', value=f'₩{bet:,}')
        e.set_footer(text='유지할 카드를 선택 후 "교체 & 결과 확인" 클릭')
        await interaction.response.send_message(embed=e, view=view)


async def setup(bot):
    await bot.add_cog(Gambling(bot))
