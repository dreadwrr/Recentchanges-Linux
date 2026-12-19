import sqlcipher3
import sqlite3
import traceback
from .gpgcrypto import get_cipher_key
from .gpgcrypto import wrap_key
# 12/18/2026


COLUMNS = [
    'timestamp TEXT',
    'filename TEXT',
    'changetime TEXT',
    'inode INTEGER',
    'accesstime TEXT',
    "checksum TEXT",
    'entropy REAL',
    'mime_id INTEGER',
    'filesize INTEGER',
    'symlink TEXT',
    'owner TEXT',
    '`group` TEXT',
    'permissions TEXT',
    'casmod TEXT',
    'target TEXT',
    'lastmodified TEXT',
    'hardlinks INTEGER'
]


def create_search_tables(c):

    sql = """
        CREATE TABLE IF NOT EXISTS searches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            searchtime TEXT,
            thetime TEXT,
            argf BOOLEAN
        )
    """
    c.execute(sql)

    columns = [
        'id INTEGER PRIMARY KEY',
        'search_id INTEGER',
        'timestamp TEXT',
        'filename TEXT',
        'casmod TEXT',
        '''FOREIGN KEY (search_id) REFERENCES searches(id)
            ON DELETE CASCADE'''
    ]

    col_str = ',\n      '.join(columns)

    sql = f'''
    CREATE TABLE IF NOT EXISTS prev_searches (
        {col_str}
    )
    '''

    c.execute(sql)
    c.execute('CREATE INDEX IF NOT EXISTS idx_search_id ON prev_searches(search_id)')
# unique_columns = ('search_id', 'timestamp', 'filename')
# unique_str = ', '.join(unique_columns)
# {col_str},
# UNIQUE({unique_str})


def create_logs_table(c, unique_columns, add_column=None):
    columns = [
        'id INTEGER PRIMARY KEY AUTOINCREMENT',
        *COLUMNS

    ]
    if add_column:
        if isinstance(add_column, (tuple, list)):
            columns.extend(add_column)
        elif isinstance(add_column, str):
            e_cols = [col.strip() for col in add_column.split(',') if col.strip()]
            columns += e_cols
        else:
            raise TypeError("add_column must be str, tuple, or list")

    col_str = ',\n      '.join(columns)
    unique_str = ', '.join(unique_columns)
    sql = f'''
    CREATE TABLE IF NOT EXISTS logs (
    {col_str},
    UNIQUE({unique_str})
    )
    '''
    c.execute(sql)

    sql = 'CREATE INDEX IF NOT EXISTS'

    c.execute(f'{sql} idx_logs_checksum ON logs (checksum)')
    c.execute(f'{sql} idx_logs_filename ON logs (filename)')
    # c.execute(f'{sql} idx_logs_checksum_filename ON logs (checksum, filename)')
    c.execute(f'{sql} idx_logs_collision ON logs (checksum, filesize, filename)')

    create_search_tables(c)


def create_sys_variant(c, table_name, columns, unique_columns):
    col_str = ',\n      '.join(columns)
    unique_str = ', '.join(unique_columns)
    sql = f'''
    CREATE TABLE IF NOT EXISTS {table_name} (
      {col_str},
      UNIQUE({unique_str})
    )
    '''
    c.execute(sql)

    if table_name.startswith('sys2'):
        c.execute(f"CREATE INDEX IF NOT EXISTS idx_{table_name}_filename_ts ON {table_name} (filename, timestamp DESC)")
        c.execute(f'CREATE INDEX IF NOT EXISTS idx_{table_name}_checksum_filename ON {table_name} (checksum, filename)')  # Composite


def create_scan_tables(c):
    """ Used to store previous scans to dynamically append to diff file
          this allows it to be secure persistent and organized """
    sql = """
        CREATE TABLE IF NOT EXISTS scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scantime TEXT UNIQUE
        )
    """
    c.execute(sql)

    columns = [
        'id INTEGER PRIMARY KEY',
        'scan_id INTEGER REFERENCES scans(id)',
        'basedir TEXT',
        *COLUMNS,
        'count INTEGER',
        'mtime_us INTEGER',
        '''FOREIGN KEY (scan_id) REFERENCES scans(id)
            ON DELETE CASCADE'''
    ]

    col_str = ',\n      '.join(columns)

    sql = f'''
    CREATE TABLE IF NOT EXISTS scan_entries (
        {col_str}
    )
    '''
    c.execute(sql)
    c.execute('CREATE INDEX IF NOT EXISTS idx_scan_id ON scan_entries(scan_id)')
    c.execute('CREATE INDEX IF NOT EXISTS idx_basedir ON scan_entries(basedir)')


