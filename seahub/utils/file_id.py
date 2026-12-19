# Copyright (c) 2012-2016 Seafile Ltd.
"""Stable file and folder ids (house fork).

The ids are kept by seafevents (seafevents/file_id): every file and folder of a library
has one in tags_fileuuidmap, kept across renames, moves and edits. Seahub only reads them
through seafevents_api and, for listings, creates the missing ones on read.

Enabled with ENABLE_FILE_ID = True in seahub_settings.py, or the environment variable
ENABLE_FILE_ID=true; also needs seafevents (with the matching fork) to be importable.
Stock clients ignore the extra fields; clients detect the feature by 'file-id' in the
features list of api2/server-info.
"""
import logging
import os

from django.conf import settings

logger = logging.getLogger(__name__)

FILE_ID_FEATURE = 'file-id'
FILE_ID_API_VERSION = 1


def file_id_enabled():
    enabled = getattr(settings, 'ENABLE_FILE_ID', None)
    if enabled is None:
        enabled = os.environ.get('ENABLE_FILE_ID', '').strip().lower() in ('1', 'true', 'yes')
    if not enabled:
        return False
    from seahub import utils
    return bool(getattr(utils, 'EVENTS_ENABLED', False)) and \
        hasattr(utils.seafevents_api, 'file_id_ensure')


def _api():
    from seahub.utils import seafevents_api, SeafEventsSession
    return seafevents_api, SeafEventsSession


def annotate_dirents(repo_id, parent_dir, dirents, ensure=True):
    """Add 'file_uuid' (files) or 'dir_uuid' (folders) to dirent dicts that have 'name' and
    'type' ('file' or 'dir'). The value is None when the id is not known yet (see the
    client contract: retry later). Returns True when every entry got an id, None when the
    feature is off (nothing added)."""
    if not file_id_enabled():
        return None
    if not dirents:
        return True
    from seahub.utils.db_charset import db_can_store
    if not db_can_store(parent_dir):
        for d in dirents:
            d['dir_uuid' if d['type'] == 'dir' else 'file_uuid'] = None
        return False
    storable = [d for d in dirents if db_can_store(d['name'])]
    keep = {id(d) for d in storable}
    for d in dirents:
        if id(d) not in keep:
            # utf8mb3 tables cannot hold this name, so it has no id until they are converted
            d['dir_uuid' if d['type'] == 'dir' else 'file_uuid'] = None
    if len(storable) < len(dirents):
        complete = annotate_dirents(repo_id, parent_dir, storable, ensure)
        return False if complete is not None else None
    entries = [(d['name'], d['type'] == 'dir') for d in dirents]
    api, Session = _api()
    session = Session()
    try:
        if ensure:
            found, complete = api.file_id_ensure(session, repo_id, parent_dir, entries)
        else:
            found = api.file_id_lookup(session, repo_id, parent_dir, entries)
            complete = len(found) == len(set(entries))
    except Exception as e:
        logger.exception('file id lookup failed for %s %s: %s', repo_id, parent_dir, e)
        found, complete = {}, False
    finally:
        session.close()
    for d in dirents:
        is_dir = d['type'] == 'dir'
        d['dir_uuid' if is_dir else 'file_uuid'] = found.get((d['name'], is_dir))
    return complete


def get_dirent_uuid(repo_id, path, is_dir):
    """The id of one file or folder (created on read if needed), or None."""
    if not file_id_enabled():
        return None
    path = path.rstrip('/') or '/'
    if path == '/':
        return None
    parent, name = os.path.split(path)
    d = {'name': name, 'type': 'dir' if is_dir else 'file'}
    annotate_dirents(repo_id, parent or '/', [d])
    return d['dir_uuid' if is_dir else 'file_uuid']


def get_changes(repo_id, since, limit):
    api, Session = _api()
    session = Session()
    try:
        return api.file_id_changes(session, repo_id, since=since, limit=limit)
    finally:
        session.close()


def resolve(file_uuid):
    api, Session = _api()
    session = Session()
    try:
        return api.file_id_resolve(session, file_uuid)
    finally:
        session.close()
