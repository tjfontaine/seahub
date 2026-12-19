# -*- coding: utf-8 -*-
"""Client SSO keeps the client's device fields, and its completion never answers 500.

The desktop client opens /client-sso/<token>/?shib_platform=...&shib_device_id=...; the view
sends the browser to the login page with next=/client-sso/<token>/complete/?shib_... . The
login page's SSO button used to put next into the /sso/ link decoded and unencoded, so the
device fields after the first '&' were lost, and the completion POST with one of the five
fields answered 500 (UnboundLocalError). Now the button encodes next whole, client_sso keeps
the fields server-side for the token's lifetime, and the completion uses the stored fields
for any the query lacks; partial fields give a device token with defaults when the platform
and device id are known, else the shared v1 token, with a warning.
"""
import json
import re
from unittest import mock
from urllib.parse import quote, urlencode, urlsplit, parse_qs

from django.core.cache import cache
from django.test import override_settings
from django.urls import re_path, reverse

from seahub.api2.models import Token, TokenV2
from seahub.base.models import ClientSSOToken
from seahub.oauth import views as oauth_views
from seahub.test_utils import BaseTestCase
from seahub.urls import urlpatterns as seahub_urlpatterns
from seahub.views import sso as sso_views

# seahub.urls adds the client SSO views only when CLIENT_SSO_VIA_LOCAL_BROWSER is on at import
urlpatterns = list(seahub_urlpatterns) + [
    re_path(r'^client-sso/(?P<token>[^/]+)/$', sso_views.client_sso, name='client_sso'),
    re_path(r'^client-sso/(?P<token>[^/]+)/complete/$', sso_views.client_sso_complete,
            name='client_sso_complete'),
]

DEVICE = {
    'shib_platform': 'mac',
    'shib_device_id': 'a' * 40,
    'shib_device_name': 'Test Mac & co',
    'shib_client_version': '0.1',
    'shib_platform_version': 'macos 27.0',
}


def cache_key(token):
    return 'client_sso_device_' + token


def encode_uri_component(s):
    # JavaScript's encodeURIComponent
    return quote(s, safe="-_.!~*'()")


@override_settings(ROOT_URLCONF=__name__)
class ClientSSOBase(BaseTestCase):

    def setUp(self):
        for name, value in (('CLIENT_SSO_VIA_LOCAL_BROWSER', True),):
            p = mock.patch.object(sso_views, name, value)
            p.start()
            self.addCleanup(p.stop)
        TokenV2.objects.filter(user=self.user.username).delete()
        Token.objects.filter(user=self.user.username).delete()

    def new_token(self, query=None):
        t = ClientSSOToken.objects.new()
        self.addCleanup(cache.delete, cache_key(t.token))
        url = reverse('client_sso', args=[t.token])
        if query is not None:
            url += '?' + urlencode(query)
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 302)
        return t, resp['Location']

    def complete_url(self, t, query=None):
        url = reverse('client_sso_complete', args=[t.token])
        return url + ('?' + urlencode(query) if query else '')

    def finish(self, t, query=None):
        self.login_as(self.user)
        url = self.complete_url(t, query)
        self.assertEqual(self.client.get(url).status_code, 200)
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 200)
        t = ClientSSOToken.objects.get(token=t.token)
        self.assertTrue(t.is_success())
        self.assertEqual(t.username, self.user.username)
        return t.api_key


class CompleteTest(ClientSSOBase):

    def device_token(self, key):
        return TokenV2.objects.get(key=key)

    def assert_v1(self, key):
        self.assertTrue(Token.objects.filter(key=key, user=self.user.username).exists())
        self.assertFalse(TokenV2.objects.filter(key=key).exists())

    def test_all_fields_in_query(self):
        t, _ = self.new_token(DEVICE)
        cache.delete(cache_key(t.token))
        tok = self.device_token(self.finish(t, DEVICE))
        self.assertEqual((tok.platform, tok.device_id, tok.device_name, tok.client_version,
                          tok.platform_version),
                         ('mac', 'a' * 40, 'Test Mac & co', '0.1', 'macos 27.0'))

    def test_no_fields_gives_v1(self):
        t, _ = self.new_token()
        self.assert_v1(self.finish(t))

    def test_truncated_query_uses_stored_fields(self):
        # production 2026-12-19: only the first field survived the login page
        t, _ = self.new_token(DEVICE)
        tok = self.device_token(self.finish(t, {'shib_platform': 'mac'}))
        self.assertEqual((tok.device_id, tok.device_name, tok.client_version,
                          tok.platform_version),
                         ('a' * 40, 'Test Mac & co', '0.1', 'macos 27.0'))
        self.assertIsNone(cache.get(cache_key(t.token)))

    def test_stored_fields_with_bare_complete_url(self):
        t, _ = self.new_token(DEVICE)
        tok = self.device_token(self.finish(t))
        self.assertEqual(tok.device_id, 'a' * 40)

    def test_partial_without_device_id_nothing_stored_gives_v1(self):
        t, _ = self.new_token()
        with self.assertLogs(sso_views.logger, 'WARNING') as logs:
            key = self.finish(t, {'shib_platform': 'mac'})
        self.assert_v1(key)
        self.assertTrue(any('device_id' in m for m in logs.output))

    def test_partial_with_platform_and_device_id_gets_defaults(self):
        t, _ = self.new_token()
        with self.assertLogs(sso_views.logger, 'WARNING'):
            key = self.finish(t, {'shib_platform': 'mac', 'shib_device_id': 'b' * 40})
        tok = self.device_token(key)
        self.assertEqual((tok.platform, tok.device_id, tok.device_name), ('mac', 'b' * 40, 'unknown'))

    def test_invalid_device_id_gives_v1_not_500(self):
        t, _ = self.new_token()
        bad = dict(DEVICE, shib_device_id='short')
        with self.assertLogs(sso_views.logger, 'WARNING'):
            key = self.finish(t, bad)
        self.assert_v1(key)

    def test_query_wins_over_stored(self):
        t, _ = self.new_token(DEVICE)
        tok = self.device_token(self.finish(t, dict(DEVICE, shib_device_name='Renamed')))
        self.assertEqual(tok.device_name, 'Renamed')


