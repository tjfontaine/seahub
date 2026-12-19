"""Per-library case-insensitive names (house fork).

Needs the house seafile-server fork; skips on a stock server.
"""
import json
import unittest
from unittest.mock import patch

from seaserv import seafile_api
from seahub.test_utils import BaseTestCase
from seahub.utils import house_case


class FoldKeyTest(unittest.TestCase):
    def test_vectors(self):
        cases = [
            (['Straße', 'STRASSE', 'STRAẞE'], True),
            (['été', 'été', 'ÉTÉ'], True),
            (['ﬁle.txt', 'FILE.txt'], True),
            (['İstanbul', 'istanbul'], False),
            (['ıstanbul', 'istanbul'], False),
            (['Ꭰ', 'ꭰ'], False),  # Cherokee: as glib and x/text do it
        ]
        for names, same in cases:
            keys = {house_case.fold_key(n) for n in names}
            self.assertEqual(same, len(keys) == 1, names)


@unittest.skipUnless(house_case.supported(), 'needs the house seafile-server fork')
class CaseInsensitiveNamesTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.url = '/api/v2.1/repos/%s/name-case/' % self.repo.id

    def tearDown(self):
        seafile_api.set_repo_case_insensitive(self.repo.id, False)
        self.remove_repo()

    def _names(self, path='/'):
        return sorted(d.obj_name for d in seafile_api.list_dir_by_path(self.repo.id, path))

    def test_off_by_default_and_toggle(self):
        resp = self.client.get('/api/v2.1/repos/%s/' % self.repo.id)
        self.assertFalse(json.loads(resp.content)['case_insensitive_names'])
        resp = self.client.put(self.url, json.dumps({'case_insensitive': True}), 'application/json')
        self.assertEqual(200, resp.status_code, resp.content[:300])
        self.assertTrue(json.loads(resp.content)['case_insensitive_names'])
        resp = self.client.get('/api2/repos/%s/' % self.repo.id)
        self.assertTrue(json.loads(resp.content)['case_insensitive_names'])

    def test_list_endpoints_carry_flag(self):
        seafile_api.set_repo_case_insensitive(self.repo.id, True)
        resp = self.client.get('/api/v2.1/repos/?type=mine')
        mine = [r for r in json.loads(resp.content)['repos'] if r['repo_id'] == self.repo.id]
        self.assertTrue(mine and mine[0]['case_insensitive_names'] is True, resp.content[:300])
        resp = self.client.get('/api2/repos/')
        mine = [r for r in json.loads(resp.content) if r['id'] == self.repo.id]
        self.assertTrue(mine and mine[0]['case_insensitive_names'] is True, resp.content[:300])
        seafile_api.set_repo_case_insensitive(self.repo.id, False)
        resp = self.client.get('/api/v2.1/repos/?type=mine')
        mine = [r for r in json.loads(resp.content)['repos'] if r['repo_id'] == self.repo.id]
        self.assertIs(False, mine[0]['case_insensitive_names'])

    def test_stock_library_rename_still_auto_renames(self):
        seafile_api.post_dir(self.repo.id, '/', 'Photos', self.user.username)
        seafile_api.post_dir(self.repo.id, '/', 'photos', self.user.username)
        resp = self.client.post('/api/v2.1/repos/%s/dir/?p=/photos' % self.repo.id,
                                {'operation': 'rename', 'newname': 'Photos'})
        self.assertEqual(200, resp.status_code, resp.content[:300])
        self.assertIn('Photos (1)', self._names())

    def _move_fixture(self):
        seafile_api.set_repo_case_insensitive(self.repo.id, True)
        seafile_api.post_dir(self.repo.id, '/', 'docs', self.user.username)
        seafile_api.post_empty_file(self.repo.id, '/docs/', 'Report.PDF', self.user.username)
        seafile_api.post_empty_file(self.repo.id, '/', 'report.pdf', self.user.username)

    def _assert_409(self, resp, existing='Report.PDF'):
        self.assertEqual(409, resp.status_code, resp.content[:300])
        body = json.loads(resp.content)
        self.assertEqual('name_collision', body['error_code'])
        self.assertEqual(existing, body['existing'])

    def _assert_unmoved(self):
        self.assertIn('report.pdf', self._names())
        self.assertEqual(['Report.PDF'], self._names('/docs/'))

    def test_move_onto_case_twin_is_refused(self):
        self._move_fixture()
        rid = self.repo.id
        # single moves: v2.1 and api2 file, api2 fileops
        self._assert_409(self.client.post('/api/v2.1/repos/%s/file/?p=/report.pdf' % rid,
                         {'operation': 'move', 'dst_repo': rid, 'dst_dir': '/docs'}))
        self._assert_409(self.client.post('/api2/repos/%s/file/?p=/report.pdf' % rid,
                         {'operation': 'move', 'dst_repo': rid, 'dst_dir': '/docs'}))
        self._assert_409(self.client.post('/api2/repos/%s/fileops/move/?p=/' % rid,
                         {'dst_repo': rid, 'dst_dir': '/docs/', 'file_names': 'report.pdf'}))
        # async single move (copy-move-task)
        self._assert_409(self.client.post('/api/v2.1/copy-move-task/', json.dumps({
            'src_repo_id': rid, 'src_parent_dir': '/', 'src_dirent_name': 'report.pdf',
            'dst_repo_id': rid, 'dst_parent_dir': '/docs/', 'operation': 'move',
            'dirent_type': 'file'}), 'application/json'))
        # batch moves: sync and async refuse the whole batch
        batch = json.dumps({'src_repo_id': rid, 'src_parent_dir': '/', 'dst_repo_id': rid,
                            'dst_parent_dir': '/docs/', 'src_dirents': ['report.pdf']})
        for url in ('/api/v2.1/repos/sync-batch-move-item/', '/api/v2.1/repos/async-batch-move-item/'):
            self._assert_409(self.client.post(url, batch, 'application/json'))
        # per-item batch move reports the item as failed with the collision
        resp = self.client.post('/api/v2.1/repos/batch-move-item/', json.dumps({
            'src_repo_id': rid, 'dst_repo_id': rid,
            'paths': [{'src_path': '/report.pdf', 'dst_path': '/docs/'}]}), 'application/json')
        self.assertEqual(200, resp.status_code, resp.content[:300])
        body = json.loads(resp.content)
        self.assertEqual([], body['success'])
        self.assertEqual('name_collision', body['failed'][0]['error_code'])
        self.assertEqual('Report.PDF', body['failed'][0]['existing'])
        self._assert_unmoved()

    def test_batch_move_twins_within_batch_refused(self):
        seafile_api.set_repo_case_insensitive(self.repo.id, True)
        seafile_api.post_dir(self.repo.id, '/', 'empty', self.user.username)
        seafile_api.post_dir(self.repo.id, '/', 'src', self.user.username)
        # the source folder predates the flag being checked: fold twins inside it
        seafile_api.post_empty_file(self.repo.id, '/src/', 'a.txt', self.user.username)
        seafile_api.set_repo_case_insensitive(self.repo.id, False)
        seafile_api.post_empty_file(self.repo.id, '/src/', 'A.txt', self.user.username)
        seafile_api.set_repo_case_insensitive(self.repo.id, True)
        resp = self.client.post('/api/v2.1/repos/sync-batch-move-item/', json.dumps({
            'src_repo_id': self.repo.id, 'src_parent_dir': '/src/', 'dst_repo_id': self.repo.id,
            'dst_parent_dir': '/empty/', 'src_dirents': ['a.txt', 'A.txt']}), 'application/json')
        self._assert_409(resp, existing='a.txt')
        self.assertEqual([], self._names('/empty/'))

    def test_cross_library_move_refused_copy_picks_free_name(self):
        seafile_api.post_empty_file(self.repo.id, '/', 'report.pdf', self.user.username)
        dst = self.create_repo(name='ci-dst', desc='', username=self.user.username, passwd=None)
        try:
            seafile_api.set_repo_case_insensitive(dst, True)
            seafile_api.post_empty_file(dst, '/', 'Report.PDF', self.user.username)
            self._assert_409(self.client.post('/api/v2.1/repos/%s/file/?p=/report.pdf' % self.repo.id,
                             {'operation': 'move', 'dst_repo': dst, 'dst_dir': '/'}))
            self._assert_409(self.client.post('/api/v2.1/repos/sync-batch-move-item/', json.dumps({
                'src_repo_id': self.repo.id, 'src_parent_dir': '/', 'dst_repo_id': dst,
                'dst_parent_dir': '/', 'src_dirents': ['report.pdf']}), 'application/json'))
            self.assertIn('report.pdf', self._names())
            # copies keep the free-name pick
            resp = self.client.post('/api/v2.1/repos/%s/file/?p=/report.pdf' % self.repo.id,
                                    {'operation': 'copy', 'dst_repo': dst, 'dst_dir': '/'})
            self.assertEqual(200, resp.status_code, resp.content[:300])
            names = sorted(d.obj_name for d in seafile_api.list_dir_by_path(dst, '/'))
            self.assertEqual(['Report.PDF', 'report (1).pdf'], names)
            # a move into a folder without a twin still works
            seafile_api.post_dir(dst, '/', 'in', self.user.username)
            resp = self.client.post('/api/v2.1/repos/%s/file/?p=/report.pdf' % self.repo.id,
                                    {'operation': 'move', 'dst_repo': dst, 'dst_dir': '/in'})
            self.assertEqual(200, resp.status_code, resp.content[:300])
            self.assertEqual(['report.pdf'], sorted(d.obj_name for d in seafile_api.list_dir_by_path(dst, '/in')))
        finally:
            seafile_api.remove_repo(dst)

    def test_stock_library_move_still_auto_renames(self):
        seafile_api.post_dir(self.repo.id, '/', 'docs', self.user.username)
        seafile_api.post_empty_file(self.repo.id, '/docs/', 'report.pdf', self.user.username)
        seafile_api.post_empty_file(self.repo.id, '/', 'report.pdf', self.user.username)
        resp = self.client.post('/api/v2.1/repos/%s/file/?p=/report.pdf' % self.repo.id,
                                {'operation': 'move', 'dst_repo': self.repo.id, 'dst_dir': '/docs'})
        self.assertEqual(200, resp.status_code, resp.content[:300])
        self.assertEqual(['report (1).pdf', 'report.pdf'], self._names('/docs/'))

    def test_mkdir_onto_case_twin_is_refused(self):
        seafile_api.set_repo_case_insensitive(self.repo.id, True)
        seafile_api.post_dir(self.repo.id, '/', 'Photos', self.user.username)
        rid = self.repo.id
        before = self._names()
        for name in ('photos', 'PHOTOS', 'Photos'):
            self._assert_409(self.client.post('/api/v2.1/repos/%s/dir/?p=/%s' % (rid, name),
                             {'operation': 'mkdir'}), existing='Photos')
            self._assert_409(self.client.post('/api2/repos/%s/dir/?p=/%s' % (rid, name),
                             {'operation': 'mkdir'}), existing='Photos')
        # create_parents: an exact existing parent is reused, a case twin is refused
        resp = self.client.post('/api2/repos/%s/dir/?p=/Photos/2026' % rid,
                                {'operation': 'mkdir', 'create_parents': 'true'})
        self.assertEqual(201, resp.status_code, resp.content[:300])
        self.assertEqual(['2026'], self._names('/Photos/'))
        self._assert_409(self.client.post('/api2/repos/%s/dir/?p=/photos/2027' % rid,
                         {'operation': 'mkdir', 'create_parents': 'true'}), existing='Photos')
        self.assertEqual(before, self._names())
        # a free name still works
        resp = self.client.post('/api/v2.1/repos/%s/dir/?p=/Videos' % rid, {'operation': 'mkdir'})
        self.assertEqual(200, resp.status_code, resp.content[:300])
        self.assertIn('Videos', self._names())
        # repo-token API
        from seahub.repo_api_tokens.models import RepoAPITokens
        tok = RepoAPITokens.objects.create_token('case-test', rid, self.user.username, permission='rw')
        hdr = {'HTTP_AUTHORIZATION': 'token ' + tok.token}
        self._assert_409(self.client.post('/api/v2.1/via-repo-token/dir/?path=/pHoToS',
                         {'operation': 'mkdir'}, **hdr), existing='Photos')
        self.assertNotIn('pHoToS (1)', self._names())

    @patch('seahub.api2.endpoints.admin.library_dirents.can_view_sys_admin_repo', return_value=True)
    def test_admin_mkdir_onto_case_twin_is_refused(self, _can_view):
        seafile_api.set_repo_case_insensitive(self.repo.id, True)
        seafile_api.post_dir(self.repo.id, '/', 'Photos', self.user.username)
        self.logout()
        self.login_as(self.admin)
        url = '/api/v2.1/admin/libraries/%s/dirents/?parent_dir=/' % self.repo.id
        self._assert_409(self.client.post(url, {'obj_name': 'PHOTOS', 'is_file': 'false'}),
                         existing='Photos')
        self.assertNotIn('PHOTOS (1)', self._names())

    def test_stock_library_mkdir_still_auto_renames(self):
        seafile_api.post_dir(self.repo.id, '/', 'Photos', self.user.username)
        resp = self.client.post('/api/v2.1/repos/%s/dir/?p=/Photos' % self.repo.id,
                                {'operation': 'mkdir'})
        self.assertEqual(200, resp.status_code, resp.content[:300])
        self.assertIn('Photos (1)', self._names())

    def test_merge_move_refuses_nested_case_twin(self):
        seafile_api.set_repo_case_insensitive(self.repo.id, True)
        u = self.user.username
        seafile_api.post_dir(self.repo.id, '/', 'a', u)
        seafile_api.post_dir(self.repo.id, '/', 'b', u)
        seafile_api.post_dir(self.repo.id, '/a/', 'X', u)
        seafile_api.post_empty_file(self.repo.id, '/a/X/', 'note.txt', u)
        seafile_api.post_dir(self.repo.id, '/b/', 'X', u)
        seafile_api.post_empty_file(self.repo.id, '/b/X/', 'NOTE.txt', u)
        data = json.dumps({'src_repo_id': self.repo.id, 'src_parent_dir': '/a/',
                           'src_dirent_name': 'X', 'dst_repo_id': self.repo.id,
                           'dst_parent_dir': '/b/'})
        self._assert_409(self.client.post('/api/v2.1/move-folder-merge/', data, 'application/json'),
                         existing='NOTE.txt')
        self.assertEqual(['note.txt'], self._names('/a/X/'))
        self.assertEqual(['NOTE.txt'], self._names('/b/X/'))

    def test_only_owner_or_admin(self):
        self.logout()
        self.login_as(self.admin)
        resp = self.client.put(self.url, json.dumps({'case_insensitive': True}), 'application/json')
        self.assertEqual(200, resp.status_code)  # system admin
        self.logout()
        self.login_as(self.user)
        resp = self.client.put(self.url, json.dumps({'case_insensitive': 'maybe'}), 'application/json')
        self.assertEqual(400, resp.status_code)

    def test_rename_collision_409(self):
        seafile_api.set_repo_case_insensitive(self.repo.id, True)
        seafile_api.post_dir(self.repo.id, '/', 'Photos', self.user.username)
        seafile_api.post_dir(self.repo.id, '/', 'photos (1)', self.user.username)
        # an explicit rename onto a case variant is refused (v2.1 and api2, file and dir)
        name = self.file.lstrip('/')
        for url, data in (
                ('/api/v2.1/repos/%s/file/?p=%s' % (self.repo.id, self.file), {'operation': 'rename', 'newname': 'PHOTOS'}),
                ('/api2/repos/%s/file/?p=%s' % (self.repo.id, self.file), {'operation': 'rename', 'newname': 'pHoToS'}),
                ('/api/v2.1/repos/%s/dir/?p=%s' % (self.repo.id, self.folder), {'operation': 'rename', 'newname': 'PHOTOS (1)'}),
                ('/api2/repos/%s/dir/?p=%s' % (self.repo.id, self.folder), {'operation': 'rename', 'newname': 'photos'})):
            resp = self.client.post(url, data)
            self.assertEqual(409, resp.status_code, (url, resp.status_code, resp.content[:300]))
            body = json.loads(resp.content)
            self.assertEqual('name_collision', body['error_code'])
            self.assertIn(body['existing'], ('Photos', 'photos (1)'))
        self.assertIn(name, self._names())
        self.assertNotIn('PHOTOS (2)', self._names())
        self.assertNotIn('PHOTOS (1) (1)', self._names())
        # a case-only rename of the same item is allowed
        resp = self.client.post('/api/v2.1/repos/%s/dir/?p=/Photos' % self.repo.id,
                                {'operation': 'rename', 'newname': 'PhOtOs'})
        self.assertEqual(200, resp.status_code, resp.content[:300])
        self.assertIn('PhOtOs', self._names())

    def test_collision_maps_to_409(self):
        from pysearpc import SearpcError
        from seahub.utils.preconditions import failure_response
        seafile_api.set_repo_case_insensitive(self.repo.id, True)
        seafile_api.post_dir(self.repo.id, '/', 'Straße', self.user.username)
        try:
            seafile_api.post_dir(self.repo.id, '/', 'STRASSE', self.user.username)
        except SearpcError as e:
            resp = failure_response(e)
        self.assertEqual(409, resp.status_code)
        self.assertEqual('name_collision', resp.data['error_code'])
        self.assertEqual('Straße', resp.data['existing'])
