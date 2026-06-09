import os
import sys
import asyncio
import discord

# Windows 콘솔(cp949)에서 이모지 출력 시 인코딩 에러 방지
try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
from database import Database

load_dotenv()

intents = discord.Intents.default()
intents.message_content = True
intents.members = True


class GameTree(app_commands.CommandTree):
    """모든 슬래시 명령어 실행 전에 가입 여부를 검사하는 명령어 트리."""
    EXEMPT = {'가입', '도움말', '지급', '차감', '잔액설정', '아이템지급', '아이템설정'}

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        cmd = interaction.command
        if cmd and cmd.name in self.EXEMPT:
            return True
        if interaction.guild_id is None:
            await interaction.response.send_message('❌ 서버 안에서만 사용할 수 있습니다.', ephemeral=True)
            return False
        if not interaction.client.db.is_registered(interaction.user.id, interaction.guild_id):
            await interaction.response.send_message(
                '❌ 아직 가입하지 않았습니다!\n`/가입` 을 입력해 시작 자금 ₩50,000을 받으세요.',
                ephemeral=True
            )
            return False
        return True


bot = commands.Bot(command_prefix='!', intents=intents, help_command=None, tree_cls=GameTree)
bot.db = Database()


@bot.event
async def on_ready():
    print(f'✅ {bot.user} 온라인!')
    try:
        synced = await bot.tree.sync()
        print(f'📡 슬래시 명령어 {len(synced)}개 동기화 완료')
    except Exception as e:
        print(f'❌ 동기화 실패: {e}')


@bot.event
async def on_message(message):
    if message.author.bot or not message.guild:
        return
    new_level, reward = bot.db.add_xp(message.author.id, message.guild.id)
    if new_level:
        try:
            await message.channel.send(
                f'🎉 {message.author.mention} 레벨 업! **Lv.{new_level}** 달성! ₩{reward:,} 획득!'
            )
        except Exception:
            pass
    await bot.process_commands(message)


async def load_cogs():
    for f in os.listdir('./cogs'):
        if f.endswith('.py'):
            try:
                await bot.load_extension(f'cogs.{f[:-3]}')
                print(f'  ✔ {f} 로드 완료')
            except Exception as e:
                print(f'  ✘ {f} 로드 실패: {e}')


async def main():
    async with bot:
        await load_cogs()
        token = os.getenv('TOKEN')
        if not token:
            print('❌ .env 파일에 TOKEN이 없습니다!')
            return
        await bot.start(token)


asyncio.run(main())
