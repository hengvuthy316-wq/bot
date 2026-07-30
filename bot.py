import os
import re
import logging
from google import genai
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# Logging setup
logging.basicConfig(level=logging.INFO)

# Get Tokens from Railway Environment Variables
BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

# Setup Gemini AI Client
ai_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

# 1. Command /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 សួស្តី! ខ្ញុំជា AI Assistant & Group Admin Bot!\n\n"
        "🤖 អាចសួរសំណួរខ្ញុំបាន ខ្ញុំនឹងប្រើ Gemini AI ឆ្លើយជូន!\n"
        "🛡️ ខ្ញុំក៏ចាំជួយ Admin លុប Spam Link ក្នុង Group ផងដែរ។"
    )

# 2. Group Welcome Message for New Members
async def welcome_new_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    for member in update.message.new_chat_members:
        welcome_text = f"👋 ស្វាគមន៍មកកាន់ Group ពួកយើង, {member.mention_html()}!"
        await update.message.reply_html(welcome_text)

# 3. Handle Messages (AI Chat + Anti-Spam Link)
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    if not message or not message.text:
        return

    text = message.text
    chat_type = message.chat.type

    # --- Feature A: Anti-Spam Link in Groups ---
    if chat_type in ["group", "supergroup"]:
        # Regex to detect links (http, https, t.me)
        if re.search(r'(https?://\S+|t\.me/\S+)', text):
            try:
                await message.delete()
                warning = await message.chat.send_message(
                    f"⚠️ {message.from_user.mention_html()} ហាមផ្ញើ Link Spam ក្នុង Group នេះ!",
                    parse_mode="HTML"
                )
                return
            except Exception as e:
                logging.error(f"Failed to delete spam link: {e}")

    # --- Feature B: AI Assistant with Gemini ---
    # Reply if Private Chat OR if Mentioned in Group
    is_private = chat_type == "private"
    is_mentioned = context.bot.username and f"@{context.bot.username}" in text

    if is_private or is_mentioned:
        if not ai_client:
            await message.reply_text("❌ សូមទោស! មិនទាន់បានកំណត់ GEMINI_API_KEY ទេ។")
            return

        # Clean prompt text if mentioned
        prompt = text.replace(f"@{context.bot.username}", "").strip() if is_mentioned else text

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
    print("🤖 Starting AI Assistant & Admin Bot...")
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_member))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("✅ Bot is running...")
    app.run_polling(poll_interval=1.0)

if __name__ == "__main__":
    main()
