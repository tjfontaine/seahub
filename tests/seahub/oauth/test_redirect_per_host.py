# -*- coding: utf-8 -*-
"""OAuth sign-in returns to the host it was started on (OAUTH_REDIRECT_HOSTS).

Upstream uses one fixed OAUTH_REDIRECT_URL, so a sign-in started on a second name of the
server finished on the first one. A request whose Host is listed in OAUTH_REDIRECT_HOSTS
uses that host in the redirect URI, for both the authorize step and the token exchange;
any other host keeps OAUTH_REDIRECT_URL.
"""
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

import seahub.settings as seahub_settings
from seahub.oauth import views

REDIRECT = 'https://files.example.org/oauth/callback/'


class RedirectUrlTest(SimpleTestCase):

    def setUp(self):
        self.factory = RequestFactory()
        p = mock.patch.object(views, 'REDIRECT_URL', REDIRECT, create=True)
        p.start()
        self.addCleanup(p.stop)

    def _hosts(self, hosts):
        p = mock.patch.object(seahub_settings, 'OAUTH_REDIRECT_HOSTS', hosts, create=True)
        p.start()
        self.addCleanup(p.stop)

    def test_listed_host_gets_its_own_callback(self):
        self._hosts(['files.example.org', 'Files.Other.Example'])
        req = self.factory.get('/oauth/login/', HTTP_HOST='files.other.example:443')
        self.assertEqual(views.get_oauth_redirect_url(req),
                         'https://files.other.example/oauth/callback/')

    def test_unlisted_host_keeps_configured_url(self):
        self._hosts(['files.other.example'])
        req = self.factory.get('/oauth/login/', HTTP_HOST='evil.example')
        self.assertEqual(views.get_oauth_redirect_url(req), REDIRECT)

    def test_no_setting_keeps_configured_url(self):
        p = mock.patch.object(seahub_settings, 'OAUTH_REDIRECT_HOSTS', [], create=True)
        p.start()
        self.addCleanup(p.stop)
        req = self.factory.get('/oauth/login/', HTTP_HOST='files.other.example')
        self.assertEqual(views.get_oauth_redirect_url(req), REDIRECT)

    def test_login_and_callback_use_per_host_uri(self):
        self._hosts(['files.other.example'])
        consts = {'ENABLE_OAUTH': True, 'CLIENT_ID': 'id', 'CLIENT_SECRET': 's',
                  'AUTHORIZATION_URL': 'https://idp.example/authorize',
                  'TOKEN_URL': 'https://idp.example/token',
                  'USER_INFO_URL': 'https://idp.example/userinfo', 'SCOPE': ['openid'],
                  'OAUTH_PROVIDER': 'idp', 'INCLUDE_CLIENT_ID': None}
        patches = [mock.patch.object(views, k, v, create=True) for k, v in consts.items()]
        session_cls = mock.MagicMock()
        session_cls.return_value.authorization_url.return_value = ('https://idp.example/a', 'st')
        session_cls.return_value.fetch_token.side_effect = RuntimeError('stop here')
        patches.append(mock.patch.object(views, 'OAuth2Session', session_cls, create=True))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

        req = self.factory.get('/oauth/login/', HTTP_HOST='files.other.example')
        req.session = {}
        resp = views.oauth_login(req)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(session_cls.call_args.kwargs['redirect_uri'],
                         'https://files.other.example/oauth/callback/')

        req = self.factory.get('/oauth/callback/?code=c&state=st', HTTP_HOST='files.other.example')
        req.session = {'oauth_state': 'st'}
        with mock.patch.object(views, 'render_error', return_value='error'):
            views.oauth_callback(req)
        self.assertEqual(session_cls.call_args.kwargs['redirect_uri'],
                         'https://files.other.example/oauth/callback/')
