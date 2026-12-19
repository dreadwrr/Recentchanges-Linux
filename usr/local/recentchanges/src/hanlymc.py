# hybrid analysis 11/19/2025 updated 11/27/2026 linux Qt
import math
import os
import sqlcipher3
from datetime import datetime, timedelta
from pathlib import Path
from . import logs
from .pyfunctions import fmt
from .pyfunctions import is_integer
from .pyfunctions import is_valid_datetime
from .pyfunctions import matches_any_pattern
from .pyfunctions import new_meta
from .pyfunctions import parse_datetime
from .pyfunctions import sys_record_flds
from .pysql import clear_conn
from .pysql import get_recent_changes
from .pysql import get_recent_sys


def target_change(label, entry, recent_sym, previous_sym, link_target, previous_target):
    if recent_sym == "y" and previous_sym == "y":
        if link_target and previous_target and link_target != previous_target:
            entry["scr"].append(f'Symlink target change: {label} {previous_target} → {link_target}')
    elif recent_sym == "y" and not previous_sym:
        entry["cerr"].append(f'Warning file: {label} changed to symlink')
    elif previous_sym == "y" and not recent_sym:
        entry["cerr"].append(f'Warning symlink: {label} changed to file')


def stealth(filename, label, entry, recent_size, previous_size, recent_entropy, previous_entropy, recent_mime_id, previous_mime_id, id_to_mime, cdiag):

    if recent_size and previous_size:
        file_path = Path(filename)
        if file_path.is_file():
            delta = abs(recent_size - previous_size)

            if previous_size == recent_size:
                entry["cerr"].append(f'Warning file {label} same filesize different checksum. Contents changed.')

            elif delta < 12 and delta != 0:
                message = f'Checksum indicates a change in {label}. Size changed slightly - possible stealth edit.'

                if cdiag:
                    entry["scr"].append(f'{message} ({previous_size} → {recent_size}).')
                else:
                    entry["scr"].append(message)

            if recent_mime_id and previous_mime_id and recent_mime_id != previous_mime_id:

                recent_type = id_to_mime.get(recent_mime_id, {}).get("mime")
                previous_type = id_to_mime.get(previous_mime_id, {}).get("mime")

                if recent_type and previous_type:
                    entry["scr"].append(
                        f'File type for file: {label} changed {previous_type} → {recent_type}'
                    )

            if recent_entropy is not None and previous_entropy is not None:

                entropy_delta = abs(recent_entropy - previous_entropy)

                if entropy_delta >= 1.00:
                    entry["cerr"].append(
                        f'Warning high entropy change file: {label} delta {entropy_delta:.2f} ({previous_entropy:.2f} → {recent_entropy:.2f})'
                    )
                elif entropy_delta >= 0.50:
                    entry["scr"].append(
                        f'Entropy delta of .5 or more file: {label} delta {entropy_delta:.2f} ({previous_entropy:.2f} → {recent_entropy:.2f})'
                    )


