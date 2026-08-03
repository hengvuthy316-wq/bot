import os
import re
import logging
import asyncio
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from google import genai
from google.genai import types
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

logging.basicConfig(level=logging.INFO)

# ------------------------------------------------------------------------------
# 🌐 DUMMY DOCKER/RENDER HEALTH CHECK HTTP SERVER
# ------------------------------------------------------------------------------
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain")
        self.end_headers()
        self.wfile.write(b"OK - Admin Bot is running")

def start_health_check_server():
    port = int(os.environ.get("PORT", 8000))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    logging.info(f"🌐 Health check HTTP server listening on port {port}")
    server.serve_forever()

# Start HTTP server in a background daemon thread for Render port scanning
threading.Thread(target=start_health_check_server, daemon=True).start()

# ------------------------------------------------------------------------------
# 🔑 CONFIGURATION & AI CLIENT (Multi-Key Rotation)
# ------------------------------------------------------------------------------
BOT_TOKEN = os.environ.get("BOT_TOKEN")

# ក្នុង Render Environment Variables ដាក់ ៖
# GEMINI_API_KEY_1=xxx
# GEMINI_API_KEY_2=xxx  (អាច Backup)
# GEMINI_API_KEY_3=xxx  (អាច Backup)
# ...
GEMINI_KEYS = [
    k for k in [
        os.environ.get("GEMINI_API_KEY_1") or os.environ.get("GEMINI_API_KEY"),
        os.environ.get("GEMINI_API_KEY_2"),
        os.environ.get("GEMINI_API_KEY_3"),
        os.environ.get("GEMINI_API_KEY_4"),
        os.environ.get("GEMINI_API_KEY_5"),
    ] if k  # លើក None/empty
]

current_key_index = 0  # ត្រកី Key ត្រូវប្រើប្រាស់

def get_ai_client():
    """Get current active Gemini client"""
    if not GEMINI_KEYS:
        return None
    return genai.Client(api_key=GEMINI_KEYS[current_key_index])

def rotate_key():
    """Switch to next available key"""
    global current_key_index
    current_key_index = (current_key_index + 1) % len(GEMINI_KEYS)
    logging.warning(f"🔄 Rotated to Gemini Key #{current_key_index + 1}")

import time

warn_records = {}
# user_id → list of (timestamp, user_msg_id, bot_msg_id)
user_ask_tracker: dict[int, list[dict]] = {}

RATE_LIMIT = 5        # max questions
RATE_WINDOW = 60      # per 60 seconds

LAZY_REPLIES = [
    "ខ្ជិលឆ្លើយហើយ! 😤 សួរច្រើនពេក ស្ងប់ចិត្តបន្ដិចជាមុន!",
    "ណ្ហា~ ខ្ញុំពុំមែន ChatGPT ឥតគិតថ្លៃ ២៤/៧ ទេ! 😒 សម្រាកបន្ដិច!",
    "OK OK ឈប់សួរ! 🙄 ខ្ញុំក៏ត្រូវការ break ដែរ!",
    "ចុះ... Google ទំនេរជាង 😴 ទៅសួរ Google ចុះ!",
    "AI ក៏នឿយ! 😵 មមាញឹកហើយ ម៉ោះ!",
]

GROUP_CONTEXT = """
អ្នកជា AI Assistant របស់ Community Channel មួយ។
Personality ៖ Professional ប៉ុន្ដែ Fun — ដូចជា Senior ចេះការ ប៉ុន្ដែ Chill។

ក្បួន ៖
- ឆ្លើយ ១-៣ ប្រយោគ ខ្លី ខ្លឹម ចំ
- ប្រើភាសាខ្មែរ ងាយស្រួល (Mix English Tech term បើចាំបាច់)
- Tone: មានទំនុកចិត្ត ប្រាជ្ញា ប៉ុន្ដែ Friendly — អត់ Stiff
- ឧទាហរណ៍ Vibe: "ចំណុចល្អ! ប៉ុន្ដែ Version ថ្មីជាង fix ហើយ 😄"
- ហាម Bullet List វែង ហាម Intro/Outro
- បើ Input ហ្លូ/មិនច្បាស់ → សួរ Clarify ខ្លី ១ ប្រយោគ
"""


