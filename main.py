import asyncio
import json
import os
import random
import threading
import telebot
from telebot import types
from telethon import TelegramClient
from telethon.errors import FloodWaitError, SessionPasswordNeededError, UserAlreadyParticipantError
from telethon.sessions import StringSession
from telethon.tl.functions.channels import JoinChannelRequest
from telethon.tl.functions.messages import ImportChatInviteRequest, StartBotRequest
from telethon.tl.types import InputMediaContact, KeyboardButtonRequestPhone

BOT_TOKEN = os.getenv("BOT_TOKEN", "9025073578:AAF0ejqlObymBLAW_NSuD6_Ag1RSqMH5ZRQ").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7110803688"))
ACCOUNTS_FILE = "accounts.json"

bot = telebot.TeleBot(BOT_TOKEN)

LOOP = asyncio.new_event_loop()
threading.Thread(target=LOOP.run_forever, daemon=True).start()

def run_async(coro):
    return asyncio.run_coroutine_threadsafe(coro, LOOP).result()

ADD_STATES = {}

def is_admin(message):
    return message.from_user and message.from_user.id == ADMIN_ID

def load_accounts():
    if not os.path.exists(ACCOUNTS_FILE):
        return []
    try:
        with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def save_accounts(data):
    with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def main_menu():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("➕ إضافة حساب", "📋 الحسابات")
    kb.row("📢 اشتراك بقناة", "🤖 تشغيل بوت")
    return kb

async def _send_login_code(api_id: int, api_hash: str, phone: str):
    client = TelegramClient(StringSession(), api_id, api_hash)
    await client.connect()
    sent = await client.send_code_request(phone)
    return client, sent.phone_code_hash

async def _sign_in_code(client: TelegramClient, phone: str, code: str, phone_code_hash: str):
    await client.sign_in(phone=phone, code=code, phone_code_hash=phone_code_hash)
    return client.session.save()

async def _sign_in_password(client: TelegramClient, password: str):
    await client.sign_in(password=password)
    return client.session.save()

async def _disconnect_client(client: TelegramClient):
    if client and client.is_connected():
        await client.disconnect()

async def _join_channel(client: TelegramClient, target: str):
    target = target.strip()
    if "+" in target or "joinchat/" in target:
        invite_hash = target.split("+")[-1].split("/")[-1].strip()
        try:
            await client(ImportChatInviteRequest(invite_hash))
            return "انضم عبر رابط الدعوة"
        except UserAlreadyParticipantError:
            return "مشترك مسبقاً"

    username = target.replace("https://t.me/", "").replace("http://t.me/", "").lstrip("@")
    entity = await client.get_entity(username)
    try:
        await client(JoinChannelRequest(entity))
        return f"اشترك بـ @{entity.username or username}"
    except UserAlreadyParticipantError:
        return "مشترك مسبقاً"

async def _start_bot(client: TelegramClient, target: str, start_param: str = ""):
    username = target.replace("https://t.me/", "").replace("http://t.me/", "").lstrip("@")
    entity = await client.get_entity(username)
    param = (start_param or "").strip()

    if param:
        await client(StartBotRequest(bot=entity, peer=entity, start_param=param))
        status = f"شغّل البوت @{entity.username or username} (ref: {param})"
    else:
        await client.send_message(entity, "/start")
        status = f"شغّل البوت @{entity.username or username}"

    # انتظار رد البوت وفحص إذا طلب مشاركة رقم الهاتف
    await asyncio.sleep(3)
    messages = await client.get_messages(entity, limit=3)
    for msg in messages:
        if not msg.buttons:
            continue
        for row in msg.buttons:
            for btn in row:
                if isinstance(getattr(btn, "button", None), KeyboardButtonRequestPhone):
                    me = await client.get_me()
                    if me and me.phone:
                        contact = InputMediaContact(
                            phone_number=me.phone,
                            first_name=me.first_name or "User",
                            last_name=me.last_name or "",
                            vcard="",
                        )
                        await client.send_file(entity, contact)
                        return f"{status} + 📱 تم مشاركة الرقم"
                    return f"{status} (لم يتم العثور على رقم الهاتف)"
    return status

