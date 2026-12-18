# -*- coding: utf-8 -*-
"""Stable file and folder ids (house fork) through the web API.

These run against a real seaf-server and the seafevents file id engine (the seafevents
fork must be importable), like the rest of the upstream API tests.
"""
import json

from django.test import override_settings
from django.urls import reverse

from seaserv import seafile_api

from seahub.test_utils import BaseTestCase


def _listing(test, repo_id, path='/'):
    resp = test.client.get(reverse('api-v2.1-dir-view', args=[repo_id]) + '?p=' + path)
    test.assertEqual(200, resp.status_code)
    return {d['name']: d for d in json.loads(resp.content)['dirent_list']}


def _uuid(d):
    return d.get('file_uuid') if d['type'] == 'file' else d.get('dir_uuid')


@override_settings(ENABLE_FILE_ID=True)
class FileIdListingTest(BaseTestCase):

    def setUp(self):
        self.login_as(self.user)
        self.repo_id = self.repo.id
        self.create_file_with_content('a.txt', content='hello')
        self.create_folder(repo_id=self.repo_id, parent_dir='/', dirname='d',
                           username=self.user.username)

    def tearDown(self):
        self.remove_repo()

    def test_server_info_advertises_feature(self):
        info = json.loads(self.client.get('/api2/server-info/').content)
        self.assertIn('file-id', info['features'])
        self.assertEqual(1, info['file_id_version'])

    @override_settings(ENABLE_FILE_ID=False)
    def test_disabled_changes_nothing(self):
        info = json.loads(self.client.get('/api2/server-info/').content)
        self.assertNotIn('file-id', info['features'])
        listing = _listing(self, self.repo_id)
        self.assertNotIn('file_uuid', listing['a.txt'])
        self.assertNotIn('dir_uuid', listing['d'])
        resp = self.client.get(reverse('api-v2.1-repo-file-id-changes', args=[self.repo_id]))
        self.assertEqual(404, resp.status_code)

    def test_listings_carry_ids(self):
        listing = _listing(self, self.repo_id)
        fu, du = listing['a.txt']['file_uuid'], listing['d']['dir_uuid']
        self.assertRegex(fu, r'^[0-9a-f]{32}$')
        self.assertRegex(du, r'^[0-9a-f]{32}$')
        self.assertNotEqual(fu, du)
        # api2 listing, same ids
        resp = self.client.get('/api2/repos/%s/dir/?p=/' % self.repo_id)
        old = {d['name']: d for d in json.loads(resp.content)}
        self.assertEqual(fu, old['a.txt']['file_uuid'])
        self.assertEqual(du, old['d']['dir_uuid'])
        # and again: stable
        self.assertEqual(fu, _listing(self, self.repo_id)['a.txt']['file_uuid'])

    def test_file_and_dir_detail_carry_ids(self):
        fu = _listing(self, self.repo_id)['a.txt']['file_uuid']
        du = _listing(self, self.repo_id)['d']['dir_uuid']
        resp = self.client.get('/api2/repos/%s/file/detail/?p=/a.txt' % self.repo_id)
        self.assertEqual(fu, json.loads(resp.content)['file_uuid'])
        resp = self.client.get(reverse('api-v2.1-file-view', args=[self.repo_id]) + '?p=/a.txt')
        self.assertEqual(fu, json.loads(resp.content)['file_uuid'])
        resp = self.client.get(reverse('api-v2.1-dir-detail-view', args=[self.repo_id]) + '?path=/d')
        self.assertEqual(du, json.loads(resp.content)['dir_uuid'])

    def test_rename_and_move_keep_id(self):
        fu = _listing(self, self.repo_id)['a.txt']['file_uuid']
        url = reverse('api-v2.1-file-view', args=[self.repo_id]) + '?p=/a.txt'
        resp = self.client.post(url, {'operation': 'rename', 'newname': 'b.txt'})
        self.assertEqual(200, resp.status_code)
        # the rename answer already carries the (same) id
        self.assertEqual(fu, json.loads(resp.content)['file_uuid'])
        self.assertEqual(fu, _listing(self, self.repo_id)['b.txt']['file_uuid'])
        url = reverse('api-v2.1-file-view', args=[self.repo_id]) + '?p=/b.txt'
        resp = self.client.post(url, {'operation': 'move', 'dst_repo': self.repo_id,
                                      'dst_dir': '/d'})
        self.assertEqual(200, resp.status_code)
        self.assertEqual(fu, _listing(self, self.repo_id, '/d')['b.txt']['file_uuid'])

    def test_changes_feed(self):
        url = reverse('api-v2.1-repo-file-id-changes', args=[self.repo_id])
        start = json.loads(self.client.get(url).content)
        self.assertEqual([], start['changes'])
        fu = _listing(self, self.repo_id)['a.txt']['file_uuid']
        cursor = json.loads(self.client.get(url).content)['cursor']
        self.client.post(reverse('api-v2.1-file-view', args=[self.repo_id]) + '?p=/a.txt',
                         {'operation': 'rename', 'newname': 'c.txt'})
        self.create_file_with_content('new.txt', content='n')
        page = json.loads(self.client.get(url + '?since=%d' % cursor).content)
        self.assertTrue(page['caught_up'])
        ops = [(c['op'], c['path'], c['uuid']) for c in page['changes']]
        self.assertIn(('move', '/c.txt', fu), ops)
        added = [c for c in page['changes'] if c['op'] == 'add' and c['path'] == '/new.txt']
        self.assertEqual(1, len(added))
        self.assertEqual(added[0]['uuid'], _listing(self, self.repo_id)['new.txt']['file_uuid'])
        # nothing more after the returned cursor
        again = json.loads(self.client.get(url + '?since=%d' % page['cursor']).content)
        self.assertEqual([], again['changes'])

    def test_changes_validation_and_permission(self):
        url = reverse('api-v2.1-repo-file-id-changes', args=[self.repo_id])
        self.assertEqual(400, self.client.get(url + '?since=x').status_code)
        self.assertEqual(400, self.client.get(url + '?since=-1').status_code)
        self.assertEqual(400, self.client.get(url + '?limit=0').status_code)
        page = json.loads(self.client.get(url + '?since=0&limit=100000').content)
        self.assertEqual(1000, page['limit'])
        self.logout()
        self.login_as(self.admin)
        self.assertEqual(403, self.client.get(url).status_code)

    def test_resolve(self):
        fu = _listing(self, self.repo_id)['a.txt']['file_uuid']
        resp = self.client.get(reverse('api-v2.1-file-id', args=[fu]))
        self.assertEqual(200, resp.status_code)
        r = json.loads(resp.content)
        self.assertEqual((self.repo_id, '/a.txt', False, False),
                         (r['repo_id'], r['path'], r['is_dir'], r['deleted']))
        # another user cannot learn anything about it
        self.logout()
        self.login_as(self.admin)
        self.assertEqual(404, self.client.get(reverse('api-v2.1-file-id', args=[fu])).status_code)
        self.logout()
        self.login_as(self.user)
        # deleted: 410, and the smart link API no longer answers with a pseudo path
        seafile_api.del_file(self.repo_id, '/', json.dumps(['a.txt']), self.user.username)
        resp = self.client.get(reverse('api-v2.1-file-id', args=[fu]))
        self.assertEqual(410, resp.status_code)
        self.assertTrue(json.loads(resp.content)['deleted'])
        resp = self.client.get(reverse('api-v2.1-smart-links-token', args=[
            '%s-%s-%s-%s-%s' % (fu[:8], fu[8:12], fu[12:16], fu[16:20], fu[20:])]))
        self.assertEqual(400, resp.status_code)
        self.assertEqual(404, self.client.get(
            reverse('api-v2.1-file-id', args=['0' * 32])).status_code)
