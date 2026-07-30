import os
import logging
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

# Logging setup
logging.basicConfig(level=logging.INFO)

# Get token from Railway variables
BOT_TOKEN = os.environ["8860440489:AAEGTVotwlkuWE56ghRnIN8jch1cEiU1c4Y"]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("👋 សួស្តី JBlack! Bot ដើរ 24/7 លើ Railway ហើយ! 🚀")

async def echo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"🤖 អ្នកបានផ្ញើ៖ {update.message.text}")

if __name__ == "__main__":
    print("🤖 Bot is starting up...")
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo))
    
    # Run bot using polling (No webhook needed!)
    app.run_polling()
