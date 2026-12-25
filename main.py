import os
import telebot

BOT_TOKEN = os.getenv("BOT_TOKEN", "9025073578:AAF0ejqlObymBLAW_NSuD6_Ag1RSqMH5ZRQ").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7110803688"))

bot = telebot.TeleBot(BOT_TOKEN)

def is_admin(message):
    return message.from_user and message.from_user.id == ADMIN_ID

@bot.message_handler(commands=["start"])
def cmd_start(message):
    if not is_admin(message):
        return
    bot.reply_to(message, "✅ البوت شغّال وجاهز! جاهزين للخطوة الجاية.")

@bot.message_handler(commands=["ping"])
def cmd_ping(message):
    if not is_admin(message):
        return
    bot.reply_to(message, "pong")

print("Controller bot is running...")
bot.infinity_polling(skip_pending=True)
