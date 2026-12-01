import os
import json
import random
import asyncio
import re
import time
import logging
import smtplib
from email.message import EmailMessage
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.functions.messages import (
    ReportRequest as TLReportRequest,
    ImportChatInviteRequest,
    CheckChatInviteRequest,
)
from telethon.tl.functions.channels import JoinChannelRequest
from telethon.tl.types import User, Channel, Chat
from telethon.errors import (
    FloodWaitError,
    UserAlreadyParticipantError,
    RPCError,
)
from telethon.network.connection import ConnectionTcpFull
from colorama import init, Fore, Style
from app.config import settings
from app import database

init(autoreset=True)
logging.getLogger("telethon").setLevel(logging.CRITICAL)
logging.getLogger("asyncio").setLevel(logging.CRITICAL)

TOOL_NAME = "XW TOOL V5"
API_ID = settings.api_id
API_HASH = settings.api_hash
DB_PATH = settings.json_db_path
BACKUP_DB_PATH = settings.backup_db_path
LOG_FILE_PATH = settings.log_file_path

CHECK_CONCURRENCY = settings.check_concurrency
MAX_REPORT_WORKERS = settings.max_report_workers
MAIL_INTERVAL_SECONDS = settings.mail_interval_seconds

DEFAULT_MIN_DELAY = settings.default_min_delay
DEFAULT_MAX_DELAY = settings.default_max_delay

YANDEX_MAIL = settings.yandex_mail
YANDEX_APP_PASSWORD = settings.yandex_app_password
YANDEX_TO_EMAIL = settings.yandex_to_email
YANDEX_SMTP_HOST = "smtp.yandex.com"
YANDEX_SMTP_PORT = 465

DEVICES = [
    {"model": "iPhone 16 Pro Max", "system": "iOS 18.1"},
    {"model": "Samsung Galaxy S24 Ultra", "system": "Android 14"},
    {"model": "Google Pixel 9 Pro", "system": "Android 15"},
    {"model": "Telegram Desktop", "system": "Windows 11"},
]

REPORT_TEMPLATES = {
    "scam": (
        "This Telegram entity/account is actively engaging in deceptive financial/crypto fraud, "
        "impersonation, and misleading schemes targeting users. Direct details are provided "
        "for trust and safety review of ongoing fraudulent solicitation and unauthorized use of "
        "third-party names or branding. Please review and take prompt moderation action."
    ),
    "child": (
        "This Telegram entity/account contains severe content involving minors or child safety "
        "violations. Details are included for immediate trust and safety review. Please "
        "investigate the reported account and activity urgently and apply full enforcement "
        "measures in accordance with Telegram Terms of Service."
    ),
    "spam": (
        "This Telegram account/entity is conducting automated bulk unsolicited promotions, "
        "repetitive spam flooding, and deceptive links across chats. The reported activity "
        "demonstrates repeated distribution of unwanted commercial/external content. Please review "
        "and restrict this entity to protect users from spam and abusive automation."
    ),
    "other": (
        "This Telegram account/entity has violated platform rules through harmful, abusive, or "
        "non-consensual behavior as submitted in this report. Please examine the reported "
        "account and take appropriate enforcement action against the entity responsible for "
        "distributing this material."
    ),
}

CATEGORY_KEYWORDS = {
    "child": ["child", "abuse", "csam", "minor", "kid", "underage", "exploitation", "predator", "grooming", "youth"],
    "scam": ["scam", "fraud", "phish", "fake", "giveaway", "crypto", "invest", "money", "impersonat", "scheme", "ponzi", "wallet"],
    "violence": ["violence", "gore", "terror", "harm", "threat", "attack", "extrem", "self-harm", "suicide", "assault", "weapon"],
    "porn": ["porn", "adult", "sex", "nsfw", "erotic", "nude", "explicit", "xxx", "fetish"],
    "illegal": ["drug", "illegal", "goods", "weapon", "counterfeit", "narcotic", "sale", "substance", "traffick", "stolen", "hack"],
    "privacy": ["privacy", "personal", "data", "dox", "phone", "address", "leak", "private", "info", "photo", "image"],
    "fake": ["fake", "imperson", "identity", "pretend", "account", "clone", "bot", "channel", "name"],
    "spam": ["spam", "unwanted", "promo", "ad", "bulk", "flood", "commercial", "link", "invite"],
    "other": ["other", "harass", "hate", "copyright", "ip", "defam", "bully", "abuse"],
}