def create_sys_tables(c, sys_tables):
    sys_a, sys_b = sys_tables
    columns = [
        'id INTEGER PRIMARY KEY AUTOINCREMENT',
        *COLUMNS,
        'count INTEGER',
        'mtime_us INTEGER'
    ]

    create_sys_variant(c, sys_a, columns, ('filename',))
    create_sys_variant(c, sys_b, columns, ('timestamp', 'filename', 'changetime', 'checksum'))
    create_scan_tables(c)


def create_table_cache(c, table, unique_columns):
    columns = [
        'id INTEGER PRIMARY KEY AUTOINCREMENT',
        'modified_time TEXT',
        'filename TEXT',
        'file_count INTEGER',
        'idx_count INTEGER',
        'idx_bytes INTEGER',
        'max_depth INTEGER',
        'type TEXT',
        'target TEXT'
    ]

    col_str = ',\n      '.join(columns)
    unique_str = ', '.join(unique_columns)

    sql = f'''
    CREATE TABLE IF NOT EXISTS {table} (
      {col_str},
      UNIQUE({unique_str})
    )
    '''
    c.execute(sql)

    c.execute(f'CREATE INDEX IF NOT EXISTS idx_cache_idx_count ON {table} (idx_count)')
    c.execute(f'CREATE INDEX IF NOT EXISTS idx_cache_modified_time ON {table} (modified_time)')
    c.execute(f'CREATE INDEX IF NOT EXISTS idx_cache_idx_count_modified_time ON {table} (idx_count, modified_time)')  # composite


def create_conn(database, key_file, email, user=None, key=None):

    p = bytearray(32)

    if not key:
        p = get_cipher_key(key_file, email, user)  # email was added
        k = wrap_key(p)
    else:
        k = key

    if k:

        p[:] = b'\x00' * len(p)
        conn = sqlcipher3.connect(database)
        conn.set_key(k)
        conn.execute("PRAGMA foreign_keys = ON")
        k[:] = b'\x00' * len(k)

        # conn.execute(f'PRAGMA key = "x\'{p.hex()}\'"')
        # conn.set_key(f"x'{p.hex()}'")
        # conn.set_key(b"x'" + p.hex().encode() + b"'")
        # p = None
        return conn
    else:
        raise RuntimeError("Find out why not decrypting. If unable to fix call: recentchanges reset  . unable to decrypt file:", key_file)


def create_db(database, key_file, sys_tables, email, user=None, action=None, key=None):

    print('Initializing database...')

    conn = create_conn(database, key_file, email, user=user, key=key)

    c = conn.cursor()

    create_logs_table(c, ('timestamp', 'filename', 'changetime', 'checksum'), ['mtime_us INTEGER'])

    create_sys_tables(c, sys_tables)  # sys and sys2

    tables = [
        '''
        CREATE TABLE mime_types (
            id INTEGER PRIMARY KEY,
            mime TEXT UNIQUE NOT NULL,
            mime_primary TEXT,
            mime_subtype TEXT
        )
        ''',
        '''
        CREATE TABLE IF NOT EXISTS stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT,
            timestamp TEXT,
            filename TEXT,
            creationtime TEXT,
            UNIQUE(timestamp, filename, creationtime)
        )
        ''',
        '''
        CREATE TABLE IF NOT EXISTS extn (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            extension TEXT,
            timestamp TEXT,
            notes TEXT,
            history TEXT,
            UNIQUE(extension)
        )
        ''',
        '''
        CREATE TABLE IF NOT EXISTS analytics (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            total_files INTEGER NOT NULL DEFAULT 0,
            total_time INTEGER NOT NULL DEFAULT 0,
            last_start INTEGER
        )
        '''
    ]

    for sql in tables:
        c.execute(sql)

    # used to store settings/note
    c.execute('''
    INSERT OR IGNORE INTO extn (id, extension, timestamp, notes)
    VALUES (1, '', '', '')
    ''')
    conn.commit()
    if action:
        return (conn)
    else:
        conn.close()


