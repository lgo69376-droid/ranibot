"""고라니 랜덤 뽑기 가챠.

/고라니 로 상자를 열어 확률에 따라 고라니를 뽑는다.
일반 34% · 특별 5% · 전설 1% · 은하 0.1% · 고자라니 0.01% · 나머지(약 59.89%)는 꽝.
가격 ₩5,000 (기대값 ≈ ₩4,570, 하우스 엣지 약 8.6%).
"""
import discord
from discord.ext import commands
from discord import app_commands
import random
import asyncio

PRICE = 5000

# (key, 이름, 확률, 보상, 이모지, 색상)  — 희귀한 순서
GRADES = [
    ('gojarani', '고자라니',     0.0001, 10_000_000, '👑🦌', 0xFFD700),
    ('galaxy',   '은하 고라니',  0.001,   1_000_000, '🌌🦌', 0x00FFCC),
    ('legend',   '전설 고라니',  0.01,       80_000, '🌟🦌', 0xA335EE),
    ('special',  '특별 고라니',  0.05,       15_000, '✨🦌', 0x0070DD),
    ('normal',   '일반 고라니',  0.34,        3_000, '🦌',   0x2ECC71),
]
GRADE_BY_KEY = {g[0]: g for g in GRADES}
RARE_KEYS = {'gojarani', 'galaxy'}     # 공개 축하 대상


def roll_gorani():
    """확률에 따라 한 마리 뽑기. 꽝이면 None."""
    r = random.random()
    cum = 0.0
    for grade in GRADES:
        cum += grade[2]
        if r < cum:
            return grade
    return None


class Gorani(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ── /고라니 ───────────────────────────────────────────────────────────
    @app_commands.command(name='고라니', description=f'고라니 뽑기 상자를 엽니다! (1회 ₩{PRICE:,})')
    async def gorani(self, interaction: discord.Interaction):
        uid, gid = interaction.user.id, interaction.guild_id
        u = self.bot.db.get_user(uid, gid)
        if u['balance'] < PRICE:
            return await interaction.response.send_message(
                f'❌ 잔액이 부족합니다. (필요 ₩{PRICE:,} / 보유 ₩{u["balance"]:,})', ephemeral=True)

        self.bot.db.update_balance(uid, gid, -PRICE)
        result = roll_gorani()

        # 두근두근 연출
        box = discord.Embed(title='📦 고라니 상자', description='# 📦\n상자를 흔드는 중... 🫨',
                            color=0x95A5A6)
        await interaction.response.send_message(embed=box)
        msg = await interaction.original_response()
        await asyncio.sleep(1.3)

        if result is None:                                   # 꽝
            self.bot.db.record_gamble(uid, gid, PRICE, False, 0)
            e = discord.Embed(
                title='📦 → 💨 꽝!',
                description='# 💨\n텅 비었다... 고라니가 도망갔어요!',
                color=0x555555)
            e.add_field(name='손익', value=f'-₩{PRICE:,}')
            e.set_footer(text='다시 도전해보세요! /고라니')
            return await msg.edit(embed=e)

        key, name, prob, reward, emoji, color = result
        self.bot.db.update_balance(uid, gid, reward)
        self.bot.db.add_gorani(uid, gid, key)
        won = reward > PRICE
        self.bot.db.record_gamble(uid, gid, PRICE, won, reward if won else 0)
        net = reward - PRICE

        owned = self.bot.db.get_gorani(uid, gid).get(key, 1)
        e = discord.Embed(
            title=f'📦 → {emoji} {name}!',
            description=f'# {emoji}\n**{name}** 등장! (확률 {prob*100:.2f}%)',
            color=color)
        e.add_field(name='💰 보상', value=f'₩{reward:,}', inline=True)
        e.add_field(name='📊 손익', value=f'{"+" if net>=0 else ""}₩{net:,}', inline=True)
        e.add_field(name='📚 보유', value=f'{name} ×{owned}', inline=True)
        if key == 'gojarani':
            e.set_footer(text='🎉 전설의 고자라니!! 1만 마리 중 1마리 확률을 뚫었습니다!')
        elif key == 'galaxy':
            e.set_footer(text='🌌 은하를 건너온 고라니! 엄청난 행운입니다!')
        await msg.edit(embed=e)

        # 초희귀는 채널 전체 공개 축하
        if key in RARE_KEYS:
            await interaction.followup.send(
                f'🎉🎉🎉 {interaction.user.mention} 님이 **{name}** {emoji} 을(를) 뽑았습니다!! '
                f'(확률 {prob*100:.2f}%) 모두 축하해주세요!')

    # ── /고라니도감 ───────────────────────────────────────────────────────
    @app_commands.command(name='고라니도감', description='수집한 고라니를 확인합니다')
    @app_commands.describe(member='확인할 유저 (생략 시 본인)')
    async def dex(self, interaction: discord.Interaction, member: discord.Member = None):
        target = member or interaction.user
        if self.bot.db.get_user(target.id, interaction.guild_id) is None:
            return await interaction.response.send_message(
                f'❌ {target.display_name}님은 아직 가입하지 않았습니다.', ephemeral=True)

        col = self.bot.db.get_gorani(target.id, interaction.guild_id)
        total = sum(col.values())
        kinds = len([k for k in col if col[k] > 0])

        e = discord.Embed(title=f'📚 {target.display_name}의 고라니 도감', color=0x9B59B6)
        # 흔한 등급부터 보여주기
        for key, name, prob, reward, emoji, color in reversed(GRADES):
            cnt = col.get(key, 0)
            if cnt > 0:
                e.add_field(name=f'{emoji} {name}', value=f'×{cnt}', inline=True)
            else:
                e.add_field(name='🔒 ???', value=f'미발견\n({prob*100:.2f}%)', inline=True)
        e.description = f'총 **{total}**마리 · 도감 **{kinds}/{len(GRADES)}**종 수집'
        if kinds == len(GRADES):
            e.set_footer(text='🏆 도감 완성! 모든 고라니를 모았습니다!')
        e.set_thumbnail(url=target.display_avatar.url)
        await interaction.response.send_message(embed=e)


async def setup(bot):
    await bot.add_cog(Gorani(bot))