def write_file_log(plain_line: str):
    try:
        folder = os.path.dirname(LOG_FILE_PATH) or "."
        os.makedirs(folder, exist_ok=True)
        with open(LOG_FILE_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {plain_line}\n")
    except Exception:
        pass


def push_log(stats, msg):
    ts = time.strftime("%H:%M:%S")
    formatted = f"{Fore.LIGHTBLACK_EX}[{ts}]{Style.RESET_ALL} {msg}"
    stats["logs"].append(formatted)
    if len(stats["logs"]) > 150:
        stats["logs"] = stats["logs"][-150:]
    plain = re.sub(r"\x1b\[[0-9;]*m", "", msg)
    write_file_log(plain)


def _send_yandex_email_sync(subject: str, body: str) -> tuple[bool, str]:
    if not YANDEX_MAIL or not YANDEX_APP_PASSWORD:
        return False, "SKIPPED (YANDEX_MAIL / YANDEX_APP_PASSWORD not set)"
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = YANDEX_MAIL
        msg["To"] = YANDEX_TO_EMAIL
        msg.set_content(body)

        with smtplib.SMTP_SSL(YANDEX_SMTP_HOST, YANDEX_SMTP_PORT, timeout=20) as server:
            server.login(YANDEX_MAIL, YANDEX_APP_PASSWORD)
            refused = server.send_message(msg)

        if refused:
            return False, f"Refused by recipient server: {refused}"
        return True, f"SENT ({YANDEX_MAIL} -> {YANDEX_TO_EMAIL})"
    except smtplib.SMTPAuthenticationError:
        return False, "AUTH FAILED (Yandex App Password invalid)"
    except smtplib.SMTPConnectError:
        return False, "CONNECT FAILED (Cannot reach smtp.yandex.com:465)"
    except smtplib.SMTPResponseException as e:
        return False, f"SMTP {e.smtp_code}: {e.smtp_error.decode(errors='ignore') if isinstance(e.smtp_error, bytes) else e.smtp_error}"
    except Exception as e:
        return False, f"ERR ({type(e).__name__}: {e})"


async def send_yandex_report(subject: str, body: str, stats: dict | None = None) -> tuple[bool, str]:
    if stats is not None:
        stats["mail_status"] = f"Sending ({time.strftime('%H:%M:%S')})..."
        push_log(stats, f"{Fore.CYAN}[MAIL] Dispatching report via {YANDEX_MAIL}...")
    else:
        write_file_log(f"[MAIL] Dispatching report via {YANDEX_MAIL}...")

    ok, info = await asyncio.to_thread(_send_yandex_email_sync, subject, body)

    if stats is not None:
        stats["mail_count"] = stats.get("mail_count", 0) + (1 if ok else 0)
        if ok:
            stats["mail_status"] = f"OK #{stats['mail_count']} ({time.strftime('%H:%M:%S')})"
            push_log(stats, f"{Fore.GREEN}[MAIL OK] {info}")
        else:
            stats["mail_status"] = f"FAIL ({info[:24]})"
            push_log(stats, f"{Fore.RED}[MAIL ERR] {info}")
    else:
        write_file_log(f"[MAIL {'OK' if ok else 'ERR'}] {info}")

    return ok, info


def build_mail_body(stats: dict, target_link: str, raw_evidence_links: list[str], target_reason: str, custom_text: str) -> str:
    clean_logs = "\n".join(re.sub(r"\x1b\[[0-9;]*m", "", l) for l in stats["logs"][-25:])
    ev_section = (
        "\n".join(f"- {ev}" for ev in raw_evidence_links)
        if raw_evidence_links
        else "- None (Account / Direct Target Report)"
    )
    return (
        f"[{TOOL_NAME}] Urgent Telegram Abuse Report ({target_reason.upper()})\n"
        f"Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"Target Link: {target_link}\n"
        f"Target Name: {stats['target_name']} ({stats['target_type']})\n"
        f"Active Workers: {stats.get('active_workers', 0)}\n"
        f"Evidence Links:\n{ev_section}\n\n"
        f"Report Details:\n{custom_text}\n\n"
        f"Stats: Success={stats['menu_success']} | Failed={stats['fail']} | Invalid Accs={stats['invalid']} | Mails Sent={stats.get('mail_count', 0)}\n\n"
        f"Recent Logs:\n{clean_logs}"
    )


async def periodic_mail_loop(stats: dict, target_link: str, raw_evidence_links: list[str], target_reason: str, custom_text: str):
    while not stats["stop"]:
        for _ in range(MAIL_INTERVAL_SECONDS * 2):
            if stats["stop"]:
                return
            await asyncio.sleep(0.5)
        if stats["stop"]:
            return
        body = build_mail_body(stats, target_link, raw_evidence_links, target_reason, custom_text)
        await send_yandex_report(
            subject=f"[{TOOL_NAME}] Abuse Report [{target_reason.upper()}] - {stats['target_name']}",
            body=body,
            stats=stats,
        )


def load_all_sessions() -> list[str]:
    return database.load_json_sessions()


def backup_db_before_clean() -> bool:
    if not os.path.exists(DB_PATH):
        return False
    try:
        folder = os.path.dirname(BACKUP_DB_PATH) or "."
        os.makedirs(folder, exist_ok=True)
        with open(DB_PATH, "r", encoding="utf-8") as src:
            content = src.read()
        with open(BACKUP_DB_PATH, "w", encoding="utf-8") as dst:
            dst.write(content)
        return True
    except Exception:
        return False


def save_session(session_key: str, phone=None) -> bool:
    session_key = session_key.strip()
    sessions = load_all_sessions()
    if session_key in sessions:
        return False
    sessions.append(session_key)
    database.save_json_sessions(sessions, phone=phone)
    return True


async def get_client(session_str: str):
    try:
        dev = random.choice(DEVICES)
        cli = TelegramClient(
            StringSession(session_str),
            API_ID,
            API_HASH,
            device_model=dev["model"],
            system_version=dev["system"],
            connection=ConnectionTcpFull,
            timeout=25,
            connection_retries=3,
        )
        await cli.connect()
        if await cli.is_user_authorized():
            return cli
        await cli.disconnect()
    except Exception:
        pass
    return None


async def get_account_info(session_str: str) -> tuple[bool, str]:
    cli = None
    try:
        dev = random.choice(DEVICES)
        cli = TelegramClient(
            StringSession(session_str),
            API_ID,
            API_HASH,
            device_model=dev["model"],
            system_version=dev["system"],
            connection=ConnectionTcpFull,
            timeout=25,
            connection_retries=3,
        )
        await cli.connect()
        if not await cli.is_user_authorized():
            return False, "Unauthorized / Session expired or revoked"
        me = await cli.get_me()
        if not me:
            return False, "Unable to fetch user profile"
        is_premium = bool(getattr(me, "premium", False))
        acc_tag = "PREMIUM" if is_premium else "REGULAR"
        name = f"@{me.username}" if me.username else f"{me.first_name or ''} {me.last_name or ''}".strip()
        phone_str = f"+{me.phone}" if getattr(me, "phone", None) else "Hidden/None"
        return True, f"[{acc_tag}] {name or 'NoName'} (ID: {me.id} | Phone: {phone_str})"
    except FloodWaitError as e:
        return False, f"FloodWait active ({e.seconds}s)"
    except Exception as e:
        return False, f"Dead / Error ({type(e).__name__}: {e})"
    finally:
        if cli:
            try:
                await cli.disconnect()
            except Exception:
                pass


async def inspect_and_clean_accounts(sessions: list[str], remove_dead: bool = False) -> dict:
    backed_up = backup_db_before_clean() if remove_dead else False
    sem = asyncio.Semaphore(CHECK_CONCURRENCY)

    async def check_one(idx: int, sess_str: str):
        async with sem:
            cli = None
            try:
                dev = random.choice(DEVICES)
                cli = TelegramClient(
                    StringSession(sess_str),
                    API_ID,
                    API_HASH,
                    device_model=dev["model"],
                    system_version=dev["system"],
                    connection=ConnectionTcpFull,
                    timeout=20,
                    connection_retries=2,
                )
                await cli.connect()
                if not await cli.is_user_authorized():
                    return {"idx": idx, "session": sess_str, "status": "dead", "premium": False, "detail": "Unauthorized / Session expired"}
                me = await cli.get_me()
                if not me:
                    return {"idx": idx, "session": sess_str, "status": "dead", "premium": False, "detail": "Unable to fetch user profile"}
                is_premium = bool(getattr(me, "premium", False))
                name = f"@{me.username}" if me.username else f"{me.first_name or ''} {me.last_name or ''}".strip()
                phone_str = f"+{me.phone}" if getattr(me, "phone", None) else "Hidden/None"
                acc_type = "PREMIUM" if is_premium else "REGULAR"
                detail = f"[{acc_type}] {name or 'NoName'} (ID: {me.id} | Phone: {phone_str})"
                return {"idx": idx, "session": sess_str, "status": "working", "premium": is_premium, "detail": detail}
            except FloodWaitError as e:
                return {"idx": idx, "session": sess_str, "status": "flood", "premium": False, "detail": f"FloodWait active ({e.seconds}s)"}
            except Exception as e:
                return {"idx": idx, "session": sess_str, "status": "dead", "premium": False, "detail": f"Dead / Error ({type(e).__name__}: {e})"}
            finally:
                if cli:
                    try:
                        await cli.disconnect()
                    except Exception:
                        pass

    results = await asyncio.gather(*(check_one(i + 1, s) for i, s in enumerate(sessions)))
    working_items = [r for r in results if r["status"] == "working"]
    flood_items = [r for r in results if r["status"] == "flood"]
    dead_items = [r for r in results if r["status"] == "dead"]

    working_sessions = [r["session"] for r in working_items]
    flood_sessions = [r["session"] for r in flood_items]
    premium_count = sum(1 for r in working_items if r["premium"])
    regular_count = sum(1 for r in working_items if not r["premium"])

    removed_count = 0
    if remove_dead:
        removed_count = len(dead_items)
        kept_sessions = list(dict.fromkeys(working_sessions + flood_sessions))
        database.save_json_sessions(kept_sessions)

    return {
        "total": len(sessions),
        "results": results,
        "working_sessions": working_sessions,
        "working_count": len(working_items),
        "premium_count": premium_count,
        "regular_count": regular_count,
        "flood_count": len(flood_items),
        "dead_count": len(dead_items),
        "removed_count": removed_count,
        "backed_up": backed_up,
    }


async def run_startup_scan(remove_dead: bool = False) -> dict:
    sessions = load_all_sessions()
    if not sessions:
        return {
            "total": 0,
            "working_sessions": [],
            "working_count": 0,
            "premium_count": 0,
            "regular_count": 0,
            "flood_count": 0,
            "dead_count": 0,
            "removed_count": 0,
            "backed_up": False,
            "results": [],
        }
    return await inspect_and_clean_accounts(sessions, remove_dead=remove_dead)


def _normalize_channel_id(raw_id_str: str) -> str:
    s = str(raw_id_str).strip()
    if s.startswith("-100"):
        return s[4:]
    if s.startswith("-"):
        return s[1:]
    return s


async def detect_entity(cli, target_link: str):
    target = target_link.strip()
    invite_hash = None
    if "t.me/+" in target:
        invite_hash = target.split("t.me/+")[-1].split("/")[0].split("?")[0]
    elif "t.me/joinchat/" in target:
        invite_hash = target.split("t.me/joinchat/")[-1].split("/")[0].split("?")[0]

    if invite_hash:
        try:
            await cli(ImportChatInviteRequest(invite_hash))
            await asyncio.sleep(1.2)
        except UserAlreadyParticipantError:
            pass
        except Exception:
            pass
        try:
            info = await cli(CheckChatInviteRequest(invite_hash))
            if hasattr(info, "chat") and info.chat:
                entity = await cli.get_entity(info.chat.id)
                etype = "channel" if (isinstance(entity, Channel) and entity.broadcast) else "group"
                return entity, etype
        except Exception:
            pass

    if "t.me/c/" in target:
        m = re.search(r"t\.me/c/(\d+)", target)
        if m:
            raw_channel_id = int(f"-100{m.group(1)}")
            try:
                entity = await cli.get_entity(raw_channel_id)
                etype = "channel" if (isinstance(entity, Channel) and entity.broadcast) else "group"
                return entity, etype
            except Exception:
                return None, "ENTITY_ERROR"

    if "t.me/" in target:
        target = target.split("t.me/")[-1]
    if target.startswith("@"):
        target = target[1:]
    target = target.split("/")[0].split("?")[0]

    try:
        entity = await cli.get_entity(int(target) if target.lstrip("-").isdigit() else target)
    except Exception:
        return None, "ENTITY_ERROR"

    if isinstance(entity, User):
        return entity, "user"
    elif isinstance(entity, Channel):
        try:
            await cli(JoinChannelRequest(entity))
            await asyncio.sleep(0.8)
        except UserAlreadyParticipantError:
            pass
        except Exception:
            pass
        return entity, "channel" if entity.broadcast else "group"
    elif isinstance(entity, Chat):
        return entity, "group"
    return entity, "unknown"


def extract_msg_ids_from_links(raw_evidence_links: list[str], target_entity) -> list[int]:
    ids = []
    for link in raw_evidence_links:
        clean_link = link.split("?")[0].strip()
        m = re.search(r"t\.me/(c/)?([^/]+)/(\d+)", clean_link)
        if not m:
            continue
        is_private = bool(m.group(1))
        link_part = m.group(2)
        raw_id = int(m.group(3))
        if is_private:
            expected_id = getattr(target_entity, "id", None)
            if expected_id is not None and _normalize_channel_id(link_part) != _normalize_channel_id(str(expected_id)):
                continue
        else:
            target_un = getattr(target_entity, "username", None)
            if target_un and target_un.lower() != link_part.lower():
                continue
        if raw_id not in ids:
            ids.append(raw_id)
    return ids


def _score_option(opt, reason_key: str) -> int:
    text = str(getattr(opt, "text", "")).lower()
    keywords = CATEGORY_KEYWORDS.get(reason_key, ["other"])
    score = 0
    for idx_k, k in enumerate(keywords):
        if k.strip() in text:
            score += max(1, len(keywords) - idx_k)
    return score


def _pick_rotating_option(options, reason_key: str, cursor: int):
    if not options:
        return None, cursor
    scored = [(opt, _score_option(opt, reason_key)) for opt in options]
    max_score = max(s for _, s in scored)
    pool = [opt for opt, s in scored if s == max_score] if max_score > 0 else list(options)
    chosen = pool[cursor % len(pool)]
    return chosen, cursor + 1


async def _send_report_step(cli, peer, msg_id: int | None, option_bytes: bytes, message_text: str):
    if msg_id is not None:
        return await asyncio.wait_for(
            cli(TLReportRequest(peer=peer, id=[msg_id], option=option_bytes, message=message_text)),
            timeout=20,
        )
    try:
        return await asyncio.wait_for(
            cli(TLReportRequest(peer=peer, id=[], option=option_bytes, message=message_text)),
            timeout=20,
        )
    except Exception:
        return await asyncio.wait_for(
            cli(TLReportRequest(peer=peer, id=[0], option=option_bytes, message=message_text)),
            timeout=20,
        )


async def manual_menu_report(cli, entity, msg_id: int | None, reason_key, comment_text, option_cursor: int = 0):
    step_log = []
    next_cursor = option_cursor + 1
    depth = 0
    try:
        peer = await cli.get_input_entity(entity)
        step_log.append("Init" if msg_id is not None else "AcctInit")
        res = await _send_report_step(cli, peer, msg_id, b"", "")
        for _ in range(15):
            res_type = type(res).__name__
            if res_type == "ReportResultReported":
                step_log.append("Reported")
                return True, " | ".join(step_log), next_cursor
            if res_type == "ReportResultChooseOption":
                depth += 1
                options = getattr(res, "options", [])
                if not options:
                    step_log.append("NoOptions")
                    return False, " | ".join(step_log), next_cursor
                chosen, next_cursor = _pick_rotating_option(options, reason_key, option_cursor + depth - 1)
                opt_label = str(getattr(chosen, "text", "")).strip()[:22] or f"Sub{depth}"
                step_log.append(f"L{depth}:{opt_label}")
                res = await _send_report_step(cli, peer, msg_id, chosen.option, "")
                continue
            if res_type == "ReportResultAddComment":
                step_log.append("Comment")
                res = await _send_report_step(cli, peer, msg_id, getattr(res, "option", b"") or b"", comment_text[:400])
                continue
            step_log.append(f"End:{res_type}")
            return False, " | ".join(step_log), next_cursor
    except FloodWaitError as e:
        raise e
    except RPCError as e:
        return False, f"RPC:{type(e).__name__}", next_cursor
    except Exception as e:
        return False, f"Err:{type(e).__name__}", next_cursor
    return False, "MaxSteps", next_cursor


async def attack_worker(
    sem,
    session_str: str,
    target_link: str,
    msg_ids: list[int],
    target_reason: str,
    custom_text: str,
    stats: dict,
    idx: int,
    min_delay: float = DEFAULT_MIN_DELAY,
    max_delay: float = DEFAULT_MAX_DELAY,
):
    async with sem:
        if stats["stop"]:
            return
        await asyncio.sleep(random.uniform(0.1, 1.5))
        if stats["stop"]:
            return
        cli = None
        reports_sent = 0
        option_cursor = idx - 1
        stats["active_workers"] = stats.get("active_workers", 0) + 1
        try:
            cli = await get_client(session_str)
            if not cli:
                stats["invalid"] += 1
                push_log(stats, f"{Fore.RED}[W-{idx}] Session dropped/invalid")
                return
            local_entity, _ = await detect_entity(cli, target_link)
            if not local_entity:
                stats["fail"] += 1
                push_log(stats, f"{Fore.RED}[W-{idx}] Target unreachable")
                return
            has_msgs = bool(msg_ids)
            msg_pool = list(msg_ids) if has_msgs else [None]
            if has_msgs:
                random.shuffle(msg_pool)
            pool_idx = 0
            while not stats["stop"]:
                msg_id = msg_pool[pool_idx % len(msg_pool)]
                pool_idx += 1
                target_tag = f"MSG #{msg_id}" if msg_id is not None else "ACCOUNT"
                stats["live_log"] = f"W-{idx} -> {target_tag} (Cur#{option_cursor + 1} | Sent:{reports_sent})"
                try:
                    success, status_msg, option_cursor = await manual_menu_report(
                        cli, local_entity, msg_id, target_reason, custom_text, option_cursor
                    )
                except FloodWaitError as e:
                    wait_sec = min(int(e.seconds), 90)
                    stats["fail"] += 1
                    push_log(stats, f"{Fore.YELLOW}[W-{idx}] FloodWait {e.seconds}s -> sleep {wait_sec}s")
                    for _ in range(wait_sec * 2):
                        if stats["stop"]:
                            return
                        await asyncio.sleep(0.5)
                    continue
                if success:
                    reports_sent += 1
                    stats["menu_success"] += 1
                    push_log(stats, f"{Fore.GREEN}[W-{idx}] {target_tag} OK -> {status_msg}")
                else:
                    stats["fail"] += 1
                    push_log(stats, f"{Fore.RED}[W-{idx}] {target_tag} FAIL -> {status_msg}")
                delay = random.uniform(min_delay, max_delay)
                steps = max(1, int(delay * 2))
                for _ in range(steps):
                    if stats["stop"]:
                        return
                    await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            stats["fail"] += 1
            push_log(stats, f"{Fore.RED}[W-{idx}] Err: {type(e).__name__}")
        finally:
            stats["active_workers"] = max(0, stats.get("active_workers", 1) - 1)
            if cli:
                try:
                    await cli.disconnect()
                except Exception:
                    pass
