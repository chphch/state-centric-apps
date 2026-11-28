"""Secrets and codes Firefly III 5.4.0 stores for the user. Standard library only."""
import base64
import hashlib
import hmac
import secrets
import struct


def generate_access_token() -> str:
    """32 lowercase hex characters from 16 random bytes; stored as preference `access_token`.
    Basis: ``app/User.php#generateAccessToken``; ``app/Http/Controllers/ProfileController.php#index/#regenerate``.
    """
    return secrets.token_bytes(16).hex()


def email_change_tokens() -> tuple:
    """(undo token, confirm token), each 32 hex characters, stored as preferences
    `email_change_undo_token` and `email_change_confirm_token` when the email changes.
    Basis: ``app/Repositories/User/UserRepository.php#changeEmail``.
    """
    return secrets.token_bytes(16).hex(), secrets.token_bytes(16).hex()


def undo_email_hash(app_key: str, old_email: str) -> str:
    """sha256 hex of app key + old email; part of the undo link, matched against `previous_email_*`.
    Basis: ``app/Handlers/Events/UserEventHandler.php#sendEmailChangeUndoMail``;
    ``app/Http/Controllers/ProfileController.php#undoEmailChange``.
    """
    return hashlib.sha256((app_key + old_email).encode('utf-8')).hexdigest()


def generate_recovery_codes() -> list:
    """Eight 2FA backup codes, each two blocks of six lowercase letters/digits joined by '-'.
    The app calls the pragmarx/recovery library (``lowercase()->setCount(8)->setBlocks(2)->setChars(6)``);
    the alphabet and the '-' separator are that library's defaults, not in this code (questions Q23).
    Basis: ``app/Http/Controllers/ProfileController.php#code/#newBackupCodes``.
    """
    alphabet = 'abcdefghijklmnopqrstuvwxyz0123456789'
    return ['-'.join(''.join(secrets.choice(alphabet) for _ in range(6)) for _ in range(2)) for _ in range(8)]


def totp_verify(secret: str, code: str, at: float, window: int = 1) -> bool:
    """Check a 6-digit TOTP code (RFC 6238, SHA-1, 30 s steps) against a base32 secret, allowing
    `window` steps before and after `at` (unix time); the app's Google2FA is configured with window 1.
    Code must be a 6-character string, as the app checks first.
    Basis: ``app/Validation/FireflyValidator.php#validate2faCode``; ``config/google2fa.php`` ('window' => 1).
    """
    if not isinstance(code, str) or len(code) != 6:
        return False
    padded = secret.upper() + '=' * (-len(secret) % 8)
    try:
        key = base64.b32decode(padded)
    except Exception:
        return False
    counter = int(at // 30)
    for offset in range(-window, window + 1):
        msg = struct.pack('>Q', counter + offset)
        digest = hmac.new(key, msg, hashlib.sha1).digest()
        pos = digest[-1] & 0x0F
        value = (struct.unpack('>I', digest[pos:pos + 4])[0] & 0x7FFFFFFF) % 1000000
        if hmac.compare_digest('%06d' % value, code):
            return True
    return False