def query_database(dbopt, sql, params=None, iqt=False):
    """ not in use """
    conn = cur = None
    try:
        conn = sqlite3.connect(dbopt)
        cur = conn.cursor()

        if params is not None:
            cur.execute(sql, params)
        else:
            cur.execute(sql)

        return cur.fetchall()

    except (sqlite3.Error, Exception) as e:
        print(f"Problem retrieving data for dirwalker.py in query_database. database {dbopt} {type(e).__name__} error: {e}")
        return None
    finally:
        clear_conn(conn, cur)


def execute_query(dbopt, sql, params=None, iqt=False):
    """ not in use """
    conn = cur = None
    try:
        conn = sqlite3.connect(dbopt)
        cur = conn.cursor()

        if params is not None:
            cur.execute(sql, params)
        else:
            cur.execute(sql)

        conn.commit()

    except (sqlite3.Error, Exception) as e:
        print(f"Problem retrieving data for dirwalker.py in execute_query. database {dbopt} {type(e).__name__} error: {e}")
        return None
    finally:
        clear_conn(conn, cur)


def insert(log, conn, c, table, last_column, add_column=None):  # Log

    columns = [
        'timestamp', 'filename', 'changetime', 'inode', 'accesstime',
        'checksum', 'entropy', 'mime_id', 'filesize', 'symlink',
        'owner', '`group`', 'permissions', 'casmod', 'target',
        'lastmodified', 'hardlinks', last_column
    ]
    if add_column:
        columns.append(add_column)

    placeholders = ', '.join(['?'] * len(columns))
    col_str = ', '.join(columns)

    c.executemany(
        f'INSERT OR IGNORE INTO {table} ({col_str}) VALUES ({placeholders})',
        log
    )

    if table == 'logs':
        blank_row = tuple([None] * len(columns))
        c.execute(
                f'INSERT INTO {table} ({col_str}) VALUES ({", ".join(["?"]*len(columns))})',
                blank_row
        )


def insert_if_not_exists(action, timestamp, filename, creationtime, conn, c):  # Stats
    timestamp = timestamp or None
    c.execute('''
    INSERT OR IGNORE INTO stats (action, timestamp, filename, creationtime)
    VALUES (?, ?, ?, ?)
    ''', (action, timestamp, filename, creationtime))


def insert_cache(log, table, conn):

    columns = [
        'modified_time', 'filename', 'file_count', 'idx_count', 'idx_bytes', 'max_depth', 'type', 'target'
    ]
    placeholders = ', '.join(['?'] * len(columns))
    col_str = ', '.join(columns)
    sql = f'INSERT OR IGNORE INTO {table} ({col_str}) VALUES ({placeholders})'
    # try:
    # with conn:
    conn.executemany(sql, log)
    return True
    # except sqlcipher3.Error as e:
    #     print(f"insert failed for table {table} in insert_cache dirwalker: {e}")
    # return False


def update_cache(keys, conn, table):
    try:
        with conn:
            c = conn.cursor()
            columns = ['modified_time', 'filename', 'file_count', 'idx_bytes', 'max_depth', 'type', 'target']
            placeholders = ', '.join(['?'] * len(columns))
            col_str = ', '.join(columns)

            sql = f'''
            INSERT INTO {table} ({col_str})
            VALUES ({placeholders})
            ON CONFLICT(filename) DO UPDATE SET
                modified_time = excluded.modified_time,
                file_count = excluded.file_count,
                type = excluded.type,
                target = excluded.target
            '''
            c.executemany(sql, keys)
            return True
    except sqlcipher3.Error as e:
        print(f"Error updating {table} table: {e} {type(e).__name__}")
    return False


