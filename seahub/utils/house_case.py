# Copyright (c) 2026 house fork
"""Opt-in, per-library case-insensitive names (house fork).

The flag lives in the house seafile-server fork (seaf-server and the Go
fileserver enforce it); Seahub reads it for repo info, uses the same
comparison key when it picks a free name, and maps the fork's refusal to
409 name_collision.

key = NFC(casefold(name)), full Unicode case folding as glib does it.
Python's str.casefold() agrees with glib (and the Go fileserver's x/text)
on every code point except the 86 Cherokee capitals U+13A0..U+13F5, which
glib folds with its lowercase mapping; fold_key() does the same, so the
three agree everywhere (checked exhaustively; see the seafile-server
fork's tests/case_fold_vectors.json).
"""
import logging
import unicodedata

from seaserv import seafile_api

logger = logging.getLogger(__name__)


def supported():
    return hasattr(seafile_api, 'get_repo_case_insensitive')


def fold_key(name):
    out = []
    for c in name:
        o = ord(c)
        out.append(c.lower() if 0x13A0 <= o <= 0x13F5 else c.casefold())
    return unicodedata.normalize('NFC', ''.join(out))


def case_insensitive(repo_id):
    if not supported():
        return False
    try:
        return bool(seafile_api.get_repo_case_insensitive(repo_id))
    except Exception as e:
        logger.warning('failed to read case flag for %s: %s', repo_id, e)
        return False


def set_case_insensitive(repo_id, on):
    seafile_api.set_repo_case_insensitive(repo_id, bool(on))


def collision(exc):
    """{"name", "existing"} if `exc` is the fork's name refusal, else None."""
    if not supported():
        return None
    return seafile_api.name_collision(exc)


def collision_response(exc):
    from rest_framework import status
    from rest_framework.response import Response
    info = collision(exc)
    if info is None:
        return None
    return Response({
        'error_msg': 'A file or folder with this name already exists (names in this library ignore case).',
        'error_code': 'name_collision',
        'name': info.get('name'),
        'existing': info.get('existing'),
    }, status=status.HTTP_409_CONFLICT)
