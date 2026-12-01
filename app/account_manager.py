from pyrogram import Client
from pyrogram.errors import SessionPasswordNeeded, PhoneCodeInvalid, PhoneCodeExpired
from app.config import settings
from app import database
from app.security import encrypt_session, decrypt_session

_pending = {}

def _check_api():
    if not settings.api_id or not settings.api_hash:
        raise RuntimeError("API_ID and API_HASH must be configured in hosting environment.")

async def begin_login(user_id: int, phone: str):
    _check_api()
    client = Client(
        name=f"login_{user_id}",
        api_id=settings.api_id,
        api_hash=settings.api_hash,
        in_memory=True,
        no_updates=True,
    )
    await client.connect()
    sent = await client.send_code(phone)
    _pending[user_id] = {
        "client": client,
        "phone": phone,
        "phone_code_hash": sent.phone_code_hash,
        "step": "code",
    }
    return sent

async def submit_code(user_id: int, code: str):
    item = _pending.get(user_id)
    if not item:
        raise RuntimeError("Login session expired. Start /addaccount again.")
    try:
        await item["client"].sign_in(
            item["phone"], item["phone_code_hash"], code.strip().replace(" ", "")
        )
    except SessionPasswordNeeded:
        item["step"] = "password"
        return "PASSWORD_REQUIRED"
    except (PhoneCodeInvalid, PhoneCodeExpired):
        raise
    return await _finish_login(user_id)

async def submit_password(user_id: int, password: str):
    item = _pending.get(user_id)
    if not item or item.get("step") != "password":
        raise RuntimeError("No 2FA password step is pending.")
    await item["client"].check_password(password)
    return await _finish_login(user_id)

async def _finish_login(user_id: int):
    item = _pending.pop(user_id)
    session = await item["client"].export_session_string()
    await item["client"].disconnect()
    await database.save_account(item["phone"], encrypt_session(session))
    existing_json = database.load_json_sessions()
    if session not in existing_json:
        existing_json.append(session)
        database.save_json_sessions(existing_json, phone=item["phone"])
    return item["phone"]

async def close_pending(user_id: int):
    item = _pending.pop(user_id, None)
    if item:
        try:
            await item["client"].disconnect()
        except Exception:
            pass

async def load_client(account_id: int):
    row = await database.get_account(account_id)
    if not row:
        raise RuntimeError("Account not found.")
    _, phone, encrypted = row
    client = Client(
        name=f"koap_{account_id}",
        api_id=settings.api_id,
        api_hash=settings.api_hash,
        session_string=decrypt_session(encrypted),
        in_memory=True,
        no_updates=True,
    )
    await client.start()
    return phone, client
