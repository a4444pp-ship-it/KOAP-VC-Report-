from cryptography.fernet import Fernet, InvalidToken
from app.config import settings

def _fernet():
    if not settings.encryption_key:
        raise RuntimeError(
            "SESSION_ENCRYPTION_KEY is missing. Generate one with: "
            "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        )
    return Fernet(settings.encryption_key.encode())

def encrypt_session(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()

def decrypt_session(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("Session decryption failed: encryption key changed or data damaged.") from exc
