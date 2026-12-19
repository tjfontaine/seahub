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


def annotate(items, id_key):
    """Set case_insensitive_names on each library dict in a list answer
    (one lookup per distinct library; seaf-server caches the flag)."""
    seen = {}
    for item in items:
        rid = item.get(id_key)
        if rid not in seen:
            seen[rid] = case_insensitive(rid) if rid else False
        item['case_insensitive_names'] = seen[rid]
    return items


def rename_refusal(repo_id, parent_dir, new_name, old_name):
    """In a case-insensitive library an explicit rename onto a name that is
    taken after folding (by another item) is refused: the 409 Response.
    None otherwise, and always None in other libraries, which keep
    upstream's auto-rename."""
    from rest_framework import status
    from rest_framework.response import Response
    if new_name == old_name or not case_insensitive(repo_id):
        return None
    from seahub.utils import list_obj_names_in_dir
    key = fold_key(new_name)
    for n in list_obj_names_in_dir(repo_id, parent_dir) or []:
        if n != old_name and fold_key(n) == key:
            return Response({
                'error_msg': 'A file or folder with this name already exists (names in this library ignore case).',
                'error_code': 'name_collision',
                'name': new_name,
                'existing': n,
            }, status=status.HTTP_409_CONFLICT)
    return None


def move_refusal(src_repo_id, src_dir, dst_repo_id, dst_dir, names):
    """A move keeps the item's own name, so in a case-insensitive
    destination library it is refused, not auto-renamed, when a name in
    `names` folds equal to an item already in `dst_dir` or to another name
    in the same move: the 409 Response. None otherwise, and always None
    when the destination library is not case-insensitive (upstream
    auto-rename). Copies keep the free-name pick and do not call this."""
    from rest_framework import status
    from rest_framework.response import Response
    import posixpath
    if not names or not case_insensitive(dst_repo_id):
        return None
    if src_repo_id == dst_repo_id and \
            posixpath.normpath(src_dir or '/') == posixpath.normpath(dst_dir or '/'):
        return None  # a move onto itself is upstream's no-op
    from seahub.utils import list_obj_names_in_dir
    taken = {}
    for n in list_obj_names_in_dir(dst_repo_id, dst_dir) or []:
        taken.setdefault(fold_key(n), n)
    for name in names:
        key = fold_key(name)
        if key in taken:
            return Response({
                'error_msg': 'A file or folder with this name already exists (names in this library ignore case).',
                'error_code': 'name_collision',
                'name': name,
                'existing': taken[key],
            }, status=status.HTTP_409_CONFLICT)
        taken[key] = name
    return None


def mkdir_refusal(repo_id, parent_dir, name):
    """mkdir with an explicit name: in a case-insensitive library a name
    that folds equal to an item already in `parent_dir` (the same name
    included) is refused with the 409 Response instead of becoming
    "X (1)". None otherwise, and always None in other libraries."""
    return rename_refusal(repo_id, parent_dir, name, None)


def mkdir_parents_refusal(repo_id, path):
    """mkdir with create_parents: an existing folder with the exact name is
    reused, as upstream does; a component that only folds equal to an
    existing item would create a case twin, so it is refused (409). The
    walk stops at the first component that does not exist yet."""
    import posixpath
    if not case_insensitive(repo_id):
        return None
    from seahub.utils import list_obj_names_in_dir
    parent = '/'
    for part in [p for p in path.strip('/').split('/') if p]:
        names = list_obj_names_in_dir(repo_id, parent) or []
        if part in names:
            parent = posixpath.join(parent, part)
            continue
        return rename_refusal(repo_id, parent, part, None)
    return None


def merge_move_refusal(src_repo_id, src_parent_dir, name, dst_repo_id, dst_parent_dir):
    """move-folder-merge: a folder whose exact name exists at the
    destination is merged into it (upstream); everything else is moved
    under its own name. In a case-insensitive destination, walk the merge
    first and refuse (409) if any item would land next to a case twin, so
    nothing is half-merged. None otherwise."""
    import posixpath
    import stat as _stat
    from seaserv import seafile_api
    if not case_insensitive(dst_repo_id):
        return None

    def dirents(repo_id, path):
        return {d.obj_name: _stat.S_ISDIR(d.mode)
                for d in (seafile_api.list_dir_by_path(repo_id, path) or [])}

    def walk(src_dir, item, src_is_dir, dst_dir):
        dst = dirents(dst_repo_id, dst_dir)
        if src_is_dir and dst.get(item) is True:
            src_path = posixpath.join(src_dir, item)
            dst_path = posixpath.join(dst_dir, item)
            for child, child_is_dir in dirents(src_repo_id, src_path).items():
                r = walk(src_path, child, child_is_dir, dst_path)
                if r:
                    return r
            return None
        return move_refusal(src_repo_id, src_dir, dst_repo_id, dst_dir, [item])

    return walk(src_parent_dir, name, True, dst_parent_dir)
