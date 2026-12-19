"""Names outside the BMP (house fork): see seahub/utils/db_charset.py."""
from unittest import mock

from seahub.utils import db_charset, is_valid_dirent_name

EMOJI = '\U0001F600smile.txt'
MATH = '\U0001D538.txt'  # outside upstream's emoji range, same 4-byte problem


def setup_function(_):
    db_charset.reset_cache()


def test_has_non_bmp():
    assert db_charset.has_non_bmp(EMOJI)
    assert db_charset.has_non_bmp(MATH)
    assert not db_charset.has_non_bmp('café 中文.txt')


def test_names_refused_while_tables_are_utf8mb3():
    with mock.patch.object(db_charset, 'utf8mb3_tables', return_value=['base_userstarredfiles']), \
         mock.patch('seaserv.seafile_api.is_valid_filename', return_value=True):
        assert not is_valid_dirent_name(EMOJI)
        assert not is_valid_dirent_name(MATH)
        assert is_valid_dirent_name('café.txt')


def test_names_allowed_once_tables_are_utf8mb4():
    with mock.patch.object(db_charset, 'utf8mb3_tables', return_value=[]), \
         mock.patch('seaserv.seafile_api.is_valid_filename', return_value=True):
        assert is_valid_dirent_name(EMOJI)
        assert is_valid_dirent_name(MATH)


def test_db_can_store():
    with mock.patch.object(db_charset, 'utf8mb3_tables', return_value=['t']):
        assert db_charset.db_can_store('/a/b.txt')
        assert not db_charset.db_can_store('/a/' + EMOJI)
