import os
from pyrogram.errors import UserAlreadyParticipant
from pytgcalls import PyTgCalls
from pytgcalls.types import MediaStream
from app.config import settings
from app import database
from app.account_manager import load_client

# Active VC sessions: account_id -> {"phone": str, "client": Client, "calls": PyTgCalls, "chat_id": int, "chat_title": str}
_active_vc: dict[int, dict] = {}


async def _mute_participant(calls: PyTgCalls, chat_id: int) -> None:
    """Mute the joined account in the voice chat so it stays silent/muted."""
    for method_name in ("mute_stream", "mute"):
        method = getattr(calls, method_name, None)
        if callable(method):
            try:
                await method(chat_id)
                return
            except Exception:
                pass


async def _stop_single_vc(account_id: int, leave_chat: bool = False) -> tuple[str, str]:
    entry = _active_vc.pop(account_id, None)
    if not entry:
        return f"ID {account_id}", "NOT_IN_VC"

    phone = entry.get("phone", f"ID {account_id}")
    calls = entry.get("calls")
    client = entry.get("client")
    chat_id = entry.get("chat_id")
    errors = []

    if calls and chat_id is not None:
        try:
            await calls.leave_call(chat_id)
        except Exception:
            pass
    if calls:
        try:
            await calls.stop()
        except Exception as exc:
            errors.append(f"calls:{type(exc).__name__}")

    if leave_chat and client and chat_id is not None:
        try:
            await client.leave_chat(chat_id)
        except Exception as exc:
            errors.append(f"chat:{type(exc).__name__}")

    if client:
        try:
            await client.stop()
        except Exception:
            pass

    if errors:
        return phone, f"LEFT_VC (warn: {', '.join(errors)})"
    return phone, "LEFT_VC_AND_GROUP" if leave_chat else "LEFT_VC"


async def join_all_accounts(invite_link: str):
    if not os.path.isfile(settings.silence_file):
        raise RuntimeError(
            f"Audio source not found: {settings.silence_file}. "
            "Upload a valid OGG/Opus silence file and set SILENCE_FILE."
        )
    rows = await database.list_accounts()
    if not rows:
        raise RuntimeError("No accounts saved in SQLite database.")

    results = []
    for account_id, phone, _created in rows:
        if account_id in _active_vc:
            await _stop_single_vc(account_id, leave_chat=False)

        client = None
        calls = None
        try:
            _phone, client = await load_client(account_id)
            try:
                chat = await client.join_chat(invite_link)
            except UserAlreadyParticipant:
                chat = await client.get_chat(invite_link)

            calls = PyTgCalls(client)
            await calls.start()
            await calls.play(chat.id, MediaStream(settings.silence_file))
            await _mute_participant(calls, chat.id)

            _active_vc[account_id] = {
                "phone": phone,
                "client": client,
                "calls": calls,
                "chat_id": chat.id,
                "chat_title": getattr(chat, "title", None) or str(chat.id),
            }
            results.append((phone, f"JOINED ({_active_vc[account_id]['chat_title']})"))
        except Exception as exc:
            results.append((phone, f"FAILED: {type(exc).__name__}: {exc}"))
            if calls:
                try:
                    await calls.stop()
                except Exception:
                    pass
            if client:
                try:
                    await client.stop()
                except Exception:
                    pass
    return results


async def leave_all_accounts(leave_chat: bool = False):
    if not _active_vc:
        return []
    account_ids = list(_active_vc.keys())
    results = []
    for account_id in account_ids:
        phone, status = await _stop_single_vc(account_id, leave_chat=leave_chat)
        results.append((phone, status))
    return results


async def leave_single_account(account_id: int, leave_chat: bool = False):
    return await _stop_single_vc(account_id, leave_chat=leave_chat)


def list_active_vc() -> list[dict]:
    items = []
    for acc_id, info in _active_vc.items():
        items.append({
            "id": acc_id,
            "phone": info.get("phone"),
            "chat_id": info.get("chat_id"),
            "chat_title": info.get("chat_title"),
        })
    return items
