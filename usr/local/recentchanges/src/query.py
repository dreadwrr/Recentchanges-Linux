#!/usr/bin/env python3
import os
import sqlcipher3
import sys
import tempfile
import traceback
from collections import Counter
from datetime import datetime
from math import sin, cos, atan2, pi
from pathlib import Path
from .configfunctions import find_install
from .configfunctions import get_config
from .gpgcrypto import GPGStatus
from .gpgcrypto import get_cipher_key
from .gpgcrypto import wrap_key
from .gpgcrypto import start_user_agent
from .gpgkeymanagement import delete_gpg_keys
from .pysql import get_mime_map
from .pyfunctions import is_integer
from .pyfunctions import parse_datetime
from .rntchangesfunctions import name_of
# from .rntchangesfunctions import cprint
# 12/22/2026


def blank_count(curs):
    curs.execute('''
        SELECT COUNT(*)
        FROM logs
        WHERE (timestamp IS NULL OR timestamp = '')
        AND (filename IS NULL OR filename = '')
        AND (inode IS NULL OR inode = '')
        AND (accesstime IS NULL OR accesstime = '')
        AND (checksum IS NULL OR checksum = '')
        AND (filesize IS NULL OR filesize = '')
    ''')
    count = curs.fetchone()
    return count[0]


# ORDER BY timestamp DESC
# LIMIT ?
def dexec(cur, actname, limit):
    query = '''
    SELECT *
    FROM stats
    WHERE action = ?
    '''
    cur.execute(query, (actname,))
    return cur.fetchall()


