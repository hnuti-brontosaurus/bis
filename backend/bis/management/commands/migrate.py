from django.core.management.commands.migrate import Command as MigrateCommand
from django.db import connections, transaction

# The game book apps were renamed from game_book and game_book_categories.
# Their tables, sequences and migration history move to the new labels before Django
# plans the migrations, which would otherwise create the apps from scratch.
# game_book_categories goes first, so game_book's prefix no longer matches its
# tables. Remove once every database has migrated past the rename.
RENAMED_APPS = {
    "game_book_categories": "gamebook_categories",
    "game_book": "gamebook",
}


def rename_apps(connection):
    if "django_migrations" not in connection.introspection.table_names():
        return
    with transaction.atomic(using=connection.alias), connection.cursor() as cursor:
        for old, new in RENAMED_APPS.items():
            cursor.execute("SELECT 1 FROM django_migrations WHERE app = %s", [old])
            if not cursor.fetchone():
                continue
            prefix = f"{old}\\_%"
            cursor.execute(
                "SELECT 'TABLE', tablename FROM pg_tables WHERE tablename LIKE %s"
                " UNION ALL "
                "SELECT 'SEQUENCE', sequencename FROM pg_sequences"
                " WHERE sequencename LIKE %s",
                [prefix, prefix],
            )
            for kind, name in cursor.fetchall():
                renamed = new + name[len(old) :]
                cursor.execute(f'ALTER {kind} "{name}" RENAME TO "{renamed}"')
            cursor.execute(
                "UPDATE django_migrations SET app = %s WHERE app = %s", [new, old]
            )
            cursor.execute(
                "UPDATE django_content_type SET app_label = %s WHERE app_label = %s",
                [new, old],
            )


class Command(MigrateCommand):
    def handle(self, *args, **options):
        rename_apps(connections[options["database"]])
        super().handle(*args, **options)
