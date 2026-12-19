"""Conditional rename, move and delete (house fork).

Needs the house seafile-server fork (seaserv with preconditions=); the
tests skip on a stock server.
"""
import json
import unittest

from seaserv import seafile_api
from seahub.test_utils import BaseTestCase
from seahub.utils import preconditions

ZERO = '0' * 40


@unittest.skipUnless(preconditions.supported(), 'needs the house seafile-server fork')
class ConditionalOpsTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.fid = seafile_api.get_file_id_by_path(self.repo.id, self.file)
        self.stale = 'f' * 40

    def tearDown(self):
        self.remove_repo()

    def _body(self, resp):
        return json.loads(resp.content)

    def test_v21_rename_stale_is_412_and_current_is_200(self):
        url = '/api/v2.1/repos/%s/file/?p=%s' % (self.repo.id, self.file)
        resp = self.client.post(url, {'operation': 'rename', 'newname': 'x.md',
                                      'expected_id': self.stale})
        self.assertEqual(412, resp.status_code, resp.content[:300])
        body = self._body(resp)
        self.assertEqual('precondition_failed', body['error_code'])
        self.assertEqual(self.fid, body['current_id'])
        self.assertEqual(self.file, body['path'])
        self.assertEqual(self.fid, seafile_api.get_file_id_by_path(self.repo.id, self.file))

        resp = self.client.post(url, {'operation': 'rename', 'newname': 'x.md',
                                      'expected_id': self.fid})
        self.assertEqual(200, resp.status_code, resp.content[:300])
        self.assertEqual(self.fid, seafile_api.get_file_id_by_path(self.repo.id, '/x.md'))

    def test_bad_expected_id_is_400(self):
        url = '/api/v2.1/repos/%s/file/?p=%s' % (self.repo.id, self.file)
        resp = self.client.post(url, {'operation': 'rename', 'newname': 'x.md',
                                      'expected_id': 'nope'})
        self.assertEqual(400, resp.status_code)
        self.assertEqual('invalid_expected_id', self._body(resp)['error_code'])

    def test_delete_stale_keeps_file(self):
        url = '/api/v2.1/repos/%s/file/?p=%s&expected_id=%s' % (self.repo.id, self.file, self.stale)
        resp = self.client.delete(url)
        self.assertEqual(412, resp.status_code, resp.content[:300])
        self.assertEqual(self.fid, self._body(resp)['current_id'])
        self.assertEqual(self.fid, seafile_api.get_file_id_by_path(self.repo.id, self.file))

    def test_empty_folder_zero_id(self):
        seafile_api.post_dir(self.repo.id, '/', 'empty', self.user.username)
        url = '/api/v2.1/repos/%s/dir/?p=/empty' % self.repo.id
        resp = self.client.post(url, {'operation': 'rename', 'newname': 'e2',
                                      'expected_id': ZERO})
        self.assertEqual(200, resp.status_code, resp.content[:300])

    def test_batch_delete_stale_deletes_nothing(self):
        name = self.file.lstrip('/')
        resp = self.client.delete('/api/v2.1/repos/batch-delete-item/',
                                  json.dumps({'repo_id': self.repo.id, 'parent_dir': '/',
                                              'dirents': [name, self.folder.lstrip('/')],
                                              'expected_ids': {name: self.stale}}),
                                  'application/json')
        self.assertEqual(412, resp.status_code, resp.content[:300])
        self.assertEqual(self.fid, seafile_api.get_file_id_by_path(self.repo.id, self.file))
        self.assertTrue(seafile_api.get_dir_id_by_path(self.repo.id, self.folder))

    def test_batch_move_stale_moves_nothing(self):
        name = self.file.lstrip('/')
        resp = self.client.post('/api/v2.1/repos/sync-batch-move-item/',
                                json.dumps({'src_repo_id': self.repo.id, 'src_parent_dir': '/',
                                            'src_dirents': [name],
                                            'dst_repo_id': self.repo.id,
                                            'dst_parent_dir': self.folder,
                                            'expected_ids': {name: self.stale}}),
                                'application/json')
        self.assertEqual(412, resp.status_code, resp.content[:300])
        self.assertEqual(self.fid, seafile_api.get_file_id_by_path(self.repo.id, self.file))

    def test_without_parameter_unchanged(self):
        url = '/api/v2.1/repos/%s/file/?p=%s' % (self.repo.id, self.file)
        resp = self.client.post(url, {'operation': 'rename', 'newname': 'y.md'})
        self.assertEqual(200, resp.status_code, resp.content[:300])
