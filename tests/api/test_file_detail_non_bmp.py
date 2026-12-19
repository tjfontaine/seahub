"""api2 file/detail must not answer 500 for a name outside the BMP (house fork)."""
import json


from seaserv import seafile_api
from seahub.test_utils import BaseTestCase
from seahub.utils import db_charset


class FileDetailNonBmpTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        # Upstream's production DDL: these tables are utf8mb3 (the test database is not).
        from django.db import connection
        if connection.vendor == 'mysql':
            with connection.cursor() as c:
                for t in ('base_userstarredfiles', 'tags_fileuuidmap', 'base_filecomment'):
                    c.execute('ALTER TABLE %s CONVERT TO CHARACTER SET utf8mb3 COLLATE utf8mb3_general_ci' % t)
        db_charset.reset_cache()
        self.name = '\U0001F600smile.txt'
        seafile_api.post_empty_file(self.repo.id, '/', self.name, self.user.username)

    def tearDown(self):
        self.remove_repo()

    def test_detail_of_emoji_named_file(self):
        url = '/api2/repos/%s/file/detail/?p=/%s' % (self.repo.id, self.name)
        resp = self.client.get(url)
        self.assertEqual(200, resp.status_code, resp.content[:300])
        body = json.loads(resp.content)
        self.assertEqual(self.name, body['name'])
        self.assertFalse(body['starred'])
