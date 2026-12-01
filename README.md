# KOAP Unified Bot v2 (VC Manager + Report Engine)

Merged repository combining `KOAP-VC-BOT-main` (aiogram v3 + Pyrogram + PyTgCalls) and `XwFz5.py` (Telethon multi-session report engine + Yandex SMTP mail), including VC leave controls.

## Commands
- `/start` — Main control panel
- `/commands` — Full command list
- `/addaccount` — Add Telegram account via Phone OTP / 2FA
- `/accounts` — List saved accounts
- `/remove ID` — Remove account by ID
- `/joinall LINK` — Join all saved accounts into a group voice chat
- `/leaveall` — Make all active accounts leave voice chat (use `/leaveall group` to also leave the group)
- `/leavevc ID` — Make a single account leave voice chat (use `/leavevc ID group` to also leave the group)
- `/vcstatus` — View accounts currently in voice chat
- `/report` — Open Report Engine console
- `/stopreport` — Stop running report engine
- `/cancel` — Cancel current input flow
