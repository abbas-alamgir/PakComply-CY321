"""
Evidence upload rules (BUILD_SPEC 10.1): PDF, PNG, JPEG or DOCX, at most 20 MB, the
type checked from the file's content. Each record keeps its SHA-256 hash, capture
time and retention date (default 3 years, `evidence_retention_days` per tenant).
"""
from __future__ import annotations

import zipfile
from datetime import timedelta

from django.utils import timezone

MAX_BYTES = 20 * 1024 * 1024
DEFAULT_RETENTION_DAYS = 3 * 365
DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'


class UploadError(Exception):
    def __init__(self, message: str, field: str = 'file'):
        self.message = message
        self.field = field
        super().__init__(message)


def sniff_mime(upload) -> str:
    """The file's real type from its first bytes, or raise UploadError."""
    upload.seek(0)
    head = upload.read(8)
    upload.seek(0)
    if head.startswith(b'%PDF-'):
        return 'application/pdf'
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if head.startswith(b'PK\x03\x04'):
        try:
            with zipfile.ZipFile(upload) as z:
                names = set(z.namelist())
        except zipfile.BadZipFile:
            names = set()
        finally:
            upload.seek(0)
        if '[Content_Types].xml' in names and any(n.startswith('word/') for n in names):
            return DOCX_MIME
    raise UploadError('Upload a PDF, PNG, JPEG or Word (.docx) file.')


def check_upload(upload) -> str:
    if upload is None:
        raise UploadError('Choose a file to upload.')
    if upload.size > MAX_BYTES:
        raise UploadError('The file is larger than 20 MB.')
    if upload.size == 0:
        raise UploadError('The file is empty.')
    return sniff_mime(upload)


def retention_until(tenant, now=None):
    days = (tenant.settings_json or {}).get('evidence_retention_days') or DEFAULT_RETENTION_DAYS
    return (now or timezone.now()) + timedelta(days=int(days))