async def check_if_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    message = update.message
    if not message or message.chat.type not in ["group", "supergroup"]:
        return False
    if message.sender_chat and message.sender_chat.id == message.chat.id:
        return True
    if message.from_user:
        member = await context.bot.get_chat_member(message.chat.id, message.from_user.id)
        return member.status in ["administrator", "creator"]
    return False

# ------------------------------------------------------------------------------
# 🛡️ ADMIN COMMANDS
# ------------------------------------------------------------------------------

async def cmd_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_if_admin(update, context):
        await update.message.reply_text("❌ មានតែ Admin ទេដែលមានសិទ្ធិប្រើ Command នេះ!")
        return

    target_user = None
    if update.message.reply_to_message:
        target_user = update.message.reply_to_message.from_user
    elif context.args and update.message.mentions:
        target_user = update.message.mentions[0]

    if not target_user:
        await update.message.reply_text("⚠️ សូម Reply លើសារសមាជិក ឬ Mention @username ដើម្បី Ban!")
        return

    try:
        await context.bot.ban_chat_member(update.message.chat.id, target_user.id)
        await update.message.reply_html(f"🚫 បាន Ban សមាជិក {target_user.mention_html()} ចេញពី Group រួចរាល់!")
    except Exception as e:
        await update.message.reply_text(f"❌ មិនអាច Ban បានទេ: {e}")

async def cmd_mute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_if_admin(update, context):
        await update.message.reply_text("❌ មានតែ Admin ទេដែលមានសិទ្ធិប្រើ Command នេះ!")
        return

    target_user = None
    if update.message.reply_to_message:
        target_user = update.message.reply_to_message.from_user
    elif update.message.mentions:
        target_user = update.message.mentions[0]

    if not target_user:
        await update.message.reply_text("⚠️ សូម Reply លើសារ ឬ Mention @username ឧទាហរណ៍: `/mute @user 10m`", parse_mode="Markdown")
        return

    duration_minutes = 10
    for arg in context.args:
        if arg.endswith("m") and arg[:-1].isdigit():
            duration_minutes = int(arg[:-1])

    from datetime import datetime, timedelta
    until_time = datetime.now() + timedelta(minutes=duration_minutes)

    try:
        from telegram import ChatPermissions
        await context.bot.restrict_chat_member(
            update.message.chat.id,
            target_user.id,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=until_time
        )
        await update.message.reply_html(f"🤐 បាន Mute {target_user.mention_html()} ចំនួន {duration_minutes} នាទី!")
    except Exception as e:
        await update.message.reply_text(f"❌ មិនអាច Mute បានទេ: {e}")

async def cmd_warn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_if_admin(update, context):
        await update.message.reply_text("❌ មានតែ Admin ទេដែលមានសិទ្ធិប្រើ Command នេះ!")
        return

    target_user = None
    if update.message.reply_to_message:
        target_user = update.message.reply_to_message.from_user
    elif update.message.mentions:
        target_user = update.message.mentions[0]

    if not target_user:
        await update.message.reply_text("⚠️ សូម Reply លើសារ ឬ Mention @username ដើម្បី Warn!")
        return

    chat_id = update.message.chat.id
    user_id = target_user.id
    key = f"{chat_id}_{user_id}"

    warn_records[key] = warn_records.get(key, 0) + 1
    current_warns = warn_records[key]

    if current_warns >= 3:
        try:
            await context.bot.ban_chat_member(chat_id, user_id)
            warn_records[key] = 0
            await update.message.reply_html(f"🚫 {target_user.mention_html()} ត្រូវបាន Ban ស្វ័យប្រវត្តិដោយសារត្រូវ Warn គ្រប់ ៣ ដង!")
        except Exception as e:
            await update.message.reply_text(f"❌ មិនអាច Auto-Ban បានទេ: {e}")
    else:
        await update.message.reply_html(f"⚠️ {target_user.mention_html()} ត្រូវបានព្រមាន ({current_warns}/3)! ប្រសិនបើគ្រប់ ៣ ដងនឹងត្រូវ Auto-Ban!")

