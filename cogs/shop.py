import discord
from discord.ext import commands
from discord import app_commands
import json

UNIQUE_ITEMS = {'safe', 'vip_pass', 'lucky_charm'}

CAT_LABELS = {'tool': '🔧 도구', 'upgrade': '⬆️ 업그레이드', 'special': '✨ 특수'}


class Shop(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ── /상점 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='상점', description='구매 가능한 아이템 목록을 봅니다')
    async def shop(self, interaction: discord.Interaction):
        items = self.bot.db.get_shop()
        cats: dict[str, list] = {}
        for item in items:
            cats.setdefault(item['category'], []).append(item)

        e = discord.Embed(title='🏪 상점', color=discord.Color.blue())
        for cat, lst in cats.items():
            lines = ''
            for it in lst:
                lines += f'`{it["item_id"]}` **{it["name"]}** — ₩{it["price"]:,}\n_{it["description"]}_\n\n'
            e.add_field(name=CAT_LABELS.get(cat, cat), value=lines, inline=False)
        e.set_footer(text='/구매 [아이템ID] [수량] 으로 구매하세요')
        await interaction.response.send_message(embed=e)

    # ── /구매 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='구매', description='상점에서 아이템을 구매합니다')
    @app_commands.describe(item_id='아이템 ID', amount='수량 (기본 1)')
    async def buy(self, interaction: discord.Interaction, item_id: str, amount: int = 1):
        if amount < 1:
            return await interaction.response.send_message('❌ 수량은 1 이상이어야 합니다.', ephemeral=True)

        item = self.bot.db.get_shop_item(item_id)
        if not item:
            return await interaction.response.send_message('❌ 존재하지 않는 아이템입니다.', ephemeral=True)

        # 고유 아이템 — 1개만 소유 가능
        if item_id in UNIQUE_ITEMS:
            inv = self.bot.db.get_inv(interaction.user.id, interaction.guild_id)
            if item_id in inv:
                return await interaction.response.send_message('❌ 이미 보유 중인 아이템입니다.', ephemeral=True)
            amount = 1

        total = item['price'] * amount
        u = self.bot.db.get_user(interaction.user.id, interaction.guild_id)
        if u['balance'] < total:
            return await interaction.response.send_message(
                f'❌ 잔액 부족. (필요 ₩{total:,} / 보유 ₩{u["balance"]:,})', ephemeral=True
            )

        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, -total)
        self.bot.db.add_item(interaction.user.id, interaction.guild_id, item_id, amount)

        # 효과 즉시 적용
        effect = json.loads(item['effect'])
        if 'bank_mult' in effect:
            self.bot.db.conn.execute(
                'UPDATE users SET bank_limit=bank_limit*? WHERE user_id=? AND guild_id=?',
                (effect['bank_mult'], interaction.user.id, interaction.guild_id)
            )
            self.bot.db.conn.commit()

        e = discord.Embed(title='🛍️ 구매 완료!', color=discord.Color.green())
        e.add_field(name='아이템', value=f'{item["name"]} x{amount}')
        e.add_field(name='결제',   value=f'₩{total:,}')
        e.add_field(name='잔액',   value=f'₩{u["balance"]-total:,}')
        await interaction.response.send_message(embed=e)

    # ── /판매 ─────────────────────────────────────────────────────────────
    @app_commands.command(name='판매', description='아이템을 판매합니다 (구매가의 50%)')
    @app_commands.describe(item_id='아이템 ID', amount='수량 (기본 1)')
    async def sell(self, interaction: discord.Interaction, item_id: str, amount: int = 1):
        if amount < 1:
            return await interaction.response.send_message('❌ 수량은 1 이상이어야 합니다.', ephemeral=True)

        item = self.bot.db.get_shop_item(item_id)
        if not item:
            return await interaction.response.send_message('❌ 존재하지 않는 아이템입니다.', ephemeral=True)

        ok = self.bot.db.remove_item(interaction.user.id, interaction.guild_id, item_id, amount)
        if not ok:
            return await interaction.response.send_message('❌ 보유 수량이 부족합니다.', ephemeral=True)

        price = int(item['price'] * 0.5) * amount
        self.bot.db.update_balance(interaction.user.id, interaction.guild_id, price)

        # 효과 되돌리기
        effect = json.loads(item['effect'])
        if 'bank_mult' in effect:
            self.bot.db.conn.execute(
                'UPDATE users SET bank_limit=bank_limit/? WHERE user_id=? AND guild_id=?',
                (effect['bank_mult'], interaction.user.id, interaction.guild_id)
            )
            self.bot.db.conn.commit()

        e = discord.Embed(title='💰 판매 완료!', color=discord.Color.green())
        e.add_field(name='아이템', value=f'{item["name"]} x{amount}')
        e.add_field(name='획득',   value=f'₩{price:,}')
        await interaction.response.send_message(embed=e)

    # ── /인벤토리 ─────────────────────────────────────────────────────────
    @app_commands.command(name='인벤토리', description='내 아이템 목록을 확인합니다')
    @app_commands.describe(member='확인할 유저 (생략하면 본인)')
    async def inventory(self, interaction: discord.Interaction, member: discord.Member = None):
        target = member or interaction.user
        if not self.bot.db.is_registered(target.id, interaction.guild_id):
            return await interaction.response.send_message(
                f'❌ {target.display_name}님은 아직 가입하지 않았습니다.', ephemeral=True
            )
        inv = self.bot.db.get_inv(target.id, interaction.guild_id)
        e = discord.Embed(title=f'🎒 {target.display_name}의 인벤토리', color=discord.Color.blurple())
        if not inv:
            e.description = '아이템이 없습니다.'
        else:
            for item_id, qty in inv.items():
                item = self.bot.db.get_shop_item(item_id)
                name = item['name'] if item else item_id
                desc = item['description'] if item else ''
                e.add_field(name=f'{name} x{qty}', value=desc, inline=True)
        await interaction.response.send_message(embed=e)


async def setup(bot):
    await bot.add_cog(Shop(bot))