def hanly(parsed_chunk, checksum, cdiag, dbopt, ps, usr, logging_values, sys_tables, id_to_mime, cachermPATTERNS, k, show_progress=False, logger=None, strt=65, endp=90):

    results, sys_records, log_entries = [], [], []
    if logger:
        log_entries = None
    if not ps:
        sys_tables = ()

    time_period = 5  # days for a file that isnt regularly updated. 5 default
    time_delta = datetime.now() - timedelta(days=time_period)
    delta_seconds = int(time_delta.timestamp())

    dbit = False
    csum = False
    conn = sqlcipher3.connect(dbopt)
    conn.set_key(k)
    # conn.execute(f'PRAGMA key = "x\'{p.hex()}\'"')
    cur = None
    try:
        with conn:
            cur = conn.cursor()

            r = x = 0
            delta_v = 0
            current_step = 0

            steps = []
            if show_progress:
                delta_v = endp - strt
                dbit = True
                total_e = len(parsed_chunk)
                steps = sorted({math.ceil(i * total_e / 10) for i in range(1, 11)})
                step_len = len(steps)
            for record in parsed_chunk:
                r += 1
                x += 1
                if dbit:
                    if current_step < step_len and r >= steps[current_step]:
                        if logger:
                            prog_v = strt + round(delta_v * (steps[current_step] / total_e))  # single core
                            print(f"Progress: {prog_v}%", flush=True)
                        else:
                            logs.emit_log("prog", x, logs.WORKER_LOG_Q)  # multi
                            x = 0
                        current_step += 1  # end progress

                previous_timestamp = None
                recent_size = None
                previous_size = None
                is_sys = False
                mtime_seconds = None
                previous_mtime_seconds = None

                if len(record) < 19:
                    logs.emit_log("DEBUG", f"sortcomplete entry malformed.  less than required 19 : {record}", logs.WORKER_LOG_Q, logger=logger)
                    continue

                entry = {"cerr": [], "flag": [], "scr": [], "sys": [], "dcp": []}

                recent_timestamp = parse_datetime(record[0], fmt)
                if not recent_timestamp:
                    logs.emit_log("DEBUG", f"missing timestamp on parsed entry: {record}", logs.WORKER_LOG_Q, logger=logger)
                    continue

                filename = record[1]
                label = record[18]  # human readable

                recent_entries = get_recent_changes(filename, cur, 'logs', ['mtime_us'])
                recent_sys = get_recent_sys(filename, cur, sys_tables, ['mtime_us', 'count']) if ps else None

                if not recent_entries and not recent_sys and checksum:  # and record[5] # record[9] != 'y':  not symlink..
                    entry["dcp"].append(record)  # is copy?
                    results.append(entry)
                    continue

                previous = recent_entries

                if ps and recent_sys and len(recent_sys) > 16:

                    previous_timestamp = parse_datetime(recent_sys[0], fmt)

                    if previous_timestamp:

                        is_sys = True
                        previous = recent_sys

                        prev_count = recent_sys[-1]
                        sys_record_flds(record, sys_records, prev_count)
                    else:
                        logs.emit_log("ERROR", f"recent sys entry missing mtime skipping recent_sys: {recent_sys}", logs.WORKER_LOG_Q, logger=logger)
                        continue
                elif ps and recent_sys:
                    logs.emit_log("DEBUG", f"recent sys entry less than required length 16 : recent_sys: {recent_sys}", logs.WORKER_LOG_Q, logger=logger)

                if previous is None or len(previous) < 16:
                    logs.emit_log("DEBUG", f"previous record less than required length 16. previous: {previous}", logs.WORKER_LOG_Q, logger=logger)
                    continue

                if checksum:

                    if not os.path.isfile(filename):
                        entry["flag"].append(f'Deleted {record[0]} {record[0]} {label}')
                        results.append(entry)
                        continue

                    recent_entropy = record[6]
                    previous_entropy = previous[6]
                    recent_mime_id = record[7]
                    previous_mime_id = previous[7]
                    recent_size = record[8]
                    previous_size = previous[8]
                    recent_sym = record[9]
                    previous_sym = previous[9]
                    link_target = record[14]
                    previous_target = previous[14]

                    valid_checksums = (record[5] is not None and previous[5] is not None)

                    # if not record[5] or not previous[5]:
                    #     if current_size and current_size > 0:
                    #         logs.emit_log("DEBUG", f"No checksum for file {record} \n recent {previous}", logs.WORKER_LOG_Q, logger=logger)
                    #     continue

                    # if logging_values[1] == "DEBUG":
                    #     if current_size is None or original_size is None:
                    #         logs.emit_log("DEBUG", f"invalid format detected size not an integer record: {record} and previous: {previous}", logs.WORKER_LOG_Q, logger=logger)

                    # 10/31/2026 moved from if else block. Can always check the metadata but could add too much noise and over shadow a modified file
                    # metadata = (previous[10], previous[11], previous[12])
                    # if new_meta((record[10], record[11], record[12]), metadata):
                    #     meta_data = True
                    #     entry["scr"].append(f'Permissions of file: {label} changed {metadata[0]} {metadata[1]} {metadata[2]} → {record[10]} {record[11]} {record[12]}')

                if not is_sys:
                    previous_timestamp = parse_datetime(previous[0], fmt)

                if (
                    (is_integer(record[3]) and is_integer(previous[3]))
                    and previous_timestamp
                ):  # format check

                    # recent_cam = record[13]
                    # previous_cam = previous[13]
                    mtime_usec_us = record[17]
                    previous_mtime_us = previous[15]

                    # cam_file = recent_cam == 'y'

                    if is_integer(mtime_usec_us):
                        if previous_mtime_us != mtime_usec_us and mtime_usec_us % 1_000_000 == 0:
                            entry["scr"].append(f'Unusual modified time file has microsecond all zero: {label} at mtime {mtime_usec_us}')
                        if is_integer(previous_mtime_us):
                            mtime_seconds = mtime_usec_us // 1_000_000
                            previous_mtime_seconds = previous_mtime_us // 1_000_000

                    if recent_timestamp == previous_timestamp:
                        if checksum:

                            if is_valid_datetime(record[4], fmt):  # access time format check

                                if mtime_seconds and mtime_seconds == previous_mtime_seconds:
                                    if valid_checksums and record[5] != previous[5]:
                                        csum = True
                                        entry["flag"].append(f'Suspect {record[0]} {record[2]} {label}')
                                        entry["cerr"].append(f'Suspect file: {label} previous checksum {previous[5]} currently {record[5]}. changed without a new modified time.')

                                if record[3] == previous[3]:  # inode

                                    metadata = (previous[10], previous[11], previous[12])
                                    if new_meta((record[10], record[11], record[12]), metadata):
                                        entry["flag"].append(f'Metadata {record[0]} {record[2]} {label}')
                                        entry["scr"].append(f'Permissions of file: {label} changed {metadata[0]} {metadata[1]} {metadata[2]} → {record[10]} {record[11]} {record[12]}')

                    else:

                        if checksum:

                            target_change(label, entry, recent_sym, previous_sym, link_target, previous_target)

                            if valid_checksums:
                                if record[3] != previous[3]:

                                    if record[5] == previous[5]:

                                        entry["flag"].append(f'Overwrite {record[0]} {record[2]} {label}')
                                    else:
                                        entry["flag"].append(f'Replaced {record[0]} {record[2]} {label}')
                                        stealth(filename, label, entry, recent_size, previous_size, recent_entropy, previous_entropy, recent_mime_id, previous_mime_id, id_to_mime, cdiag)

                                else:

                                    if record[5] != previous[5]:

                                        entry["flag"].append(f'Modified {record[0]} {record[2]} {label}')
                                        stealth(filename, label, entry, recent_size, previous_size, recent_entropy, previous_entropy, recent_mime_id, previous_mime_id, id_to_mime, cdiag)

                                    else:
                                        metadata = (previous[10], previous[11], previous[12])
                                        if new_meta((record[10], record[11], record[12]), metadata):
                                            entry["flag"].append(f'Metadata {record[0]} {record[2]} {label}')
                                            entry["scr"].append(f'Permissions of file: {label} changed {metadata[0]} {metadata[1]} {metadata[2]} → {record[10]} {record[11]} {record[12]}')
                                        elif mtime_seconds and mtime_seconds > previous_mtime_seconds:
                                            entry["flag"].append(f'Touched {record[0]} {record[2]} {label}')

                        else:
                            if record[3] != previous[3]:
                                entry["flag"].append(f'Replaced {record[0]} {record[2]} {label}')
                            else:
                                if mtime_seconds and mtime_seconds > previous_mtime_seconds:
                                    entry["flag"].append(f'Modified {record[0]} {record[2]} {label}')

                        if mtime_seconds > previous_mtime_seconds and previous_mtime_seconds < delta_seconds:
                            message = f'File that isnt regularly updated {label}.'
                            if is_sys:
                                entry["scr"].append(f'{message} and is a system file.')
                            else:
                                screen = cachermPATTERNS
                                if not matches_any_pattern(label, screen):
                                    entry["scr"].append(message)

                    if entry["cerr"] or entry["flag"] or entry["scr"] or entry["sys"]:
                        results.append(entry)

                else:
                    print("Hanly formatting problem was logged")
                    em = (
                        f"current inode {record[3]} previous {previous[3]}, current timestamp {recent_timestamp} previous "
                        + f"{previous_timestamp} \n original {previous} \n current {record}"
                    )
                    logs.emit_log("DEBUG", em, logs.WORKER_LOG_Q, logger=logger)

    finally:
        clear_conn(conn, cur)

    if dbit and current_step <= len(steps) - 1:
        if logger:
            # prog_v = round(delta_v) + strt
            print(f"Progress: {endp}%", flush=True)  # :.2f
        else:
            logs.emit_log("prog", x, logs.WORKER_LOG_Q)

    return results, sys_records, log_entries, csum

