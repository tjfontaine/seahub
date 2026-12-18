# Copyright (c) 2012-2016 Seafile Ltd.
"""Stable file and folder ids (house fork): change log and id resolution.

GET api/v2.1/repos/<repo_id>/file-ids/changes/?since=<cursor>&limit=<n>
GET api/v2.1/file-ids/<file_uuid>/[?repo_id=<library the client knows it in>]

Both answer 404 when the feature is off. See README.markdown, "Stable file ids".
"""
import logging
import posixpath

from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from seaserv import seafile_api

from seahub.api2.authentication import TokenAuthentication
from seahub.api2.throttling import UserRateThrottle
from seahub.api2.utils import api_error
from seahub.utils.file_id import file_id_enabled, get_changes, resolve
from seahub.views import check_folder_permission

logger = logging.getLogger(__name__)

MAX_LIMIT = 1000


def _parent(path):
    return posixpath.dirname(path.rstrip('/')) or '/'


class RepoFileIdChangesView(APIView):
    authentication_classes = (TokenAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)
    throttle_classes = (UserRateThrottle,)

    def get(self, request, repo_id):
        """Id-level changes of a library after `since` (a cursor from an earlier answer).

        Without `since`: no changes, only the current cursor (take it right after a full
        listing). Permission: the same as listing the library's root; changes inside
        folders the user cannot see are left out.
        """
        if not file_id_enabled():
            return api_error(status.HTTP_404_NOT_FOUND, 'File ids are not enabled.')

        since = request.GET.get('since', None)
        if since in (None, ''):
            since = None
        else:
            try:
                since = int(since)
                if since < 0:
                    raise ValueError
            except ValueError:
                return api_error(status.HTTP_400_BAD_REQUEST, 'since invalid.')
        try:
            limit = int(request.GET.get('limit', 500))
            if limit < 1:
                raise ValueError
        except ValueError:
            return api_error(status.HTTP_400_BAD_REQUEST, 'limit invalid.')
        limit = min(limit, MAX_LIMIT)

        repo = seafile_api.get_repo(repo_id)
        if not repo:
            return api_error(status.HTTP_404_NOT_FOUND, 'Library %s not found.' % repo_id)

        if not check_folder_permission(request, repo_id, '/'):
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        try:
            res = get_changes(repo_id, since, limit)
        except Exception as e:
            logger.exception(e)
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, 'Internal Server Error')
        if res is None:
            return api_error(status.HTTP_404_NOT_FOUND, 'Library %s not found.' % repo_id)

        cache = {}

        def visible(path):
            if path is None:
                return False
            parent = _parent(path)
            if parent not in cache:
                cache[parent] = bool(check_folder_permission(request, repo_id, parent))
            return cache[parent]

        out = []
        for c in res['changes']:
            if c['op'] == 'reset':
                out.append(c)
            elif c['op'] == 'move':
                new_ok, old_ok = visible(c['path']), visible(c['old_path'])
                if new_ok and old_ok:
                    out.append(c)
                elif old_ok:
                    out.append(dict(c, op='delete', path=c['old_path'], old_path=None))
                elif new_ok:
                    out.append(dict(c, op='add', old_path=None))
            elif visible(c['path']):
                out.append(c)
        res['changes'] = out
        res['repo_id'] = repo_id
        return Response(res)


class FileIdView(APIView):
    authentication_classes = (TokenAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)
    throttle_classes = (UserRateThrottle,)

    def get(self, request, file_uuid):
        """Where a file or folder id is now.

        `repo_id` (optional): the library the client knows the item in; for a shared
        sub-folder (virtual library) the answer is then given in that library's paths.
        404 when the id is unknown or the user cannot see the item; 410 with deleted=true
        when the item was deleted (it may come back with the same id if restored).
        """
        if not file_id_enabled():
            return api_error(status.HTTP_404_NOT_FOUND, 'File ids are not enabled.')
        try:
            r = resolve(file_uuid)
        except Exception as e:
            logger.exception(e)
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, 'Internal Server Error')
        if not r:
            return api_error(status.HTTP_404_NOT_FOUND, 'File id not found.')

        repo_id, path = r['repo_id'], r['path']
        hint = request.GET.get('repo_id', None)
        if hint and hint != repo_id:
            v = seafile_api.get_repo(hint)
            origin_path = (v.origin_path or '').rstrip('/') if v and v.is_virtual else None
            if origin_path and v.origin_repo_id == repo_id and \
                    path.startswith(origin_path + '/'):
                repo_id, path = hint, path[len(origin_path):]

        if not seafile_api.get_repo(repo_id) or \
                not check_folder_permission(request, repo_id, _parent(path)):
            return api_error(status.HTTP_404_NOT_FOUND, 'File id not found.')

        result = {'file_uuid': file_uuid.replace('-', '').lower(), 'repo_id': repo_id,
                  'path': path, 'is_dir': r['is_dir'], 'deleted': r['deleted']}
        if r['deleted']:
            return Response(result, status=status.HTTP_410_GONE)
        return Response(result)
