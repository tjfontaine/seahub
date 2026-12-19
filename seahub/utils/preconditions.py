# Copyright (c) 2026 house fork
"""Conditional rename, move and delete (house fork).

A client that knows which version of a file or folder it is acting on can
send its id; the operation then only happens if the item still has that id
when the change is committed, otherwise the answer is 412 with the current
id.  Without the parameter every endpoint behaves exactly as upstream.

Parameters:
  expected_id   single-item endpoints: the file id, or for a folder its
                fs object id (an empty folder is forty zeros, a valid value).
                Accepted in the body or the query string.
  expected_ids  batch endpoints: {"<dirent name>": "<id>", ...}; names not
                listed are unconditional.

412 body: {"error_msg", "error_code": "precondition_failed", "path",
           "expected_id", "current_id"}; current_id is null when the item
           no longer exists.
"""
import os
import re

from rest_framework import status
from rest_framework.response import Response

from seaserv import seafile_api

_ID_RE = re.compile(r'^[0-9a-f]{40}$')


def supported():
    return hasattr(seafile_api, 'precondition_failure')


def _error(code, msg, http=status.HTTP_400_BAD_REQUEST):
    return Response({'error_msg': msg, 'error_code': code}, status=http)


def _get(request, key):
    val = None
    try:
        val = request.data.get(key, None)
    except Exception:
        val = None
    if val is None:
        val = request.GET.get(key, None)
    return val


def expected_id_param(request):
    """Return (expected_id or None, error Response or None)."""
    val = _get(request, 'expected_id')
    if val is None or val == '':
        return None, None
    if not isinstance(val, str) or not _ID_RE.match(val):
        return None, _error('invalid_expected_id', 'expected_id must be 40 lowercase hex characters.')
    if not supported():
        return None, _error('conditional_ops_unsupported',
                            'This server does not support conditional operations.',
                            status.HTTP_501_NOT_IMPLEMENTED)
    return val, None


def expected_ids_param(request, names):
    """Return ({name: id} or None, error Response or None) for batch calls."""
    val = _get(request, 'expected_ids')
    if val is None or val == '' or val == {}:
        return None, None
    if isinstance(val, str):
        import json
        try:
            val = json.loads(val)
        except ValueError:
            val = None
    if not isinstance(val, dict):
        return None, _error('invalid_expected_ids', 'expected_ids must be an object of name to id.')
    for k, v in val.items():
        if k not in names:
            return None, _error('invalid_expected_ids', 'expected_ids names an item not in the request: %s' % k)
        if not isinstance(v, str) or not _ID_RE.match(v):
            return None, _error('invalid_expected_ids', 'expected_ids values must be 40 lowercase hex characters.')
    if not supported():
        return None, _error('conditional_ops_unsupported',
                            'This server does not support conditional operations.',
                            status.HTTP_501_NOT_IMPLEMENTED)
    return val, None


def kwargs_for(parent_dir, items):
    """items: {name: expected id}.  Returns extra kwargs for seafile_api
    calls; empty when there is nothing to check, so the call is the stock
    one."""
    if not items:
        return {}
    conds = []
    for name, eid in items.items():
        conds.append({'path': os.path.join(parent_dir or '/', name), 'id': eid})
    return {'preconditions': conds}


def failure_response(exc):
    """If `exc` is a failed precondition, the 412 Response; if it is a
    refused name in a case-insensitive library, the 409 Response; else
    None."""
    from seahub.utils import house_case
    resp = house_case.collision_response(exc)
    if resp is not None:
        return resp
    if not supported():
        return None
    info = seafile_api.precondition_failure(exc)
    if info is None:
        return None
    body = {
        'error_msg': 'The item changed since you read it.',
        'error_code': 'precondition_failed',
        'path': info.get('path'),
        'expected_id': info.get('expected_id'),
        'current_id': info.get('current_id'),
    }
    resp = Response(body, status=status.HTTP_412_PRECONDITION_FAILED)
    if body['current_id']:
        resp['X-Seafile-Current-Id'] = body['current_id']
    return resp