def get_sys_changes(cursor, sys_a, sys_b):

    query = f"""
    SELECT
        timestamp,
        filename,
        changetime,
        inode,
        accesstime,
        checksum,
        entropy,
        mime_id,
        filesize,
        symlink,
        owner,
        `group`,
        permissions,
        casmod,
        target,
        lastmodified,
        hardlinks,
        count
    FROM {sys_b} AS b
    WHERE b.timestamp = (
        SELECT MAX(timestamp)
        FROM {sys_b}
        WHERE filename = b.filename
    )
    UNION ALL
    SELECT
        a.timestamp,
        a.filename,
        a.changetime,
        a.inode,
        a.accesstime,
        a.checksum,
        a.entropy,
        a.mime_id,
        a.filesize,
        a.symlink,
        a.owner,
        a.`group`,
        a.permissions,
        a.casmod,
        a.target,
        a.lastmodified,
        a.hardlinks,
        a.count
    FROM {sys_a} AS a
    WHERE NOT EXISTS (
        SELECT 1
        FROM {sys_b} AS b
        WHERE b.filename = a.filename
    )
    """

    cursor.execute(query)
    combined_rows = cursor.fetchall()
    return combined_rows


def table_has_data(conn, table_name):
    c = conn.cursor()
    c.execute("""
        SELECT name FROM sqlite_master
        WHERE type='table' AND name=?
    """, (table_name,))
    if not c.fetchone():
        c.close()
        return False
    c.execute(f"SELECT 1 FROM {table_name} LIMIT 1")
    res = c.fetchone() is not None
    c.close()
    return res


def dbtable_has_data(dbopt, dbtarget, email, table_name):
    conn = None
    cur = None
    try:
        conn = create_conn(dbopt, dbtarget, email)
        return table_has_data(conn, table_name)

    except sqlcipher3.OperationalError:
        return False
    except (sqlcipher3.Error, Exception) as e:
        print(f"Problem with {dbopt}:", e)
        return False
    finally:
        clear_conn(conn, cur)


def clear_sys_profile(conn, cur, basedir, sys_tables, cache_table, systimeche, log_fn=print):

    del_tables = sys_tables + (cache_table,) + (systimeche,)

    cur_tbl = ""
    try:
        for tbl in del_tables:
            cur_tbl = tbl
            cur.execute(f"DROP TABLE IF EXISTS {tbl}")

        # 06/15/2026 remove scan history for the profile
        # without using foreign keys
        # cur.execute("DELETE FROM scan_entries WHERE basedir = ?", (basedir,))
        # cur.execute("DELETE FROM scans WHERE id NOT IN (SELECT DISTINCT scan_id FROM scan_entries)")

        # 12/18/2026
        # use foreign keys
        cur.execute("""
            DELETE FROM scans
            WHERE id IN (
                SELECT DISTINCT scan_id
                FROM scan_entries
                WHERE basedir = ?
            )
        """, (basedir,))

        conn.commit()
        # for tbl in (del_tables):
        #     cur.execute("""
        #         SELECT name FROM sqlite_master
        #         WHERE type='table' AND name=?
        #     """, (tbl,))
        #     if cur.fetchone():
        #         cur_tbl = tbl
        #         cur.execute(f"DELETE FROM {tbl}")
        #       try:
        #         cur.execute("DELETE FROM sqlite_sequence WHERE name=?", (tbl,))
        #       except sqlite3.OperationalError:
        #         pass
        #
        # conn.commit()
        return True
    except Exception as e:
        if conn:
            conn.rollback()

        log_fn(f"Failed clearing {cur_tbl} table {type(e).__name__}: {e}")
        return False


def table_exists(conn, table_name):
    c = conn.cursor()
    c.execute("""
        SELECT name FROM sqlite_master
        WHERE type='table' AND name=?
    """, (table_name,))
    if not c.fetchone():
        c.close()
        return False
    return True


def clear_table(table, conn, cur, quiet=False):
    # try:
    cur.execute(f"DELETE FROM {table}")
    try:
        cur.execute("DELETE FROM sqlite_sequence WHERE name=?", (table,))
    except sqlcipher3.OperationalError:
        pass
    if not quiet:
        print(f"{table} table cleared.")
    return True
    # except sqlcipher3.Error as e:
    #     if conn:
    #         conn.rollback()
    #     print(f"clear_table problem while clearing table {table} {type(e).__name__}: {e}")
    # return False


