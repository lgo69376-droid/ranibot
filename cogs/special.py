import discord
from discord.ext import commands
from discord import app_commands
from discord.ext import tasks
import random
from datetime import datetime


class Special(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.tick_stocks.start()

    def cog_unload(self):
        self.tick_stocks.cancel()

    # ── 주가 자동 변동 (5분) ──────────────────────────────────────────────
    @tasks.loop(minutes=5)
    async def tick_stocks(self):
        for stock in self.bot.db.get_stocks():
            pct = random.uniform(-0.12, 0.12)
            new_price = max(1.0, round(stock['price'] * (1 + pct), 2))
            self.bot.db.update_stock_price(stock['symbol'], new_price, round(pct * 100, 2))

    # ════════════════════════════════════════════════════════════════════════
    #  감옥 시스템
    # ════════════════════════════════════════════════════════════════════════

    @app_commands.command(name='감옥', description='본인 또는 타인의 감옥 상태를 확인합니다')
    @app_commands.describe(member='확인할 유저 (생략 시 본인)')
    async def prison_status(self, interaction: discord.Interaction, member: discord.Member = None):
        target = member or interaction.user
        if not self.bot.db.is_registered(target.id, interaction.guild_id):
            return await interaction.response.send_message(
                f'❌ {target.display_name}님은 아직 가입하지 않았습니다.', ephemeral=True
            )
        left = self.bot.db.in_prison(target.id, interaction.guild_id)
        if left:
            e = discord.Embed(title='⛓️ 수감 중', color=discord.Color.red())
            e.description = f'{target.display_name} 은(는) 감옥에 있습니다.'
            e.add_field(name='남은 시간', value=left)
            e.set_footer(text='/보석 또는 /탈옥 명령어를 사용하세요')
        else:
            e = discord.Embed(title='🔓 자유로운 상태', color=discord.Color.green())
            e.description = f'{target.display_name} 은(는) 감옥에 없습니다.'
        await interaction.response.send_message(embed=e)

    @app_commands.command(name='보석', description='보석금을 내고 감옥에서 조기 석방됩니다')
    async def bail(self, interaction: discord.Interaction):
        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        now = datetime.now().timestamp()
        if u['prison_until'] <= now:
            return await interaction.response.send_message('❌ 감옥에 있지 않습니다.', ephemeral=True)

        remaining = u['prison_until'] - now
        cost = int(remaining * 10)   # 초당 ₩10
        if u['balance'] < cost:
            return await interaction.response.send_message(
                f'❌ 보석금 부족. (필요 ₩{cost:,} / 보유 ₩{u["balance"]:,})', ephemeral=True
            )

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -cost)
        self.bot.db.set_prison(interaction.user.id, interaction.guild_id, 0)

        e = discord.Embed(title='🔓 보석 완료!', color=discord.Color.green())
        e.description = '감옥에서 석방되었습니다!'
        e.add_field(name='보석금', value=f'₩{cost:,}')
        await interaction.response.send_message(embed=e)

    @app_commands.command(name='탈옥', description='탈옥을 시도합니다! 실패 시 수감 시간이 늘어납니다')
    async def escape(self, interaction: discord.Interaction):
        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        if u['prison_until'] <= datetime.now().timestamp():
            return await interaction.response.send_message('❌ 감옥에 있지 않습니다.', ephemeral=True)

        inv = self.bot.db.get_inv(interaction.user.id, interaction.guild_id)
        chance = 0.35
        if 'lockpick' in inv:
            chance = min(chance * 1.5, 0.70)
            self.bot.db.remove_item(interaction.user.id, interaction.guild_id, 'lockpick')

        if random.random() < chance:
            self.bot.db.set_prison(interaction.user.id, interaction.guild_id, 0)
            e = discord.Embed(title='🏃 탈옥 성공!', color=discord.Color.green())
            e.description = '담장을 넘어 탈출했습니다!'
        else:
            extra = random.randint(300, 900)
            self.bot.db.set_prison(
                interaction.user.id, interaction.guild_id,
                u['prison_until'] + extra
            )
            e = discord.Embed(title='😰 탈옥 실패!', color=discord.Color.red())
            e.description = f'경비원에게 잡혔습니다! **{extra//60}분** 추가 수감.'
        await interaction.response.send_message(embed=e)

    # ════════════════════════════════════════════════════════════════════════
    #  대출 시스템
    # ════════════════════════════════════════════════════════════════════════

    @app_commands.command(name='대출', description='은행에서 돈을 대출받습니다')
    @app_commands.describe(amount='대출할 금액')
    async def loan(self, interaction: discord.Interaction, amount: int):
        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        if u['loan'] > 0:
            return await interaction.response.send_message(
                f'❌ 이미 대출 중입니다. 먼저 ₩{u["loan"]:,}을 상환하세요.', ephemeral=True
            )
        max_loan = max(5000, u['level'] * 2000)
        if amount > max_loan:
            return await interaction.response.send_message(
                f'❌ 최대 대출 가능액: ₩{max_loan:,} (레벨 {u["level"]})', ephemeral=True
            )
        if amount < 1000:
            return await interaction.response.send_message('❌ 최소 대출액은 ₩1,000입니다.', ephemeral=True)

        rate = max(0.05, 0.15 - u['level'] * 0.005)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, amount)
        self.bot.db.set_loan(interaction.user.id, interaction.guild_id, amount, rate)

        e = discord.Embed(title='🏦 대출 승인!', color=discord.Color.green())
        e.add_field(name='대출금',  value=f'₩{amount:,}')
        e.add_field(name='이자율',  value=f'{rate*100:.1f}%')
        e.add_field(name='상환 총액', value=f'₩{int(amount*(1+rate)):,}', inline=False)
        e.set_footer(text='/상환 명령어로 갚으세요')
        await interaction.response.send_message(embed=e)

    @app_commands.command(name='상환', description='대출금 + 이자를 전액 상환합니다')
    async def repay(self, interaction: discord.Interaction):
        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        if u['loan'] <= 0:
            return await interaction.response.send_message('❌ 대출이 없습니다.', ephemeral=True)

        total = int(u['loan'] * (1 + u['loan_rate']))
        if u['balance'] < total:
            return await interaction.response.send_message(
                f'❌ 잔액 부족. (상환 총액 ₩{total:,} / 보유 ₩{u["balance"]:,})', ephemeral=True
            )

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -total)
        self.bot.db.set_loan(interaction.user.id, interaction.guild_id, 0, 0)

        e = discord.Embed(title='✅ 상환 완료!', color=discord.Color.green())
        e.add_field(name='상환 총액', value=f'₩{total:,}')
        e.add_field(name='이자',      value=f'₩{total - u["loan"]:,}')
        await interaction.response.send_message(embed=e)

    # ════════════════════════════════════════════════════════════════════════
    #  주식 시스템
    # ════════════════════════════════════════════════════════════════════════

    @app_commands.command(name='주식', description='실시간 주식 시장을 확인합니다')
    async def stock_market(self, interaction: discord.Interaction):
        stocks = self.bot.db.get_stocks()
        e = discord.Embed(title='📈 주식 시장', color=discord.Color.blue())
        e.set_footer(text='5분마다 가격 자동 변동')
        for s in stocks:
            arrow = '📈' if s['change'] >= 0 else '📉'
            e.add_field(
                name=f'{arrow} {s["symbol"]} — {s["name"]}',
                value=f'₩{s["price"]:,.2f}  ({s["change"]:+.1f}%)',
                inline=True
            )
        await interaction.response.send_message(embed=e)

    @app_commands.command(name='주식구매', description='주식을 매수합니다')
    @app_commands.describe(symbol='종목 심볼 (예: COIN)', amount='매수 수량')
    async def buy_stock(self, interaction: discord.Interaction, symbol: str, amount: int):
        if amount < 1:
            return await interaction.response.send_message('❌ 수량은 1 이상이어야 합니다.', ephemeral=True)

        stock = self.bot.db.get_stock(symbol)
        if not stock:
            return await interaction.response.send_message(
                f'❌ 존재하지 않는 종목입니다. /주식 에서 심볼을 확인하세요.', ephemeral=True
            )

        total = int(stock['price'] * amount)
        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        if u['balance'] < total:
            return await interaction.response.send_message(
                f'❌ 잔액 부족. (필요 ₩{total:,} / 보유 ₩{u["balance"]:,})', ephemeral=True
            )

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -total)
        self.bot.db.buy_stock(interaction.user.id, symbol.upper(), amount, stock['price'])

        e = discord.Embed(title='📊 매수 완료!', color=discord.Color.green())
        e.add_field(name='종목',  value=f'{stock["name"]} ({symbol.upper()})')
        e.add_field(name='수량',  value=f'{amount}주')
        e.add_field(name='단가',  value=f'₩{stock["price"]:,.2f}')
        e.add_field(name='총 비용', value=f'₩{total:,}', inline=False)
        await interaction.response.send_message(embed=e)

    @app_commands.command(name='주식판매', description='주식을 매도합니다')
    @app_commands.describe(symbol='종목 심볼', amount='매도 수량')
    async def sell_stock(self, interaction: discord.Interaction, symbol: str, amount: int):
        if amount < 1:
            return await interaction.response.send_message('❌ 수량은 1 이상이어야 합니다.', ephemeral=True)

        stock = self.bot.db.get_stock(symbol)
        if not stock:
            return await interaction.response.send_message('❌ 존재하지 않는 종목입니다.', ephemeral=True)

        c = self.bot.db.conn.cursor()
        c.execute('SELECT * FROM user_stocks WHERE user_id=? AND symbol=?',
                  (interaction.user.id, symbol.upper()))
        row = c.fetchone()
        if not row or dict(row)['amount'] < amount:
            return await interaction.response.send_message('❌ 보유 주식이 부족합니다.', ephemeral=True)

        holding = dict(row)
        sell_total = int(stock['price'] * amount)
        profit = sell_total - int(holding['avg_price'] * amount)

        self.bot.db.sell_stock(interaction.user.id, symbol.upper(), amount)
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, sell_total)

        e = discord.Embed(
            title='📊 매도 완료!',
            color=discord.Color.green() if profit >= 0 else discord.Color.red()
        )
        e.add_field(name='종목',  value=f'{stock["name"]} ({symbol.upper()})')
        e.add_field(name='수량',  value=f'{amount}주')
        e.add_field(name='단가',  value=f'₩{stock["price"]:,.2f}')
        e.add_field(name='총 획득', value=f'₩{sell_total:,}')
        e.add_field(name='손익',   value=f'{"+" if profit>=0 else ""}₩{profit:,}', inline=False)
        await interaction.response.send_message(embed=e)

    @app_commands.command(name='포트폴리오', description='내 주식 보유 현황을 확인합니다')
    async def portfolio(self, interaction: discord.Interaction):
        holdings = self.bot.db.get_user_stocks(interaction.user.id)
        if not holdings:
            return await interaction.response.send_message('📊 보유 주식이 없습니다.', ephemeral=True)

        e = discord.Embed(title='📊 내 포트폴리오', color=discord.Color.blue())
        total_val = total_cost = 0.0
        for h in holdings:
            stock = self.bot.db.get_stock(h['symbol'])
            if not stock:
                continue
            cur_val = stock['price'] * h['amount']
            cost    = h['avg_price'] * h['amount']
            profit  = cur_val - cost
            total_val  += cur_val
            total_cost += cost
            e.add_field(
                name=f'{stock["name"]} ({h["symbol"]})',
                value=(
                    f'{h["amount"]}주  |  평단 ₩{h["avg_price"]:,.2f}\n'
                    f'현재가 ₩{stock["price"]:,.2f}  |  '
                    f'{"📈 +" if profit>=0 else "📉 -"}₩{abs(profit):,.0f}'
                ),
                inline=False
            )
        net = total_val - total_cost
        e.add_field(
            name='총 평가액',
            value=f'₩{total_val:,.0f}  ({"+" if net>=0 else ""}₩{net:,.0f})',
            inline=False
        )
        await interaction.response.send_message(embed=e)

    # ════════════════════════════════════════════════════════════════════════
    #  도움말
    # ════════════════════════════════════════════════════════════════════════
    @app_commands.command(name='도움말', description='모든 명령어 목록을 확인합니다')
    async def help_cmd(self, interaction: discord.Interaction):
        e = discord.Embed(title='📖 명령어 목록', color=discord.Color.blurple())
        e.add_field(name='🎫 시작', value=(
            '`/가입` — 가입하고 시작 자금 ₩50,000 받기'
        ), inline=False)
        e.add_field(name='💰 경제', value=(
            '`/잔액` `/입금` `/출금` `/송금` `/순위`'
        ), inline=False)
        e.add_field(name='💼 수익', value=(
            '`/출석` `/일` `/낚시` `/채굴` `/구걸` `/범죄` `/강도`'
        ), inline=False)
        e.add_field(name='🖱️ 미니게임 (실력으로 벌기)', value=(
            '`/반응속도` `/기억력` `/수학` `/빠른클릭`'
        ), inline=False)
        e.add_field(name='🎰 도박 (패배 시 베팅액의 1.5배 손실!)', value=(
            '`/슬롯` `/동전` `/주사위` `/블랙잭` `/룰렛` `/포커`\n'
            '`/크래시` `/마인즈` `/하이로우` `/림보` `/바카라` `/가위바위보` `/경마`'
        ), inline=False)
        e.add_field(name='♠️ 멀티 포커', value=(
            '`/홀덤` — 여러 명이 함께하는 텍사스 홀덤'
        ), inline=False)
        e.add_field(name='🏪 상점', value=(
            '`/상점` `/구매` `/판매` `/인벤토리`'
        ), inline=False)
        e.add_field(name='⛓️ 감옥', value=(
            '`/감옥` `/보석` `/탈옥`'
        ), inline=False)
        e.add_field(name='🏦 대출', value=(
            '`/대출` `/상환`'
        ), inline=False)
        e.add_field(name='📈 주식', value=(
            '`/주식` `/주식구매` `/주식판매` `/포트폴리오`'
        ), inline=False)
        e.add_field(name='🎟️ 복권 · 기록', value=(
            '`/로또` `/로또구매` `/로또추첨` `/통계` `/업적`'
        ), inline=False)
        e.add_field(name='🦌 고라니 뽑기', value=(
            '`/고라니` `/고라니도감` — 랜덤 가챠 (잭팟 고자라니 0.01%!)'
        ), inline=False)
        await interaction.response.send_message(embed=e)


async def setup(bot):
    await bot.add_cog(Special(bot))