async def _execute_all(mode: str, target: str, start_param: str = "", on_progress=None):
    accounts = load_accounts()
    total = len(accounts)
    if total == 0:
        return ["ما في حسابات مربوطة بعد."]

    logs = []
    for idx, acc in enumerate(accounts, start=1):
        client = TelegramClient(
            StringSession(acc["session"]),
            int(acc["api_id"]),
            acc["api_hash"],
        )
        try:
            await client.connect()
            if mode == "channel":
                res = await _join_channel(client, target)
            else:
                res = await _start_bot(client, target, start_param=start_param)
            line = f"✅ [{acc['name']}] {res}"
        except FloodWaitError as e:
            line = f"⏳ [{acc['name']}] FloodWait {e.seconds}s"
        except Exception as e:
            line = f"❌ [{acc['name']}] {e}"
        finally:
            await client.disconnect()

        logs.append(line)
        if on_progress:
            on_progress(idx, total, line)

        if idx < total:
            await asyncio.sleep(random.uniform(6, 14))
    return logs

def _run_with_counter(chat_id: int, mode: str, target: str, start_param: str = "", reply_markup=None):
    accounts = load_accounts()
    total = len(accounts)
    if total == 0:
        bot.send_message(chat_id, "ما في حسابات مربوطة بعد.", reply_markup=reply_markup)
        return

    action_label = "الانضمام" if mode == "channel" else "تشغيل البوت"
    status_msg = bot.send_message(chat_id, f"⏳ جاري {action_label}... 0/{total}")
    last_edit_done = 0

    def on_progress(done, count, last_line):
        nonlocal last_edit_done
        if done == count or (done - last_edit_done) >= 2:
            last_edit_done = done
            try:
                bot.edit_message_text(
                    f"⏳ جاري {action_label}... {done}/{count}\n{last_line}",
                    chat_id=chat_id,
                    message_id=status_msg.message_id,
                )
            except Exception:
                pass

    logs = run_async(_execute_all(mode, target, start_param=start_param, on_progress=on_progress))
    final_text = f"✅ اكتمل ({total}/{total}):\n" + "\n".join(logs)
    try:
        bot.edit_message_text(final_text[:4000], chat_id=chat_id, message_id=status_msg.message_id)
    except Exception:
        bot.send_message(chat_id, final_text[:4000], reply_markup=reply_markup)

@bot.message_handler(commands=["start", "cancel"])
def cmd_start_cancel(message):
    if not is_admin(message):
        return
    ADD_STATES.pop(message.from_user.id, None)
    bot.reply_to(
        message,
        "أهلاً! اختر من الأزرار أو استخدم الأوامر:\n"
        "/addaccount - إضافة حساب خطوة بخطوة\n"
        "/list - عرض الحسابات\n"
        "/del الاسم - حذف حساب\n"
        "/join @channel\n"
        "/startbot @bot [ref_code]",
        reply_markup=main_menu(),
    )

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "➕ إضافة حساب")
@bot.message_handler(commands=["addaccount"])
def start_add_account(message):
    uid = message.from_user.id
    ADD_STATES[uid] = {"step": "name"}
    bot.reply_to(message, "اكتب اسم للحساب (مثلاً `acc1`) أو /cancel للإلغاء:")

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "📋 الحسابات")
@bot.message_handler(commands=["list"])
def cmd_list(message):
    accounts = load_accounts()
    if not accounts:
        bot.reply_to(message, "ما في حسابات مربوطة.", reply_markup=main_menu())
        return
    text = "\n".join(f"• {a['name']}" for a in accounts)
    bot.reply_to(message, f"الحسابات ({len(accounts)}):\n{text}", reply_markup=main_menu())

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "📢 اشتراك بقناة")
def ask_join(message):
    uid = message.from_user.id
    ADD_STATES[uid] = {"step": "join_target"}
    bot.reply_to(message, "أرسل يوزر القناة (`@channel`) أو رابط الدعوة:")

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "🤖 تشغيل بوت")
def ask_startbot(message):
    uid = message.from_user.id
    ADD_STATES[uid] = {"step": "bot_target"}
    bot.reply_to(message, "أرسل يوزر البوت وكود الإحالة إن وجد (مثلاً `@bot ref123`):")