def dbclear_sys_profile(dbopt, sys_tables, cache_table, systimeche):
    """ Template not currently used """
    # Drop system time table
    fn = "dbclear_sys_profile"
    del_tables = sys_tables + (cache_table,) + (systimeche,)

    cur_tbl = ""
    conn = cur = None
    try:
        conn = sqlite3.connect(dbopt)
        cur = conn.cursor()

        for tbl in del_tables:
            cur_tbl = tbl
            cur.execute(f"DROP TABLE IF EXISTS {tbl}")
        conn.commit()

        return True
    except (sqlite3.Error, Exception) as e:
        if conn:
            conn.rollback()
        print(f"Failed clearing {cur_tbl} table {fn} {type(e).__name__}: {e}")
    finally:
        clear_conn(conn, cur)
    return False


def dbtable_exists(dbopt, table_name):
    """ Template not currently used """
    fn = "dbtable_exists"
    conn = None
    cur = None
    try:
        conn = sqlite3.connect(dbopt)
        return table_exists(conn, table_name)
    except sqlite3.OperationalError as e:
        print(f"OperationalError {dbopt} connection problem {fn}:", e)
        return False
    except (sqlite3.Error, Exception) as e:
        print(f"Problem with {dbopt} general error {fn}:", e)
        return False
    finally:
        clear_conn(conn, cur)


def dbclear_table(dbopt, table_name):
    """ Template not currently used """
    fn = "dbclear_table"
    conn = None
    cur = None
    try:
        conn = sqlite3.connect(dbopt)
        cur = conn.cursor()
        if table_has_data(conn, table_name):
            if not clear_table(table_name, conn, cur, True):
                return False
            conn.commit()
        return True
    except sqlite3.OperationalError as e:
        print(f"OperationalError {dbopt} connection problem {fn}:", e)
        return False
    except (sqlite3.Error, Exception) as e:
        print(f"Problem with {dbopt} general error {fn}:", e)
        return False
    finally:
        clear_conn(conn, cur)


def rmv_table(table, conn, cur, quiet=False):
    try:
        cur.execute(f"DROP TABLE IF EXISTS {table}")
        conn.commit()
        if not quiet:
            print(f"{table} table cleared.")
        return True
    except sqlcipher3.Error as e:
        conn.rollback()
        print(f"problem while removing table {table}", e)
    return False


def collision_check(xdata, modified, cerr, sys_tables, c, ps):
    reported = set()
    csum = False
    if not xdata:
        return False

    current_rows = set()
    for record in xdata:
        if not record or len(record) < 9:
            continue
        filename = record[1]
        file_hash = record[5]
        file_size = record[8]
        if not (filename and file_hash and file_size):
            continue

        action = modified.get(filename)

        if action in ("Replaced", "Modified"):
            current_rows.add((filename, file_hash, file_size))

    if not current_rows:
        return False

    try:
        c.execute(
            """
            CREATE TEMP TABLE IF NOT EXISTS current_search_collisions (
                filename TEXT NOT NULL,
                checksum TEXT NOT NULL,
                filesize INTEGER NOT NULL
            )
            """
        )
        c.execute("DELETE FROM current_search_collisions")
        c.executemany(
            "INSERT INTO current_search_collisions (filename, checksum, filesize) VALUES (?, ?, ?)",
            list(current_rows),
        )

        if ps:
            tables = ['logs'] + list(sys_tables or [])

            db_rows_sql = " UNION ALL ".join([
                f"SELECT filename, checksum, filesize FROM {t} WHERE checksum IS NOT NULL" for t in tables
            ])

        else:
            db_rows_sql = "SELECT filename, checksum, filesize FROM logs WHERE checksum IS NOT NULL"

        c.execute(
            f"""
            WITH db_rows AS (
                {db_rows_sql}
            )
            SELECT DISTINCT
                cur.filename,
                db.filename,
                cur.checksum,
                cur.filesize,
                db.filesize
            FROM current_search_collisions cur
            JOIN db_rows db
                ON db.checksum = cur.checksum
            WHERE db.filename != cur.filename
              AND db.filesize != cur.filesize
            """
        )
        colcheck = c.fetchall()
    except sqlcipher3.DatabaseError as e:
        print(f"Database error in collision detection: {type(e).__name__} : {e}")
        return csum

    if colcheck:
        try:
            with open(cerr, "a", encoding="utf-8") as f:
                for filename, other_file, file_hash, size1, size2 in colcheck:
                    pair = tuple(sorted([filename, other_file]))
                    if pair not in reported:
                        csum = True
                        print(f"COLLISION: {filename} {size1} vs {other_file} {size2} | Hash: {file_hash}", file=f)
                        reported.add(pair)
        except IOError as e:
            print(f"Failed to write collisions: {e} {type(e).__name__}  \n{traceback.format_exc()}")
    return csum


