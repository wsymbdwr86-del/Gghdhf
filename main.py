import asyncio
import os
from telethon import TelegramClient, events

BOT_TOKEN = os.getenv("9025073578:AAF0ejqlObymBLAW_NSuD6_Ag1RSqMH5ZRQ", "").strip()
API_ID = int(os.getenv("BOT_API_ID", "0"))
API_HASH = os.getenv("BOT_API_HASH", "").strip()
ADMIN_ID = int(os.getenv("7110803688", "0"))

bot = TelegramClient("controller_bot", API_ID, API_HASH)

@bot.on(events.NewMessage(pattern=r"^/start$"))
async def start_cmd(event):
    if event.sender_id != ADMIN_ID:
        return
    await event.reply("✅ البوت شغّال وجاهز! جاهزين للخطوة الجاية (ربط الحسابات).")

@bot.on(events.NewMessage(pattern=r"^/ping$"))
async def ping_cmd(event):
    if event.sender_id != ADMIN_ID:
        return
    await event.reply("pong")

async def main():
    if not BOT_TOKEN or not API_ID or not API_HASH or not ADMIN_ID:
        raise RuntimeError("تأكد من ضبط BOT_TOKEN و BOT_API_ID و BOT_API_HASH و ADMIN_ID في متغيرات البيئة.")
    await bot.start(bot_token=BOT_TOKEN)
    print("Controller bot is running...")
    await bot.run_until_disconnected()

if __name__ == "__main__":
    asyncio.run(main())
