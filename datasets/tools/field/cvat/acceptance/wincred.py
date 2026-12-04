"""Minimal Windows Credential Manager access (advapi32 CredWriteW / CredReadW) via ctypes. No third-party packages.

Used for the CVAT admin credential (target CORE/cvat/core-admin). Never prints secrets.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2


class CREDENTIAL(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]


_adv = ctypes.WinDLL("advapi32", use_last_error=True)
_adv.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
_adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
_adv.CredFree.argtypes = [ctypes.c_void_p]
_adv.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]


def write(target: str, user: str, secret: str, comment: str = "") -> None:
    blob = secret.encode("utf-16-le")
    buf = ctypes.create_string_buffer(blob, len(blob))
    c = CREDENTIAL(Type=CRED_TYPE_GENERIC, TargetName=target, Comment=comment, CredentialBlobSize=len(blob),
                   CredentialBlob=ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)), Persist=CRED_PERSIST_LOCAL_MACHINE,
                   UserName=user)
    if not _adv.CredWriteW(ctypes.byref(c), 0):
        raise OSError(ctypes.get_last_error(), "CredWriteW failed")


def read(target: str) -> tuple[str, str]:
    p = ctypes.POINTER(CREDENTIAL)()
    if not _adv.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(p)):
        raise OSError(ctypes.get_last_error(), f"no credential {target}")
    try:
        c = p.contents
        secret = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize).decode("utf-16-le")
        return c.UserName, secret
    finally:
        _adv.CredFree(p)


def delete(target: str) -> None:
    _adv.CredDeleteW(target, CRED_TYPE_GENERIC, 0)