@bot.message_handler(commands=["del"])
def cmd_del(message):
    if not is_admin(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        bot.reply_to(message, "الصيغة: /del الاسم")
        return
    name = parts[1].strip()
    accounts = load_accounts()
    new_accounts = [a for a in accounts if a["name"] != name]
    if len(new_accounts) == len(accounts):
        bot.reply_to(message, "الحساب غير موجود.")
        return
    save_accounts(new_accounts)
    bot.reply_to(message, f"🗑 تم حذف {name}.")

@bot.message_handler(commands=["join"])
def cmd_join(message):
    if not is_admin(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        bot.reply_to(message, "الصيغة: /join @channel")
        return
    _run_with_counter(message.chat.id, "channel", parts[1].strip())

@bot.message_handler(commands=["startbot"])
def cmd_startbot(message):
    if not is_admin(message):
        return
    parts = message.text.split()
    if len(parts) < 2:
        bot.reply_to(message, "الصيغة: /startbot @bot [ref_code]")
        return
    target = parts[1].strip()
    ref = parts[2].strip() if len(parts) > 2 else ""
    _run_with_counter(message.chat.id, "bot", target, start_param=ref)

@bot.message_handler(func=lambda m: is_admin(m) and m.from_user.id in ADD_STATES)
def handle_wizard(message):
    uid = message.from_user.id
    state = ADD_STATES[uid]
    step = state["step"]
    text = (message.text or "").strip()

    if step == "join_target":
        ADD_STATES.pop(uid, None)
        _run_with_counter(message.chat.id, "channel", text, reply_markup=main_menu())
        return

    if step == "bot_target":
        ADD_STATES.pop(uid, None)
        parts = text.split()
        target = parts[0]
        ref = parts[1] if len(parts) > 1 else ""
        _run_with_counter(message.chat.id, "bot", target, start_param=ref, reply_markup=main_menu())
        return

    if step == "name":
        state["name"] = text
        state["step"] = "api_id"
        bot.reply_to(message, "أرسل `api_id` (أرقام):")
    elif step == "api_id":
        try:
            state["api_id"] = int(text)
        except ValueError:
            bot.reply_to(message, "لازم يكون رقم صحيح. أعد إرسال `api_id`:")
            return
        state["step"] = "api_hash"
        bot.reply_to(message, "أرسل `api_hash`:")
    elif step == "api_hash":
        state["api_hash"] = text
        state["step"] = "phone"
        bot.reply_to(message, "أرسل رقم الهاتف مع مفتاح الدولة (مثلاً `+9639...`):")
    elif step == "phone":
        state["phone"] = text
        try:
            client, phone_code_hash = run_async(
                _send_login_code(state["api_id"], state["api_hash"], state["phone"])
            )
            state["client"] = client
            state["phone_code_hash"] = phone_code_hash
            state["step"] = "code"
            bot.reply_to(message, "تم إرسال الكود على تلغرام. أرسل الكود:")
        except Exception as e:
            ADD_STATES.pop(uid, None)
            bot.reply_to(message, f"❌ فشل إرسال الكود: {e}", reply_markup=main_menu())
    elif step == "code":
        client = state["client"]
        try:
            session_str = run_async(
                _sign_in_code(client, state["phone"], text, state["phone_code_hash"])
            )
            run_async(_disconnect_client(client))
            _save_new_account(state, session_str)
            ADD_STATES.pop(uid, None)
            bot.reply_to(message, f"✅ تم ربط الحساب `{state['name']}` بنجاح!", reply_markup=main_menu())
        except SessionPasswordNeededError:
            state["step"] = "password"
            bot.reply_to(message, "الحساب محمي بكلمة سر (2FA). أرسل كلمة السر:")
        except Exception as e:
            run_async(_disconnect_client(client))
            ADD_STATES.pop(uid, None)
            bot.reply_to(message, f"❌ خطأ في الكود: {e}", reply_markup=main_menu())
    elif step == "password":
        client = state["client"]
        try:
            session_str = run_async(_sign_in_password(client, text))
            run_async(_disconnect_client(client))
            _save_new_account(state, session_str)
            ADD_STATES.pop(uid, None)
            bot.reply_to(message, f"✅ تم ربط الحساب `{state['name']}` بنجاح!", reply_markup=main_menu())
        except Exception as e:
            run_async(_disconnect_client(client))
            ADD_STATES.pop(uid, None)
            bot.reply_to(message, f"❌ خطأ في كلمة السر: {e}", reply_markup=main_menu())

def _save_new_account(state: dict, session_str: str):
    accounts = [a for a in load_accounts() if a["name"] != state["name"]]
    accounts.append({
        "name": state["name"],
        "api_id": state["api_id"],
        "api_hash": state["api_hash"],
        "session": session_str,
    })
    save_accounts(accounts)

print("Controller bot with interactive login is running...")
bot.infinity_polling(skip_pending=True)
