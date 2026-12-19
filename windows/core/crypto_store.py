"""配置加密存储引擎（严格采用工业标准加密，绝不自创加密算法）。

支持两种标准加密模式：
1. `dpapi`（Windows 原生 DPAPI `CryptProtectData` / `CryptUnprotectData`，绑定当前 Windows 用户密钥，
   免手动输入主密码，其他用户或拷贝至其他电脑无法解密）。
2. `password`（跨平台标准 **PBKDF2-HMAC-SHA256 600,000 次迭代 + AES-256-GCM** 认证加密，基于开源 `cryptography` 库）。
"""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import json
import os
import sys


PBKDF2_ITERATIONS = 600_000
ENVELOPE_MARKER = "aviqo_encrypted"


class CryptoStorageError(RuntimeError):
    """配置加密或解密失败（如主密码错误或密文被篡改）。"""


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def is_dpapi_supported() -> bool:
    return sys.platform == "win32"


def _dpapi_protect(plaintext: bytes) -> bytes:
    if not is_dpapi_supported():
        raise CryptoStorageError("Windows DPAPI 仅支持 Windows 平台，请改用主密码 (AES-256-GCM) 模式。")

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(plaintext)
    in_blob = _DATA_BLOB(len(plaintext), buf)
    out_blob = _DATA_BLOB()

    if not crypt32.CryptProtectData(ctypes.byref(in_blob), "AviqoConfig", None, None, None, 0, ctypes.byref(out_blob)):
        raise CryptoStorageError("Windows DPAPI CryptProtectData 调用失败")

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(ciphertext: bytes) -> bytes:
    if not is_dpapi_supported():
        raise CryptoStorageError("当前系统不支持解密 Windows DPAPI 密文。")

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(ciphertext)
    in_blob = _DATA_BLOB(len(ciphertext), buf)
    out_blob = _DATA_BLOB()

    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise CryptoStorageError("Windows DPAPI 解密失败（可能来自其他 Windows 账户或密文已损坏）")

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _derive_aes256_key(password: str, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
    )
    return kdf.derive(password.encode("utf-8"))


def encrypt_json_payload(plain_json_str: str, mode: str = "dpapi", master_password: str = "") -> str:
    """将 JSON 字符串加密为可审计的标准信封格式。"""
    raw_bytes = plain_json_str.encode("utf-8")

    if mode == "dpapi":
        blob = _dpapi_protect(raw_bytes)
        envelope = {
            ENVELOPE_MARKER: True,
            "version": 4,
            "alg": "WINDOWS-DPAPI",
            "ciphertext": base64.b64encode(blob).decode("ascii"),
        }
        return json.dumps(envelope, ensure_ascii=False, indent=2)

    if mode == "password":
        if len(master_password) < 6:
            raise CryptoStorageError("主密码长度至少需要 6 位")
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        salt = os.urandom(16)
        nonce = os.urandom(12)
        key = _derive_aes256_key(master_password, salt, PBKDF2_ITERATIONS)
        ct = AESGCM(key).encrypt(nonce, raw_bytes, b"Aviqo-v4-Config")
        envelope = {
            ENVELOPE_MARKER: True,
            "version": 4,
            "alg": "AES-256-GCM",
            "kdf": "PBKDF2-HMAC-SHA256",
            "iterations": PBKDF2_ITERATIONS,
            "salt": base64.b64encode(salt).decode("ascii"),
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "ciphertext": base64.b64encode(ct).decode("ascii"),
        }
        return json.dumps(envelope, ensure_ascii=False, indent=2)

    raise CryptoStorageError(f"不支持的加密模式：{mode}")


def is_encrypted_envelope(raw_text: str) -> bool:
    try:
        obj = json.loads(raw_text)
        return isinstance(obj, dict) and bool(obj.get(ENVELOPE_MARKER))
    except (ValueError, TypeError):
        return False


def decrypt_json_payload(raw_text: str, master_password: str = "") -> str:
    """自动识别明文 JSON 或加密信封；若为加密信封则解密并返回明文 JSON。"""
    try:
        obj = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise CryptoStorageError("配置文件 JSON 格式损坏") from exc

    if not (isinstance(obj, dict) and obj.get(ENVELOPE_MARKER)):
        return raw_text

    alg = str(obj.get("alg") or "")
    if alg == "WINDOWS-DPAPI":
        ct = base64.b64decode(str(obj.get("ciphertext") or ""))
        return _dpapi_unprotect(ct).decode("utf-8")

    if alg == "AES-256-GCM":
        if not master_password:
            raise CryptoStorageError("配置已使用主密码加密，请先输入主密码解锁")
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        salt = base64.b64decode(str(obj.get("salt") or ""))
        nonce = base64.b64decode(str(obj.get("nonce") or ""))
        ct = base64.b64decode(str(obj.get("ciphertext") or ""))
        iterations = int(obj.get("iterations") or PBKDF2_ITERATIONS)
        key = _derive_aes256_key(master_password, salt, iterations)
        try:
            plain = AESGCM(key).decrypt(nonce, ct, b"Aviqo-v4-Config")
            return plain.decode("utf-8")
        except Exception as exc:
            raise CryptoStorageError("主密码错误或加密配置已被篡改（AES-256-GCM 校验失败）") from exc

    raise CryptoStorageError(f"未知的加密信封算法：{alg}")
