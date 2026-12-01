import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand
from app.config import settings
from app.handlers import router, _acc_summary
from app.database import init_db
from app import report_engine as re_eng

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("koap-unified")


async def set_bot_commands(bot: Bot):
    cmds = [
        BotCommand(command="start", description="Main Control Panel"),
        BotCommand(command="commands", description="Command စာရင်းအားလုံးကြည့်ရန်"),
        BotCommand(command="addaccount", description="Phone OTP ဖြင့် Account ထည့်ရန်"),
        BotCommand(command="accounts", description="Saved Account များကြည့်ရန်"),
        BotCommand(command="remove", description="Account ဖျက်ရန် (/remove ID)"),
        BotCommand(command="joinall", description="Account အားလုံး VC ဝင်ရန် (/joinall LINK)"),
        BotCommand(command="leaveall", description="Account အားလုံး VC မှ ပြန်ဆင်းရန်"),
        BotCommand(command="leavevc", description="Account တစ်ခုချင်း VC မှ ဆင်းရန် (/leavevc ID)"),
        BotCommand(command="vcstatus", description="VC ထဲ ဝင်ထားသော Account များကြည့်ရန်"),
        BotCommand(command="report", description="Report Engine Panel ဖွင့်ရန်"),
        BotCommand(command="stopreport", description="Report Engine ရပ်တန့်ရန်"),
        BotCommand(command="cancel", description="လက်ရှိ Flow ပယ်ဖျက်ရန်"),
    ]
    try:
        await bot.set_my_commands(cmds)
    except Exception as exc:
        log.warning("Failed to set bot commands: %s", exc)


async def main():
    if not settings.bot_token:
        raise RuntimeError("Set BOT_TOKEN in hosting environment.")
    await init_db()
    scanned = await re_eng.run_startup_scan(remove_dead=False)
    _acc_summary.update(scanned)
    bot = Bot(settings.bot_token)
    await set_bot_commands(bot)
    dp = Dispatcher()
    dp.include_router(router)
    log.info("KOAP Unified Bot v2 started")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
