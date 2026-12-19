# Copyright (c) 2012-2016 Seafile Ltd.
"""Names outside the Basic Multilingual Plane (emoji and other 4-byte UTF-8) and the database (house fork).

Upstream creates Seahub's MySQL tables as utf8mb3, which cannot hold a 4-byte UTF-8
character, while the connection is utf8mb4. So any query on a path or name column with
such a character fails: a lookup with error 1267 "Illegal mix of collations", an insert
with 1366 "Incorrect string value". Files can still get such names through uploads and
sync, so read paths must not fail on them (api2 file/detail answered 500), and upstream
refused to *create* them only for part of the emoji range (U+1F300-U+1FAD6).

Once the tables are converted (`manage.py convert_utf8mb4 --apply`), every check here
passes and such names work everywhere.
"""
import logging
import threading

from django.db import connection

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_ready = None


def has_non_bmp(text):
    return any(ord(c) > 0xFFFF for c in (text or ''))


def utf8mb3_tables():
    """Tables in Seahub's database (seafevents' tables too) with a utf8mb3 ('utf8') default
    or any utf8mb3 column; some utf8mb4 tables declare utf8mb3 columns explicitly."""
    if connection.vendor != 'mysql':
        return []
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT t.table_name FROM information_schema.tables t "
            "JOIN information_schema.collation_character_set_applicability c "
            "ON c.collation_name = t.table_collation "
            "WHERE t.table_schema = DATABASE() AND t.table_type = 'BASE TABLE' "
            "AND c.character_set_name IN ('utf8', 'utf8mb3') "
            "UNION SELECT col.table_name FROM information_schema.columns col "
            "JOIN information_schema.tables t2 ON t2.table_schema = col.table_schema "
            "AND t2.table_name = col.table_name AND t2.table_type = 'BASE TABLE' "
            "WHERE col.table_schema = DATABASE() AND col.character_set_name IN ('utf8', 'utf8mb3') "
            "ORDER BY 1")
        return [r[0] for r in cursor.fetchall()]


def db_utf8mb4_ready():
    """True when every Seahub table can hold 4-byte characters (cached once known true)."""
    global _ready
    if _ready:
        return True
    with _lock:
        try:
            _ready = not utf8mb3_tables()
        except Exception as e:
            logger.warning('could not read table charsets: %s', e)
            return False
        return _ready


def reset_cache():
    global _ready
    _ready = None


def db_can_store(text):
    """Whether text can be stored in, and looked up from, Seahub's tables."""
    return not has_non_bmp(text) or db_utf8mb4_ready()