@override_settings(ENABLE_OAUTH=True, ROOT_URLCONF=__name__)
class NextRoundTripTest(ClientSSOBase):
    """login page -> /sso/ -> /oauth/login/ -> (IdP, mocked) -> /oauth/callback/ -> complete."""

    def setUp(self):
        super().setUp()
        consts = {'ENABLE_OAUTH': True, 'CLIENT_ID': 'id', 'CLIENT_SECRET': 's',
                  'AUTHORIZATION_URL': 'https://idp.example/authorize',
                  'REDIRECT_URL': 'http://testserver/oauth/callback/',
                  'TOKEN_URL': 'https://idp.example/token',
                  'USER_INFO_URL': 'https://idp.example/userinfo', 'SCOPE': ['openid'],
                  'OAUTH_PROVIDER': 'idp.example', 'INCLUDE_CLIENT_ID': None,
                  'ACCESS_TOKEN_IN_URI': False,
                  'OAUTH_ATTRIBUTE_MAP': {'email': (True, 'email'), 'name': (False, 'name')}}
        self.session_cls = mock.MagicMock()
        s = self.session_cls.return_value
        s.authorization_url.return_value = ('https://idp.example/authorize?state=st', 'st')
        s.fetch_token.return_value = {'access_token': 'x'}
        s._client.token = {'access_token': 'x'}
        s.get.return_value.json.return_value = {'email': self.user.username, 'name': 'Test'}
        patches = [mock.patch.object(oauth_views, k, v, create=True) for k, v in consts.items()]
        patches.append(mock.patch.object(oauth_views, 'OAuth2Session', self.session_cls, create=True))
        self.user.backend = 'seahub.base.accounts.AuthBackend'
        patches.append(mock.patch.object(oauth_views.auth, 'authenticate', return_value=self.user))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def sso_link_from_login_page(self, login_url):
        resp = self.client.get(login_url)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        m = re.search(r'let baseUrl = "([^"]*)" \+ "\?next=" \+ encodeURIComponent\("((?:[^"\\]|\\.)*)"\);', html)
        self.assertIsNotNone(m, 'SSO button does not encode next')
        # the template's escapejs output is a valid JSON string body
        next_raw = json.loads('"%s"' % m.group(2))
        return m.group(1) + '?next=' + encode_uri_component(next_raw) + '&remember_me=false'

    def test_device_fields_survive_to_complete(self):
        t, login_url = self.new_token(DEVICE)
        self.assertTrue(login_url.startswith('/accounts/login/?next='))
        expected_next = self.complete_url(t, DEVICE)
        self.assertEqual(parse_qs(urlsplit(login_url).query)['next'], [expected_next])

        sso_url = self.sso_link_from_login_page(login_url)
        q = parse_qs(urlsplit(sso_url).query)
        self.assertEqual(q['next'], [expected_next])
        self.assertEqual(q['remember_me'], ['false'])

        resp = self.client.get(sso_url)
        self.assertEqual(resp.status_code, 302)
        oauth_login = resp['Location']
        self.assertTrue(oauth_login.startswith(reverse('oauth_login') + '?'))
        self.assertEqual(parse_qs(urlsplit(oauth_login).query)['next'], [expected_next])

        resp = self.client.get(oauth_login)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.client.session['oauth_redirect'], expected_next)

        resp = self.client.get(reverse('oauth_callback') + '?code=c&state=st')
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], expected_next)

        # the fields came through the URL; drop the stored copy to prove it
        cache.delete(cache_key(t.token))
        self.assertEqual(self.client.get(expected_next).status_code, 200)
        self.assertEqual(self.client.post(expected_next).status_code, 200)
        t = ClientSSOToken.objects.get(token=t.token)
        tok = TokenV2.objects.get(key=t.api_key)
        self.assertEqual((tok.device_id, tok.device_name, tok.platform_version),
                         ('a' * 40, 'Test Mac & co', 'macos 27.0'))
