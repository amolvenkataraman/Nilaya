"""The copy from a Nilaya 2 database into a fresh 3.0 one: `manage.py port_from_v2 SOURCE`.

3.0 starts from new tables (docs/v3/DATA_MODEL.md). This reads a v2 database (a PostgreSQL URL or an SQLite file;
never written to), turns each row into its 3.0 shape and saves it into this server's empty, migrated database in
one transaction: either all of it arrives or none. Then it counts both sides and writes a report.

- source.py: the v2 database, read-only, and the helpers that turn its values into Python ones.
- core.py: the run: id maps (v2 ids that became UUIDs), batched saves, the report.
- steps.py: one function per v2 table group, in dependency order.

Photo files, thumbnails and media are not touched: their paths and hashes are copied as they are.
"""