# Notes
# if recent_sys. if doing bulk insert but if one fails wouldnt know not to increment count. currently not using bulk for increment_f
# def insert_sys_entry(entry, record, recent_sys, sys_records):
#     entry["sys"].append("")
#     prev_count = recent_sys[-1]
#     sys_record_flds(record, sys_records, prev_count)
# previous_sysctime = parse_datetime(recent_sys[2], fmt)
# recent_ctime = parse_datetime(record[2], fmt)
# if (
#     (recent_timestamp > previous_timestamp)
#     or (recent_ctime and previous_sysctime and recent_ctime > previous_sysctime)
#     or (recent_ctime and not previous_sysctime)
#     or (record[5] and previous[5] and record[5] != previous[5])
#     or (record[5] and not previous[5])
# ):
#     insert_sys_entry(entry, record, recent_sys, sys_records)
# drafting for when recent timestamp is same as previous timestamp which has overhead
# file_path = Path(filename)
# st = goahead(file_path, logs.WORKER_LOG_Q, logger=logger)
# if st == "Nosuchfile":
#     entry["flag"].append(f'Deleted {record[0]} {record[0]} {label}')
#     results.append(entry)
#     continue
# elif st:
# a_mod = st.st_mtime
# afrm_dt = epoch_to_date(a_mod)
# a_mod_us = st.st_mtime_ns // 1000
# a_size = st.st_size
# a_ino = st.st_ino
# try:
# auid = pwd.getpwuid(st.st_uid).pw_name
# except KeyError:
# logs.append(("DEBUG", f""hanly failed to convert convert uid to user name for user {st.st_uid} line: {record}"))
# auid = str(st.st_uid)
# try:
# agid = grp.getgrgid(st.st_gid).gr_name
# except KeyError:
# logs.append(("DEBUG", f""hanly failed to convert gid to group name{st.st_gid} line: {record}"))
# agid = str(st.st_gid)
# aperm = oct(stat.S_IMODE(st.st_mode))[2:]  # '644'
# aperm = stat.filemode(st.st_mode) # '-rw-r--r--'
# a_ctime = st.st_ctime
# ctime_str = epoch_to_date(a_ctime).replace(microsecond=0)
# if afrm_dt == previous_timestamp:  # mtime is still the same
#     get checksum
#     check for suspect files
#     ect
# else:  # Shifted during search
#     if not cam_file:
#         if cdiag:
#             entry["scr"].append(f'File changed during the search. {label} at {afrm_dt}. Size was {original_size}, now {a_size}')
#         else:
#             entry["scr"].append('File changed during search. File likely changed. system cache item.')
#
# since the modified time changed you could run checks from else block below. It would make the function messy with refactoring all the checks. Also these
# files are either system or cache files. Would also lead to repeated feedback when the search is ran again. This check provides feedback of what files are actively
# changing on the system which is sufficient
# md5 = None
# if current_size is not None:
#     if current_size > CSZE:
#         md5 =
#     else:
#         md5 = record[5] # file wasnt cached and was calculated in fsearch earlier
# md5 = get_md5(file_path)
#
# if md5:
#     if md5 != previous[5]:
#         stealth(filename, label, entry, a_size, original_size, cdiag)
# if a_ino == previous[3]:
#     metadata = (previous[10], previous[11], previous[12])
#     if new_meta((auid, agid, aperm), metadata):
#         entry["flag"].append(f'Metadata {record[0]} {record[2]} {label}')
#         entry["scr"].append(f'Permissions of file: {label} changed {metadata[0]} {metadata[1]} {metadata[2]} → {auid} {agid} {aperm}')
# else:
#     logs.append(("DEBUG", f"Skipping {file_path} couldnt stat in ha current record {record} \n previous record {previous}"))
#     continue
