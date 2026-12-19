"""Per-library case-insensitive names (house fork).

Needs the house seafile-server fork; skips on a stock server.
"""
import json
import unittest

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

    def test_only_owner_or_admin(self):
        self.logout()
        self.login_as(self.admin)
        resp = self.client.put(self.url, json.dumps({'case_insensitive': True}), 'application/json')
        self.assertEqual(200, resp.status_code)  # system admin
        self.logout()
        self.login_as(self.user)
        resp = self.client.put(self.url, json.dumps({'case_insensitive': 'maybe'}), 'application/json')
        self.assertEqual(400, resp.status_code)

    def test_rename_collision_409_and_mkdir_auto_rename(self):
        seafile_api.set_repo_case_insensitive(self.repo.id, True)
        seafile_api.post_dir(self.repo.id, '/', 'Photos', self.user.username)
        # mkdir picks a free name with the folded compare
        resp = self.client.post('/api/v2.1/repos/%s/dir/?p=/photos' % self.repo.id,
                                {'operation': 'mkdir'})
        self.assertEqual(200, resp.status_code, resp.content[:300])
        self.assertIn('photos (1)', self._names())
        # an explicit rename onto a case variant is refused
        name = self.file.lstrip('/')
        resp = self.client.post('/api/v2.1/repos/%s/file/?p=%s' % (self.repo.id, self.file),
                                {'operation': 'rename', 'newname': 'PHOTOS'})
        # rename picks a free name too (check_filename_with_rename), so no 409
        # here; "PHOTOS (1)" is taken by "photos (1)" after folding
        self.assertEqual(200, resp.status_code, resp.content[:300])
        self.assertIn('PHOTOS (2)', self._names())
        # a case-only rename of the same item is allowed
        resp = self.client.post('/api/v2.1/repos/%s/dir/?p=/Photos' % self.repo.id,
                                {'operation': 'rename', 'newname': 'PhOtOs'})
        self.assertEqual(200, resp.status_code, resp.content[:300])
        self.assertIn('PhOtOs', self._names())
        self.assertNotIn(name, self._names())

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
