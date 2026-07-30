import os
import re
import logging
from datetime import datetime, timedelta
from google import genai
from google.genai import types
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

ai_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

# រក្សាទុកចំនួន Warn របស់សមាជិក (In-memory storage)
warn_records = {}

GROUP_CONTEXT = """
អ្នកគឺជា AI ជំនួយការផ្លូវការរបស់ Group Telegram នេះ!
- ឆ្លើយតបជាភាសាខ្មែរ គួរសម ត្រឹមត្រូវ និងទាក់ទងនឹងប្រធានបទ Group!
"""

# Helper function ឆែក Admin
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

# 1. /ban @username (ឬ Reply លើសារគេ)
async def cmd_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_if_admin(update, context):
        await update.message.reply_text("❌ មានតែ Admin ទេដែលមានសិទ្ធិប្រើ Command នេះ!")
        return

    target_user = None
    if update.message.reply_to_message:
        target_user = update.message.reply_to_message.from_user
    elif context.args:
        target_user = update.message.mentions[0] if update.message.mentions else None

    if not target_user:
        await update.message.reply_text("⚠️ សូម Reply លើសារសមាជិក ឬ Mention @username ដើម្បី Ban!")
        return

    try:
        await context.bot.ban_chat_member(update.message.chat.id, target_user.id)
        await update.message.reply_html(f"🚫 បាន Ban សមាជិក {target_user.mention_html()} ចេញពី Group រួចរាល់!")
    except Exception as e:
        await update.message.reply_text(f"❌ មិនអាច Ban បានទេ: {e}")

# 2. /mute @username 10m (ឬ Reply លើសារគេ)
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

    # កំណត់រយះពេល Mute (Default 10 នាទី)
    duration_minutes = 10
    for arg in context.args:
        if arg.endswith("m") and arg[:-1].isdigit():
            duration_minutes = int(arg[:-1])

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

# 3. /warn @username (គ្រប់ ៣ ដង Auto-Ban)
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

# 4. /admin (ហៅ Admin ទាំងអស់មកជួយ)
async def cmd_call_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.type not in ["group", "supergroup"]:
        return

    try:
        admins = await context.bot.get_chat_administrators(update.message.chat.id)
        admin_mentions = []
        for admin in admins:
            if not admin.user.is_bot:
                admin_mentions.append(admin.user.mention_html())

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

    # Anti-Spam Link for Members
    if chat_type in ["group", "supergroup"]:
        is_admin = await check_if_admin(update, context)
        if not is_admin and text_content:
            clean_text = text_content.replace(f"@{bot_username}", "") if bot_username else text_content
            if re.search(r'(https?://\S+|t\.me/\S+|\b[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b|@[a-zA-Z0-9_]{5,})', clean_text):
                try:
                    await message.delete()
                    user_mention = message.from_user.mention_html() if message.from_user else "សមាជិក"
                    await message.chat.send_message(f"⚠️ {user_mention} ហាមសមាជិកធម្មតាផ្ញើ Link Spam!", parse_mode="HTML")
                    return
                except Exception as e:
                    logging.error(f"Failed to delete link: {e}")

    # AI Chat
    is_private = chat_type == "private"
    is_mentioned = bot_username and text_content and f"@{bot_username}" in text_content

    if is_private or is_mentioned:
        if not ai_client:
            await message.reply_text("❌ សូមទោស! មិនទាន់បានកំណត់ GEMINI_API_KEY ទេ។")
            return

        prompt = text_content.replace(f"@{bot_username}", "").strip() if is_mentioned else text_content

        try:
            await message.chat.send_action(action="typing")
            response = ai_client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(system_instruction=GROUP_CONTEXT)
            )
            await message.reply_text(response.text)
        except Exception as e:
            logging.error(f"Gemini Error: {e}")
            await message.reply_text("❌ មានបញ្ហាក្នុងការភ្ជាប់ទៅកាន់ AI!")

def main():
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
