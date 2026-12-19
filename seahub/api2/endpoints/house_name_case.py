# Copyright (c) 2026 house fork
"""PUT /api/v2.1/repos/<repo_id>/name-case/ {"case_insensitive": true|false}

Turns the library's case-insensitive names on or off (house seafile-server
fork).  Only the library owner or a system admin may change it; it is off
by default.  Turning it on does not rename anything already there: names
that already collide stay, and only new collisions are refused.
"""
import logging

from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from seaserv import seafile_api

from seahub.api2.authentication import TokenAuthentication
from seahub.api2.throttling import UserRateThrottle
from seahub.api2.utils import api_error
from seahub.utils import house_case
from seahub.utils.repo import get_repo_owner

logger = logging.getLogger(__name__)


class RepoNameCaseView(APIView):
    authentication_classes = (TokenAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)
    throttle_classes = (UserRateThrottle,)

    def get(self, request, repo_id):
        repo = seafile_api.get_repo(repo_id)
        if not repo:
            return api_error(status.HTTP_404_NOT_FOUND, 'Library %s not found.' % repo_id)
        from seahub.views import check_folder_permission
        if not check_folder_permission(request, repo_id, '/'):
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')
        return Response({'case_insensitive_names': house_case.case_insensitive(repo_id)})

    def put(self, request, repo_id):
        if not house_case.supported():
            return api_error(status.HTTP_501_NOT_IMPLEMENTED,
                             'This server does not support case-insensitive names.')
        val = request.data.get('case_insensitive', None)
        if isinstance(val, str):
            val = {'true': True, 'false': False, '1': True, '0': False}.get(val.lower())
        if not isinstance(val, bool):
            return api_error(status.HTTP_400_BAD_REQUEST, 'case_insensitive must be true or false.')

        repo = seafile_api.get_repo(repo_id)
        if not repo:
            return api_error(status.HTTP_404_NOT_FOUND, 'Library %s not found.' % repo_id)
        if repo.is_virtual:
            return api_error(status.HTTP_400_BAD_REQUEST,
                             'Set this on the library, not on a shared folder.')
        username = request.user.username
        if not (request.user.is_staff or get_repo_owner(request, repo_id) == username):
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        try:
            house_case.set_case_insensitive(repo_id, val)
        except Exception as e:
            logger.error(e)
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, 'Internal Server Error')
        logger.info('library %s case-insensitive names set to %s by %s', repo_id, val, username)
        return Response({'case_insensitive_names': house_case.case_insensitive(repo_id)})
