# Copyright (c) 2012-2016 Seafile Ltd.
"""Feature names for api2/server-info from the house seafile-server fork (house fork).

The deployment that pairs this Seahub with a seafile-server build lists that build's features
in HOUSE_SERVER_FEATURES (setting or environment variable, comma separated). Seahub adds
'conditional-ops' and 'case-insensitive-names' itself when the seaserv it runs with (shipped
with the fork's seaf-server) has them, and 'non-bmp-names' once its tables can store 4-byte
characters.
"""
import os

from django.conf import settings

KNOWN = (
    'upload-sessions',         # fileserver /upload-session (resumable, cancellable)
    'conditional-ops',         # expected_id on rename, move and delete (412)
    'case-insensitive-names',  # per-library opt-in case-insensitive names (409)
)


def server_features():
    raw = getattr(settings, 'HOUSE_SERVER_FEATURES', None)
    if raw is None:
        raw = os.environ.get('HOUSE_SERVER_FEATURES', '')
    if isinstance(raw, str):
        raw = raw.split(',')
    wanted = {x.strip() for x in raw if x and x.strip()}
    from seahub.utils import house_case, preconditions
    if preconditions.supported():
        wanted.add('conditional-ops')
    if house_case.supported():
        wanted.add('case-insensitive-names')
    out = [f for f in KNOWN if f in wanted]
    from seahub.utils.db_charset import db_utf8mb4_ready
    try:
        if db_utf8mb4_ready():
            out.append('non-bmp-names')
    except Exception:
        pass
    return out
