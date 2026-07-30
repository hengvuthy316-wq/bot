"""
╔══════════════════════════════════════════════════════╗
║   Telegram Bot Template — Webhook Edition            ║
║   Built for: Bot Hosting Platform                    ║
║   Engine: FastAPI + python-telegram-bot              ║
╚══════════════════════════════════════════════════════╝

HOW IT WORKS:
  Telegram → HTTPS Webhook → This FastAPI server → Respond
  No polling loop = zero wasted CPU on Railway free tier
"""

import os
import logging
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)
import uvicorn

# ── Logging setup ──────────────────────────────────────────────────────────────
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)

# ── Environment Variables (set these in Railway dashboard) ─────────────────────
BOT_TOKEN   = os.environ["BOT_TOKEN"]         # from @BotFather
WEBHOOK_URL = os.environ["WEBHOOK_URL"]       # e.g. https://yourapp.up.railway.app
PORT        = int(os.environ.get("PORT", 8000))  # Railway injects this automatically

# ── Build the bot application ──────────────────────────────────────────────────
bot_app = Application.builder().token(BOT_TOKEN).build()


# ══════════════════════════════════════════════════════════════════════════════
#  HANDLERS — Add your custom logic below
# ══════════════════════════════════════════════════════════════════════════════

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Welcome message with inline keyboard"""
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📖 Help", callback_data="help"),
            InlineKeyboardButton("ℹ️ About", callback_data="about"),
        ]
    ])
    await update.message.reply_text(
        "👋 *Hello! I'm alive and running!*\n\n"
        "I'm hosted on a free Railway server.\n"
        "Use /help to see what I can do.",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Help command"""
    help_text = (
        "🛠 *Available Commands:*\n\n"
        "/start — Welcome message\n"
        "/help  — Show this menu\n"
        "/ping  — Check if bot is alive\n\n"
        "💬 Send any text → I'll echo it back!"
    )
    await update.message.reply_text(help_text, parse_mode="Markdown")


async def cmd_ping(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Simple health check command"""
    await update.message.reply_text("🏓 Pong! Bot is running perfectly.")


async def echo_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Echo back any text message (customize this!)"""
    user_text = update.message.text
    user_name = update.effective_user.first_name

    await update.message.reply_text(
        f"📨 *{user_name}* said:\n`{user_text}`",
        parse_mode="Markdown",
    )


async def handle_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Handle inline keyboard button presses"""
    query = update.callback_query
    await query.answer()  # must acknowledge the callback

    if query.data == "help":
        await query.edit_message_text(
            "🛠 *Commands:* /start /help /ping",
            parse_mode="Markdown",
        )
    elif query.data == "about":
        await query.edit_message_text(
            "🤖 Built with python-telegram-bot\n"
            "🚀 Hosted free on Railway",
        )


# ── Register all handlers ──────────────────────────────────────────────────────
bot_app.add_handler(CommandHandler("start", cmd_start))
bot_app.add_handler(CommandHandler("help", cmd_help))
bot_app.add_handler(CommandHandler("ping", cmd_ping))
bot_app.add_handler(CallbackQueryHandler(handle_button))
bot_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo_message))


# ══════════════════════════════════════════════════════════════════════════════
#  FASTAPI WEB SERVER — handles incoming webhook requests from Telegram
# ══════════════════════════════════════════════════════════════════════════════

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup & shutdown lifecycle"""
    # ── STARTUP ───────────────────────────────────────────────────────────────
    await bot_app.initialize()
    webhook_endpoint = f"{WEBHOOK_URL}/webhook"
    await bot_app.bot.set_webhook(
        url=webhook_endpoint,
        allowed_updates=Update.ALL_TYPES,
    )
    log.info(f"✅ Webhook registered: {webhook_endpoint}")
    await bot_app.start()

    yield  # app is running here

    # ── SHUTDOWN ──────────────────────────────────────────────────────────────
    await bot_app.stop()
    await bot_app.bot.delete_webhook()
    log.info("🛑 Bot stopped, webhook removed.")


web = FastAPI(lifespan=lifespan, title="Telegram Bot Webhook Server")


@web.post("/webhook")
async def telegram_webhook(request: Request):
    """
    Telegram calls this endpoint every time a user sends a message.
    We parse the update and pass it to the bot application.
    """
    try:
        data = await request.json()
        update = Update.de_json(data, bot_app.bot)
        await bot_app.process_update(update)
        return Response(status_code=200)
    except Exception as e:
        log.error(f"Webhook error: {e}")
        return Response(status_code=500)


@web.get("/health")
async def health_check():
    """Railway uses this to verify the service is alive"""
    return {"status": "ok", "bot": "running"}


@web.get("/")
async def root():
    return {"message": "Bot server is running!", "webhook": f"{WEBHOOK_URL}/webhook"}


# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    log.info(f"🚀 Starting bot server on port {PORT}")
    uvicorn.run(web, host="0.0.0.0", port=PORT)