def collision(cursor, is_sys, sys_tables=None):
    """ used for collision function in pyfunctions """
    if is_sys:
        tables = ['logs'] + list(sys_tables or [])
        union_sql = " UNION ALL ".join([
            f"SELECT filename, checksum, filesize FROM {t} WHERE checksum IS NOT NULL" for t in tables
        ])
        query = f"""
            WITH combined AS (
                {union_sql}
            )
            SELECT a.filename, b.filename, a.checksum, a.filesize, b.filesize
            FROM combined a
            JOIN combined b
            ON a.checksum = b.checksum
            AND a.filename < b.filename
            AND a.filesize != b.filesize
            ORDER BY a.checksum, a.filename
        """
    else:
        query = """
            SELECT a.filename, b.filename, a.checksum, a.filesize, b.filesize
            FROM logs a
            JOIN logs b
            ON a.checksum = b.checksum
            AND a.filename < b.filename
            AND a.filesize != b.filesize
            WHERE a.checksum IS NOT NULL
            ORDER BY a.checksum, a.filename
        """
    cursor.execute(query)
    return cursor.fetchall()


# def collisions(xdata, cerr, c, ps):
#     """ return collisions from the database. see above not used currently """
#     reported = set()
#     csum = False
#     colcheck = collision(c, ps)

#     if colcheck:

#         collision_map = defaultdict(set)
#         for a_filename, b_filename, file_hash, size_a, size_b in colcheck:
#             collision_map[a_filename, file_hash].add((b_filename, file_hash, size_a, size_b))
#             collision_map[b_filename, file_hash].add((a_filename, file_hash, size_b, size_a))
#         try:
#             with open(cerr, "a", encoding="utf-8") as f:
#                 for record in xdata:
#                     filename = record[1]
#                     checks = record[5]
#                     size_non_zero = record[6]
#                     if size_non_zero:
#                         key = (filename, checks)
#                         if key in collision_map:
#                             for other_file, file_hash, size1, size2 in collision_map[key]:
#                                 pair = tuple(sorted([filename, other_file]))
#                                 if pair not in reported:
#                                     csum = True
#                                     print(f"COLLISION: {filename} {size1} vs {other_file} {size2} | Hash: {file_hash}", file=f)
#                                     reported.add(pair)
#         except IOError as e:
#             print(f"Failed to write collisions: {e} {type(e).__name__}  \n{traceback.format_exc()}")
#     return collision_map, csum


def detect_copy(filename, inode, checksum, sys_tables, cursor, ps):
    if ps:
        sys_a, sys_b = sys_tables
        query = f"""
            SELECT filename, inode FROM logs WHERE checksum = ?
            UNION ALL
            SELECT filename, inode FROM {sys_a} WHERE checksum = ?
            UNION ALL
            SELECT filename, inode FROM {sys_b} WHERE checksum = ?
        """
        cursor.execute(query, (checksum, checksum, checksum))
    else:
        query = '''
            SELECT filename, inode
            FROM logs
            WHERE checksum = ?
        '''
        cursor.execute(query, (checksum,))

    candidates = cursor.fetchall()

    for row in candidates:

        _, o_inode = row
        # if o_filename != filename or o_inode != inode:
        #    return True
        if int(o_inode) != inode:
            return True
    return False


