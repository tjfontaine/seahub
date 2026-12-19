"""server-info lists the fork's server features named by the deployment (house fork)."""
from unittest import mock

from django.test import override_settings

from seahub.utils import db_charset, house_features


@override_settings(HOUSE_SERVER_FEATURES='upload-sessions, bogus,conditional-ops')
def test_only_known_features():
    with mock.patch.object(db_charset, 'db_utf8mb4_ready', return_value=False):
        assert house_features.server_features() == ['upload-sessions', 'conditional-ops']


@override_settings(HOUSE_SERVER_FEATURES='')
def test_non_bmp_names_when_tables_ready():
    with mock.patch.object(db_charset, 'db_utf8mb4_ready', return_value=True):
        assert house_features.server_features() == ['non-bmp-names']