def average_time(conn, cur):
    # original function for average access time and file activity
    # Would be inaccurate for times that wrap around ie 23:00 - 01:00
    # not in use
    cur.execute('''
    SELECT timestamp
    FROM logs
    ORDER BY timestamp ASC
    ''')
    timestamps = cur.fetchall()
    total_minutes = 0
    valid_timestamps = 0
    for timestamp in timestamps:
        if timestamp and timestamp[0]:
            current_time = datetime.strptime(timestamp[0], "%Y-%m-%d %H:%M:%S")
            total_minutes += current_time.hour * 60 + current_time.minute
            valid_timestamps += 1
    if valid_timestamps > 0:
        avg_minutes = total_minutes / valid_timestamps
        avg_hours = int(avg_minutes // 60)
        avg_minutes = int(avg_minutes % 60)
        avg_time = f"{avg_hours:02d}:{avg_minutes:02d}"
        return avg_time
    return "N/A"


def clock_average(rows):
    sum_sin = 0
    sum_cos = 0
    n = 0

    for r in rows:
        if not r or not r[0]:
            continue

        # seconds = int(r[0]) % 86400  # time of day only
        dt = datetime.fromtimestamp(int(r[0]))  # local time

        seconds = (
            dt.hour * 3600 +
            dt.minute * 60 +
            dt.second
        )
        angle = 2 * pi * seconds / 86400

        sum_sin += sin(angle)
        sum_cos += cos(angle)
        n += 1

    if n == 0 or (sum_sin**2 + sum_cos**2)**0.5 / n < 1e-10:
        return "N/A", ""

    angle = atan2(sum_sin, sum_cos)
    if angle < 0:
        angle += 2 * pi

    avg_seconds = angle * 86400 / (2 * pi)

    hours = int(avg_seconds // 3600)
    minutes = int((avg_seconds % 3600) // 60)
    half = "top of the hour" if minutes < 30 else "bottom of the hour"

    return f"{hours:02d}:{minutes:02d}", half


def search_times(cur):
    groups, current = [], []

    # keep order exactly as in database with id column sort
    cur.execute("""
        SELECT timestamp
        FROM logs
        ORDER BY id
    """)
    rows = cur.fetchall()

    for row in rows:
        ts = row[0]

        is_blank = (ts is None or ts == "")

        if is_blank:
            if current:
                groups.append(current)
                current = []
            continue

        dt = parse_datetime(ts)
        if dt:
            current.append([dt.timestamp(),])

    if current:
        groups.append(current)

    # first timestamp or start of each search
    first_times = [group[0] for group in groups if group]

    return first_times


def main(appdata_local=None, home_dir=None, user=None, email=None, reset=None, database=None, log_fn=print):

    if not database:

        if not appdata_local:
            appdata_local = find_install()

        # if shutil.which("gpg") is None:
        #     set_gpg(appdata_local, "gpg")
        # if not check_for_gpg():
        #     log_fn("Unable to verify gpg in path. Likely path was partially initialized. quitting")
        #     return 1

        config, toml_file, json_file, home_dir, xdg_config, xdg_runtime, xdg_state, user, uid, gid = get_config(appdata_local, user, platform="Linux")
        if not config:
            return 1
        email = config['backend']['email']

    pst_data = Path(home_dir) / ".local" / "share" / "recentchanges"
    flth = pst_data / "flth.csv"
    dbtarget = pst_data / "recent.gpg"
    cache_f = pst_data / "ctimecache.gpg"
    cache_s = pst_data / "systimeche.gpg"

    output = name_of(dbtarget, '.db')
    flth = str(flth)
    dbtarget = str(dbtarget)

    result = False
    error_msg = None

    if reset:

        return delete_gpg_keys(user, email, dbtarget, cache_f, cache_s, flth, toml_file, json_file)

    try:

        with tempfile.TemporaryDirectory(dir='/tmp'):

            if database:
                dbopt = database
                result = GPGStatus.ERR_OK
                user = None  # from iq set default None for cipher key
            else:
                dbopt = os.path.join(pst_data, output)

                # from .gpgcrypto import gpg_can_decrypt
                # if not gpg_can_decrypt(user, dbtarget):
                #     return 1

                #  the search runs as root check that there are no problems there
                result = start_user_agent(user, email, dbtarget)

                # can easily break if trying to automate fixing keys. let the user do it if wanted.

            if result == GPGStatus.ERR_OK:

                if os.path.isfile(dbopt):
                    k = get_cipher_key(dbtarget, email, user=user)
                    if not k:
                        return 1  # key missing or broken
                    with sqlcipher3.connect(dbopt) as conn:
                        k = wrap_key(k)
                        conn.set_key(k)
                        k = b'\x00' * len(k)
                        # conn.execute(f'PRAGMA key = "x\'{p.hex()}\'"')
                        cur = conn.cursor()
                        # optionally run database commands
                        # cur.execute("DELETE FROM logs WHERE filename = ?", ('/home/guest/Downloads/Untitled' ,))
                        # conn.commit()

                        # Search time area
                        ctext = "\033[36mSearch breakdown \033[0m"
                        log_fn(ctext)
                        # cur.execute("""
                        #     SELECT
                        #     datetime(AVG(strftime('%s', accesstime)), 'unixepoch') AS average_accesstime
                        #     FROM logs
                        #     WHERE accesstime IS NOT NULL;
                        # """)
                        # result = cur.fetchone()
                        # average_accesstime = result[0] if result and result[0] is not None else None

                        # average file access time
                        cur.execute("""
                            SELECT strftime('%s', accesstime)
                            FROM logs
                            WHERE accesstime IS NOT NULL;
                        """)
                        rows = cur.fetchall()
                        avg_atime, _ = clock_average(rows)
                        log_fn(f'Average access time: {avg_atime}')

                        # average time user searches
                        rows = search_times(cur)
                        avg_search, half = clock_average(rows)
                        log_fn(f'Average time of file searches: {avg_search} {half}')

                        # average file modified time
                        # cur.execute("SELECT strftime('%s', timestamp) FROM logs")
                        # rows = cur.fetchall()
                        # avg_mtime, _ = clock_average(rows)
                        # log_fn(f'Average time of file activity: {avg_mtime}')
                        # end Search time area
                        cnt = blank_count(cur)
                        cur.execute('''
                        SELECT filesize
                        FROM logs
                        ''')
                        filesizes = cur.fetchall()
                        total_filesize = 0
                        valid_entries = 0
                        for filesize in filesizes:
                            if is_integer(filesize[0]):
                                sze = int(filesize[0])
                                if sze > 0:
                                    total_filesize += sze
                                    valid_entries += 1
                        if valid_entries > 0:
                            avg_filesize = total_filesize / valid_entries
                            avg_filesize_kb = int(avg_filesize / 1024)
                            log_fn(f'Average filesize: {avg_filesize_kb} KB')
                            log_fn("")
                        log_fn(f'Searches {cnt}')  # count
                        log_fn("")
                        cur.execute('''
                        SELECT filename, mime_id
                        FROM logs
                        WHERE TRIM(filename) != ''
                        ''')  # Ext
                        filenames = cur.fetchall()
                        # filenames = [row[0] for row in filenames]
                        directories = []
                        extensions = []
                        mime_ids = []
                        for filename, mime_id in filenames:
                            if not filename:
                                continue
                            mime_ids.append(mime_id)
                            directories.append(os.path.dirname(filename))  # get the top directories as well
                            filepath = Path(filename)
                            filename = filepath.name
                            if filename.startswith('.') or '.' not in filename:
                                ext = '[no extension]'
                            else:
                                ext = '.' + '.'.join(filename.split('.')[1:])
                            extensions.append(ext)
                        if extensions:
                            counter = Counter(extensions)
                            top_3 = counter.most_common(3)
                            ctext = "\033[36mMost common extensions\033[0m"
                            log_fn(ctext)
                            for ext, count in top_3:
                                log_fn(f"{ext}")

                            _, id_to_mime = get_mime_map(cur)  # mime_hashmap
                            # cur.execute('''
                            # SELECT DISTINCT filename, mime_id
                            # FROM logs
                            # ''')
                            # rows = cur.fetchall()
                            # mime_ids = [row[1] for row in rows]
                            # cur.execute('''
                            # SELECT id, mime, mime_primary, mime_subtype
                            # FROM mime_types
                            # ''')

                            if mime_ids:
                                log_fn("")
                                ctext = "\033[36mBy mime type\033[0m"
                                log_fn(ctext)
                                mime_counts = Counter(mime_ids)
                                top_5_mimes = mime_counts.most_common(7)
                                for id, count in top_5_mimes:
                                    mime_ = id_to_mime.get(id, {})
                                    if not mime_:
                                        # mime_type = "changed couldnt read"
                                        continue
                                    else:
                                        mime_type = mime_.get("mime")  # mime_id = mime_hashmap.get(mime, {}).get("id")
                                    log_fn(f"{count} {mime_type}")

                        log_fn("")

                        directory_counts = Counter(directories)  # top directories ln170
                        top_3_directories = directory_counts.most_common(3)
                        ctext = "\033[36mTop 3 directories\033[0m"
                        log_fn(ctext)
                        for directory, count in top_3_directories:
                            log_fn(f'{count}: {directory}')
                        # log_fn("")
                        # cur.execute("SELECT filename FROM logs WHERE TRIM(filename) != ''")  # common file 5 # original
                        # filenames = [row[0] for row in cur.fetchall()]  # end='' prevents extra newlines # original
                        top_5_modified = dexec(cur, 'Modified', 5)
                        filenames = [row[3] for row in top_5_modified]
                        filename_counts = Counter(filenames)
                        top_5_filenames = filename_counts.most_common(5)
                        ctext = "\033[36mMost modified\033[0m"
                        log_fn(ctext)
                        for filename, count in top_5_filenames:
                            filename = filename.strip()
                            log_fn(f'{count} {filename}')
                        top_7_deleted = dexec(cur, 'Deleted', 5)
                        filenames = [row[3] for row in top_7_deleted]
                        filename_counts = Counter(filenames)
                        top_7_filenames = filename_counts.most_common(7)
                        ctext = "\033[36mTop 5 deleted\033[0m"
                        log_fn(ctext)
                        for filename, count in top_7_filenames:
                            filename = filename.strip()
                            log_fn(f'{count} {filename}')
                        top_7_replaced = dexec(cur, 'Replaced', 7)
                        filenames = [row[3] for row in top_7_replaced]
                        filename_counts = Counter(filenames)
                        top_7_replaced = filename_counts.most_common(7)
                        ctext = "\033[36mTop 7 Most replaced\033[0m"
                        log_fn(ctext)
                        for filename, count in top_7_replaced:
                            filename = filename.strip()
                            log_fn(f'{count} {filename}')
                        top_7_writen = dexec(cur, 'Overwrite', 3)
                        filenames = [row[3] for row in top_7_writen]
                        filename_counts = Counter(filenames)
                        top_7_filenames = filename_counts.most_common(7)
                        ctext = "\033[36mTop 3 Overwritten\033[0m"
                        log_fn(ctext)
                        for filename, count in top_7_filenames:
                            filename = filename.strip()
                            log_fn(f'{count} {filename}')
                        top_5_nsf = dexec(cur, 'Nosuchfile', 5)
                        filenames = [row[3] for row in top_5_nsf]
                        filename_counts = Counter(filenames)
                        if filename_counts:
                            top_5_filenames = filename_counts.most_common(5)
                            ctext = "\033[36mTop 5 Thats not actually a file\033[0m"
                            log_fn(ctext)
                            for filename, count in top_5_filenames:
                                log_fn(f'{count} {filename}')
                        log_fn("")
                        ctext = "\033[1;32mFilter hit\033[0m"
                        log_fn(ctext)
                        if os.path.isfile(flth):
                            with open(flth, 'r') as file:
                                for line in file:
                                    if database:
                                        log_fn(line)
                                    else:
                                        log_fn(line, end='')
                        return 0
                else:
                    # no recent.db file permission error abort so sql doesnt make an empty database
                    log_fn(f"Unable to locate database: {dbopt}")

            else:

                if result == GPGStatus.DECRYPT_FAIL:
                    error_msg = f"failed to start user gpg agent Exit status: {result}"
                elif result == GPGStatus.NO_PINENTRY:
                    error_msg = f"No pinentry Exit status: {result}"
                elif result == GPGStatus.NO_KEY:
                    error_msg = f"No gpg key found Exit status: {result}"
                elif result == GPGStatus.BAD_PASSPHRASE:
                    error_msg = f"Bad passphrase: {result}"
                else:
                    error_msg = f"Error couldnt start gpg agent something went wrong. exitting. Exit Status {result}"

                log_fn(error_msg)
                if os.path.isfile(dbtarget):
                    log_fn(f'Find out why not decrypting. If unable to fix call: recentchanges reset  . unable to decrypt file: {dbtarget}')

                return 1

    except Exception as e:
        log_fn(f"Exception while running query {type(e).__name__}: {e}  \n {traceback.format_exc()}")
    return 1


if __name__ == "__main__":

    sys.exit(main(*sys.argv[1:]))