def get_recent_changes(filename, cursor, table, e_cols=None):
    columns = [
        "timestamp", "filename", "changetime", "inode",
        "accesstime", "checksum", "entropy", "mime_id",
        "filesize", "symlink", "owner", "`group`",
        "permissions", "casmod", "target"
    ]
    if e_cols:
        if isinstance(e_cols, str):
            e_cols = [col.strip() for col in e_cols.split(',') if col.strip()]
        columns += e_cols

    col_str = ", ".join(columns)

    query = f'''
        SELECT {col_str}
        FROM {table}
        WHERE filename = ?
        ORDER BY timestamp DESC
        LIMIT 1
    '''
    cursor.execute(query, (filename,))
    return cursor.fetchone()


def get_recent_sys(filename, cursor, sys_tables, e_cols=None):
    sys_a, sys_b = sys_tables

    columns = [
        "timestamp", "filename", "changetime", "inode",
        "accesstime", "checksum", "entropy", "mime_id",
        "filesize", "symlink", "owner", "`group`",
        "permissions", "casmod", "target"
    ]
    if e_cols:
        if isinstance(e_cols, str):
            e_cols = [col.strip() for col in e_cols.split(',') if col.strip()]
        columns += e_cols

    col_str = ", ".join(columns)

    cursor.execute(f'''
        SELECT {col_str}
        FROM {sys_b}
        WHERE filename = ?
        ORDER BY timestamp DESC
        LIMIT 1
    ''', (filename,))
    row = cursor.fetchone()
    if row:
        return row
    cursor.execute(f'''
        SELECT {col_str}
        FROM {sys_a}
        WHERE filename = ?
        LIMIT 1
    ''', (filename,))
    return cursor.fetchone()


def increment_f(conn, c, sys_tables, records, logger=None):

    sys_b = sys_tables[1]

    sql_insert = f"""
        INSERT OR IGNORE INTO {sys_b} (
            timestamp, filename, changetime, inode, accesstime, checksum,
            entropy, mime_id, filesize, symlink, owner, `group`, permissions,
            casmod, target, lastmodified, hardlinks, count, mtime_us
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    try:

        c.executemany(sql_insert, records)

        return True
    except sqlcipher3.OperationalError as e:
        err = f"increment_f failed to insert changes in sys_b {e}"
        print(err)
        if logger:
            logger.error(err, exc_info=True)
    except Exception as e:
        err = f"Error increment_f table {sys_b}: {type(e).__name__} {e}"  # \n{traceback.format_exc()}
        print(err)
        if logger:
            logger.error(err, exc_info=True)
    return None


def get_mime_map(cur):

    mime_to_info = {}
    id_to_info = {}
    cur.execute("SELECT id, mime, mime_primary, mime_subtype FROM mime_types")

    for row in cur:
        info = {
            "id": row[0],
            "mime": row[1],
            "primary": row[2],
            "subtype": row[3],
        }

        mime_to_info[row[1]] = info
        id_to_info[row[0]] = info

    return mime_to_info, id_to_info


def insert_mimes(cur, new_mime_rows):
    if not new_mime_rows:
        return
    cur.executemany(
        "INSERT INTO mime_types (id, mime, mime_primary, mime_subtype) VALUES (?, ?, ?, ?)",
        new_mime_rows
    )


def get_unique_files(c):
    # How many unique files are in the logs table
    unique_files = c.execute(
        "SELECT COUNT(DISTINCT filename) FROM logs WHERE filename IS NOT NULL"
    ).fetchone()[0]
    return unique_files


def insert_files_time(c, total_files, total_time):
    total_time_int = int(total_time * 1000)
    c.execute("""
        INSERT INTO analytics (id, total_files, total_time)
        VALUES (1, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            total_files = total_files + excluded.total_files,
            total_time = total_time + excluded.total_time;
    """, (total_files, total_time_int))


def get_lifetime_throughput(c):
    throughput = 0
    total_files, total_time = c.execute("""
        SELECT total_files, total_time
        FROM analytics
    """).fetchone()

    if total_files and total_time:

        total_time_float = total_time / 1_000

        throughput = total_files / total_time_float

    return throughput


def clear_conn(conn, cur):
    # if cur and conn is None:
    #     print("Warning: cursor exists with no connection")
    for obj, name in ((cur, "cursor"), (conn, "connection")):
        try:
            if obj:
                obj.close()
        except Exception as e:
            print(f"Warning: failed to close {name}: {e}")
