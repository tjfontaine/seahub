# Copyright (c) 2012-2016 Seafile Ltd.
"""Convert Seahub's utf8mb3 tables to utf8mb4, so names with emoji (and any 4-byte UTF-8
character) can be stored and looked up (house fork; see seahub/utils/db_charset.py).

    manage.py convert_utf8mb4            # list the tables that would change (no writes)
    manage.py convert_utf8mb4 --apply    # convert them, one ALTER TABLE each

Each table is rewritten in place (ALTER TABLE ... CONVERT TO CHARACTER SET utf8mb4
COLLATE utf8mb4_general_ci); the general_ci collation keeps upstream's comparison rules
for existing text. Take a database snapshot first. Restart Seahub afterwards (the
readiness check is cached per process).
"""
from django.core.management.base import BaseCommand
from django.db import connection

from seahub.utils.db_charset import utf8mb3_tables, reset_cache


def q(name):
    return '`%s`' % name.replace('`', '``')


def text_foreign_keys():
    """Foreign keys of this database that involve a text column:
    (table, name, columns, referenced table, referenced columns, on update, on delete)."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT k.table_name, k.constraint_name, k.column_name, k.referenced_table_name, "
            "k.referenced_column_name, r.update_rule, r.delete_rule "
            "FROM information_schema.key_column_usage k "
            "JOIN information_schema.referential_constraints r "
            "ON r.constraint_schema = k.constraint_schema AND r.constraint_name = k.constraint_name "
            "AND r.table_name = k.table_name "
            "JOIN information_schema.columns c ON c.table_schema = k.table_schema "
            "AND c.table_name = k.table_name AND c.column_name = k.column_name "
            "WHERE k.table_schema = DATABASE() AND k.referenced_table_name IS NOT NULL "
            "AND c.character_set_name IS NOT NULL "
            "ORDER BY k.table_name, k.constraint_name, k.ordinal_position")
        out = {}
        for t, name, col, rt, rcol, upd, dele in cursor.fetchall():
            e = out.setdefault((t, name), [t, name, [], rt, [], upd, dele])
            e[2].append(col)
            e[4].append(rcol)
        return [tuple(v) for v in out.values()]


class Command(BaseCommand):
    help = 'Convert utf8mb3 tables of the Seahub database to utf8mb4 (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='convert (default: list only)')

    def handle(self, *args, **options):
        if connection.vendor != 'mysql':
            self.stdout.write('not MySQL/MariaDB: nothing to do')
            return
        tables = utf8mb3_tables()
        if not tables:
            self.stdout.write('all tables are utf8mb4')
            return
        if not options['apply']:
            for t in tables:
                self.stdout.write('would convert %s' % t)
            for fk in text_foreign_keys():
                self.stdout.write('would drop and re-add foreign key %s.%s' % (fk[0], fk[1]))
        else:
            # A foreign key on a text column (e.g. base_filecomment.uuid_id ->
            # tags_fileuuidmap.uuid) blocks converting either side (error 1832, even with
            # foreign_key_checks off). Drop those keys, convert, then add them back as they were.
            fks = text_foreign_keys()
            with connection.cursor() as cursor:
                for t, name, *_ in fks:
                    cursor.execute('ALTER TABLE %s DROP FOREIGN KEY %s' % (q(t), q(name)))
                    self.stdout.write('dropped foreign key %s.%s' % (t, name))
                try:
                    for t in tables:
                        cursor.execute('ALTER TABLE %s CONVERT TO CHARACTER SET utf8mb4 '
                                       'COLLATE utf8mb4_general_ci' % q(t))
                        self.stdout.write('converted %s' % t)
                finally:
                    # Put the keys back even if a conversion failed (they are not listed
                    # again once dropped, so a later run could not restore them).
                    for t, name, cols, rt, rcols, upd, dele in fks:
                        sql = ('ALTER TABLE %s ADD CONSTRAINT %s FOREIGN KEY (%s) REFERENCES %s (%s) '
                               'ON UPDATE %s ON DELETE %s' % (
                                   q(t), q(name), ', '.join(map(q, cols)), q(rt),
                                   ', '.join(map(q, rcols)), upd, dele))
                        try:
                            cursor.execute(sql)
                            self.stdout.write('re-added foreign key %s.%s' % (t, name))
                        except Exception as e:
                            self.stderr.write('FAILED to re-add %s.%s: %s\n  run by hand: %s' % (t, name, e, sql))
        reset_cache()
        left = utf8mb3_tables()
        self.stdout.write('%d table(s) %s; %d still utf8mb3' % (
            len(tables), 'converted' if options['apply'] else 'to convert', len(left)))