async def cmd_call_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.type not in ["group", "supergroup"]:
        return

    try:
        admins = await context.bot.get_chat_administrators(update.message.chat.id)
        admin_mentions = [admin.user.mention_html() for admin in admins if not admin.user.is_bot]
        mention_text = "🚨 **អាសន្ន! សមាជិកបានហៅ Admin:**\n" + ", ".join(admin_mentions)
        await update.message.reply_html(mention_text)
    except Exception as e:
        await update.message.reply_text(f"❌ មិនអាចហៅ Admin បានទេ: {e}")

# ------------------------------------------------------------------------------
# 🤖 GENERAL HANDLERS
# ------------------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 សួស្តី! ខ្ញុំជា AI Assistant & Admin Bot!\n\n"
        "🛠️ **Admin Commands:**\n"
        "• `/ban @user` — Ban សមាជិក\n"
        "• `/mute @user 10m` — Mute សមាជិក 10 នាទី\n"
        "• `/warn @user` — ព្រមាន (គ្រប់ 3 ដង Auto-Ban)\n"
        "• `/admin` — ហៅ Admin ទាំងអស់\n\n"
        "🤖 Mention Tag @ឈ្មោះខ្ញុំ ដើម្បីសួរ AI បាន!"
    )

async def welcome_new_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    for member in update.message.new_chat_members:
        await update.message.reply_html(f"👋 ស្វាគមន៍មកកាន់ Group ពួកយើង, {member.mention_html()}!")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    if not message:
        return

    text_content = message.text or message.caption or ""
    chat_type = message.chat.type
    bot_username = context.bot.username

    # ── Anti-Spam: Groups only ────────────────────────────────────────────────
    if chat_type in ["group", "supergroup"]:
        is_admin = await check_if_admin(update, context)

        if not is_admin:
            user_mention = message.from_user.mention_html() if message.from_user else "សមាជិក"
            deleted = False

            # 1️⃣ Block dangerous file types (exe, rar, zip, pdf, apk, bat, etc.)
            BLOCKED_EXTENSIONS = {
                # Executables
                "exe", "com", "msi", "dmg", "app", "deb", "rpm",
                # Scripts
                "bat", "cmd", "sh", "ps1", "vbs", "vbe", "js", "jse",
                "wsf", "wsh", "hta", "scr", "pif", "lnk", "reg",
                # Archives
                "rar", "zip", "7z", "tar", "gz", "bz2", "xz", "cab",
                # Mobile
                "apk", "ipa", "xapk",
                # Java
                "jar", "class",
                # System/Library
                "dll", "sys", "drv", "so", "dylib",
                # Documents (often used for macro attacks)
                "pdf", "doc", "docx", "docm",
                "xls", "xlsx", "xlsm",
                "ppt", "pptx", "pptm",
                # Media
                "mp3", "mp4", "mkv", "avi", "mov", "flv", "wmv",
            }
            if message.document:
                file_name = (message.document.file_name or "").lower()
                ext = file_name.rsplit(".", 1)[-1] if "." in file_name else ""
                if ext in BLOCKED_EXTENSIONS:
                    try:
                        await message.delete()
                        await message.chat.send_message(
                            f"🚫 {user_mention} ហាមផ្ញើ File <b>.{ext}</b> ក្នុង Group!",
                            parse_mode="HTML"
                        )
                        deleted = True
                    except Exception as e:
                        logging.error(f"Failed to delete file: {e}")

            # 2️⃣ Block spam links (http, t.me, @username) — skip if already deleted
            if not deleted and text_content:
                clean_text = text_content.replace(f"@{bot_username}", "") if bot_username else text_content
                # Match URLs and @mentions but NOT the bot itself
                if re.search(r'(https?://\S+|t\.me/\S+|@[a-zA-Z0-9_]{5,})', clean_text):
                    try:
                        await message.delete()
                        await message.chat.send_message(
                            f"⚠️ {user_mention} ហាមសមាជិកធម្មតាផ្ញើ Link/Username ក្នុង Group!",
                            parse_mode="HTML"
                        )
                        return
                    except Exception as e:
                        logging.error(f"Failed to delete link: {e}")

            if deleted:
                return

    # ── AI Chat ───────────────────────────────────────────────────────────────
    is_private = chat_type == "private"
    is_mentioned = bot_username and text_content and f"@{bot_username}" in text_content

    if is_private or is_mentioned:
        if not GEMINI_KEYS:
            await message.reply_text("❌ សូមទោស! មិនទាន់បានកំណត់ GEMINI_API_KEY ទេ។")
            return

        # ── Rate limit check ──────────────────────────────────────────────────
        user_id = message.from_user.id if message.from_user else 0
        now = time.time()
        history = user_ask_tracker.get(user_id, [])
        # Keep only entries within the window
        history = [e for e in history if now - e["ts"] < RATE_WINDOW]
        # Add current message
        history.append({"ts": now, "user_msg_id": message.message_id, "bot_msg_id": None})
        user_ask_tracker[user_id] = history

        if len(history) > RATE_LIMIT:
            import random
            chat_id = message.chat.id
            # Delete ALL tracked user messages + bot replies
            for entry in history:
                try:
                    await context.bot.delete_message(chat_id, entry["user_msg_id"])
                except Exception:
                    pass
                if entry["bot_msg_id"]:
                    try:
                        await context.bot.delete_message(chat_id, entry["bot_msg_id"])
                    except Exception:
                        pass
            # Reset tracker
            user_ask_tracker[user_id] = []
            await message.chat.send_message(
                f"⚠️ {message.from_user.mention_html() if message.from_user else 'សមាជិក'} {random.choice(LAZY_REPLIES)}",
                parse_mode="HTML"
            )
            return
        # ─────────────────────────────────────────────────────────────────────

        prompt = text_content.replace(f"@{bot_username}", "").strip() if is_mentioned else text_content

        try:
            # ── ១. Reply ភ្លាមៗ ជាមុន ─────────────────────────────────────────
            placeholder = await message.reply_text("🤔...")

            # ── ២. ហៅ Gemini API — Try Key ទាំងអស់ ────────────────────────────
            response = None
            last_error = None
            total_keys = len(GEMINI_KEYS)

            for attempt in range(total_keys):
                try:
                    client = get_ai_client()
                    if not client:
                        break
                    response = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=GROUP_CONTEXT,
                            max_output_tokens=500,  # ខ្មែរ ១ អក្សរ = ច្រើន Token → ត្រូវការ 500+
                        )
                    )
                    break  # ✅ Success!

                except Exception as e:
                    last_error = e
                    logging.warning(f"Key #{current_key_index+1} failed: {e}")
                    # Rotate to next key and try again (any error)
                    if total_keys > 1:
                        rotate_key()

            if not response:
                err_msg = str(last_error)[:80] if last_error else "No keys"
                logging.error(f"All keys failed: {err_msg}")
                await placeholder.edit_text(f"❌ AI បរាជ័យ! ({err_msg})")
                return

            # ── ៣. Edit + Track bot_msg_id ──────────────────────────────────────
            await placeholder.edit_text(response.text)
            for entry in user_ask_tracker.get(user_id, []):
                if entry["user_msg_id"] == message.message_id:
                    entry["bot_msg_id"] = placeholder.message_id
                    break

        except Exception as e:
            logging.error(f"Unexpected error: {e}")
            try:
                await placeholder.edit_text("❌ Error!")
            except Exception:
                pass


def main():
    # Explicitly set event loop for Python 3.14+ compatibility on Render
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    print("🤖 Starting Bot...")
    app = Application.builder().token(BOT_TOKEN).build()

    # Commands
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("ban", cmd_ban))
    app.add_handler(CommandHandler("mute", cmd_mute))
    app.add_handler(CommandHandler("warn", cmd_warn))
    app.add_handler(CommandHandler("admin", cmd_call_admin))

    # Handlers
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_member))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, handle_message))

    print("✅ Bot is running...")
    app.run_polling(poll_interval=1.0)

if __name__ == "__main__":
    main()
