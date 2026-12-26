import asyncio
import json
import os
import random
import re
import threading
import telebot
from telebot import types
from telethon import TelegramClient
from telethon.errors import FloodWaitError, SessionPasswordNeededError, UserAlreadyParticipantError
from telethon.sessions import StringSession
from telethon.tl.functions.channels import JoinChannelRequest
from telethon.tl.functions.messages import ImportChatInviteRequest, StartBotRequest
from telethon.tl.types import InputMediaContact

BOT_TOKEN = os.getenv("BOT_TOKEN", "9025073578:AAF0ejqlObymBLAW_NSuD6_Ag1RSqMH5ZRQ").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7110803688"))
ACCOUNTS_FILE = "accounts.json"

VERIFY_KEYWORDS = [
    "تحقق", "اشتركت", "انضمامي", "موافق", "اوافق", "متابعه", "أتابع",
    "اتابع", "تمالاشتراك", "تأكيد", "تاكيد", "استمرار", "دخول", "check",
    "verify", "confirm", "agree"
]

MENU_PROMPT_PHRASES = [
    "اخترالخدمهالمطلوبه", "اخترمنالقائمه", "القائمهالرئيسيه", "قائمهالخياراتالرئيسيه",
    "الرصيدالحالي", "ايديحسابك", "اهلابكفيبوت", "مرحبابكفي", "اخترالقسم"
]

def _clean_verify_text(text):
    if not text:
        return ""
    text = str(text)
    text = re.sub(r"[\u064B-\u0652\u0640]", "", text)
    text = re.sub(r"[إأآا]", "ا", text)
    text = re.sub(r"[ىي]", "ي", text)
    text = re.sub(r"ة", "ه", text)
    text = re.sub(r"[^\w\s]", "", text)
    return "".join(text.split()).lower()

def _extract_mandatory_channels(messages, bot_username=""):
    bot_low = (bot_username or "").lstrip("@").lower()
    targets = []
    seen = set()

    def _add(val):
        val = (val or "").strip()
        if not val:
            return
        if "t.me/+" in val or "t.me/joinchat/" in val:
            if val not in seen:
                seen.add(val)
                targets.append(val)
            return
        m = re.search(r"(?:https?://)?t\.me/([A-Za-z0-9_]{4,})(?:\?|$|/)", val)
        if m:
            u = m.group(1)
            if u.lower() not in (bot_low, "joinchat", "share", "addstickers", "proxy", "socks"):
                key = f"@{u.lower()}"
                if key not in seen:
                    seen.add(key)
                    targets.append(f"@{u}")
            return
        if val.startswith("@") and len(val) >= 5:
            u = val.lstrip("@")
            if u.lower() != bot_low:
                key = f"@{u.lower()}"
                if key not in seen:
                    seen.add(key)
                    targets.append(f"@{u}")

    for msg in messages or []:
        txt = getattr(msg, "message", "") or ""
        for u in re.findall(r"(?:https?://)?t\.me/\+[A-Za-z0-9_-]+", txt):
            _add(u)
        for u in re.findall(r"(?:https?://)?t\.me/joinchat/[A-Za-z0-9_-]+", txt):
            _add(u)
        for u in re.findall(r"(?:https?://)?t\.me/[A-Za-z0-9_]{4,}", txt):
            _add(u)
        for u in re.findall(r"@[A-Za-z0-9_]{4,}", txt):
            _add(u)

        rows_iter = getattr(msg, "buttons", None) or (
            msg.reply_markup.rows if getattr(msg, "reply_markup", None) and hasattr(msg.reply_markup, "rows") else []
        )
        for row in rows_iter:
            b_list = getattr(row, "buttons", []) if hasattr(row, "buttons") else row
            for btn in b_list:
                raw_btn = getattr(btn, "button", btn)
                url = getattr(btn, "url", None) or getattr(raw_btn, "url", None)
                if url:
                    _add(url)
    return targets

async def handle_mandatory_channels_and_verify(client: TelegramClient, entity, bot_username: str, start_cmd: str, max_rounds: int = 4):
    joined_channels_total = 0
    clicked_verify_total = 0
    joined_targets = set()

    for _ in range(max_rounds):
        bot_msgs = await client.get_messages(entity, limit=5)
        if not bot_msgs:
            break

        channel_targets = _extract_mandatory_channels(bot_msgs, bot_username)
        new_joins = 0

        for target in channel_targets:
            t_key = target.lower()
            if t_key not in joined_targets:
                try:
                    await _join_channel(client, target)
                    joined_targets.add(t_key)
                    joined_channels_total += 1
                    new_joins += 1
                    await asyncio.sleep(1.5)
                except FloodWaitError:
                    raise
                except Exception:
                    joined_targets.add(t_key)

        clicked_verify = False
        for b_msg in bot_msgs:
            msg_clean = _clean_verify_text(getattr(b_msg, "message", "") or "")
            if any(mp in msg_clean for mp in MENU_PROMPT_PHRASES) and new_joins == 0:
                continue

            rows_iter = getattr(b_msg, "buttons", None) or (
                b_msg.reply_markup.rows if getattr(b_msg, "reply_markup", None) and hasattr(b_msg.reply_markup, "rows") else []
            )
            for r_i, row in enumerate(rows_iter):
                b_list = getattr(row, "buttons", []) if hasattr(row, "buttons") else row
                for c_i, btn in enumerate(b_list):
                    b_text = getattr(btn, "text", "") or getattr(getattr(btn, "button", None), "text", "")
                    b_clean = _clean_verify_text(b_text)
                    if any(k in b_clean for k in VERIFY_KEYWORDS):
                        try:
                            await b_msg.click(r_i, c_i)
                        except Exception:
                            try:
                                await btn.click()
                            except Exception:
                                pass
                        clicked_verify = True
                        clicked_verify_total += 1
                        await asyncio.sleep(2.2)
                        break
                if clicked_verify:
                    break
            if clicked_verify:
                break

        if new_joins > 0 and not clicked_verify:
            await client.send_message(entity, start_cmd)
            await asyncio.sleep(2.5)
        elif not new_joins and not clicked_verify:
            break

    return joined_channels_total, clicked_verify_total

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

    await asyncio.sleep(3)
    messages = await client.get_messages(entity, limit=3)
    for msg in messages:
        if not msg.buttons:
            continue
        for row in msg.buttons:
            for btn in row:
                raw_btn = getattr(btn, "button", None)
                if raw_btn is not None and type(raw_btn).__name__ == "KeyboardButtonRequestPhone":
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

    start_cmd = f"/start {param}" if param else "/start"
    joined_c, clicked_v = await handle_mandatory_channels_and_verify(
        client, entity, entity.username or username, start_cmd, max_rounds=4
    )
    if joined_c or clicked_v:
        status += f" + 📢 انضم لـ {joined_c} قناة | ✅ نقر {clicked_v} زر تحقق"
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