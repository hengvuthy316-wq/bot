import os
import re
import logging
from google import genai
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

ai_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 សួស្តី! ខ្ញុំជា AI Assistant & Group Admin Bot!\n\n"
        "🤖 អាចសួរសំណួរខ្ញុំបាន ខ្ញុំនឹងប្រើ Gemini AI ឆ្លើយជូន!\n"
        "🛡️ ខ្ញុំចាំជួយ Admin លុប Spam Link (ទាំងក្នុងអត្ថបទ និងក្នុង File/Caption) របស់សមាជិកធម្មតា។"
    )

async def welcome_new_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    for member in update.message.new_chat_members:
        welcome_text = f"👋 ស្វាគមន៍មកកាន់ Group ពួកយើង, {member.mention_html()}!"
        await update.message.reply_html(welcome_text)

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    if not message:
        return

    # យកអត្ថបទចេញពី Message ធម្មតា ឬ ពី Caption របស់ File/Photo/Video
    text_content = message.text or message.caption or ""
    chat_type = message.chat.type

    # --- Feature A: Anti-Spam Link in Groups (Excluding Admins) ---
    if chat_type in ["group", "supergroup"]:
        is_admin = False

        # 1. បើផ្ញើក្នុងនាម Group ឬ Anonymous Admin
        if message.sender_chat and message.sender_chat.id == message.chat.id:
            is_admin = True
        # 2. បើផ្ញើក្នុងនាម Account ផ្ទាល់ខ្លួន -> ឆែកមើល Status Admin
        elif message.from_user:
            try:
                member = await context.bot.get_chat_member(message.chat.id, message.from_user.id)
                if member.status in ["administrator", "creator"]:
                    is_admin = True
            except Exception as e:
                logging.error(f"Error checking admin status: {e}")

        # 3. បើ "មិនមែនជា Admin" ហើយមាន Link (ក្នុង Text ឬ File Caption) -> DELETE ភ្លាម!
        if not is_admin and text_content:
            if re.search(r'(https?://\S+|t\.me/\S+|\b[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b|@[a-zA-Z0-9_]{5,})', text_content):
                try:
                    await message.delete()
                    user_mention = message.from_user.mention_html() if message.from_user else "សមាជិក"
                    warning = await message.chat.send_message(
                        f"⚠️ {user_mention} ហាមសមាជិកធម្មតាផ្ញើ Link Spam (ក្នុងអត្ថបទ ឬជាមួយ File) ក្នុង Group នេះ!",
                        parse_mode="HTML"
                    )
                    return
                except Exception as e:
                    logging.error(f"Failed to delete spam link/file: {e}")

    # --- Feature B: AI Assistant with Gemini ---
    is_private = chat_type == "private"
    is_mentioned = context.bot.username and text_content and f"@{context.bot.username}" in text_content

    if is_private or is_mentioned:
        if not ai_client:
            await message.reply_text("❌ សូមទោស! មិនទាន់បានកំណត់ GEMINI_API_KEY ទេ។")
            return

        prompt = text_content.replace(f"@{context.bot.username}", "").strip() if is_mentioned else text_content

        try:
            await message.chat.send_action(action="typing")
            response = ai_client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt
            )
            await message.reply_text(response.text)
        except Exception as e:
            logging.error(f"Gemini Error: {e}")
            await message.reply_text("❌ មានបញ្ហាក្នុងការភ្ជាប់ទៅកាន់ AI!")

def main():
    print("🤖 Starting Bot...")
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_member))
    
    # ទទួល Message គ្រប់ប្រភេទ (Text, Document, Photo, Video...)
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, handle_message))

    print("✅ Bot is running...")
    app.run_polling(poll_interval=1.0)

if __name__ == "__main__":
    main()
