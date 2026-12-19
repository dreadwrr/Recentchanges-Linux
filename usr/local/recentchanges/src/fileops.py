import logging
import hashlib
import magic
import math
import multiprocessing
import os
from collections import Counter
from .logs import emit_log
from .pyfunctions import epoch_to_date
# 08/21/2026


def find_link_target(file_path, log_q=None, log_entries=None, logger=None):

    target = resolve_target(file_path, log_q, log_entries, logger)
    if target and not os.path.exists(target):
        target = f"broken {target}"
    elif not target:
        emit_log("DEBUG", f"Symlink target was None : {file_path}", log_q, log_entries, logger)

    return target


def resolve_target(file_path, log_q=None, log_entries=None, logger=None):

    try:
        # absolute = os.path.realpath(file_path)  # 2 method
        target = os.readlink(file_path)
        base = os.path.dirname(file_path)
        absolute = os.path.abspath(os.path.join(base, target))
        return absolute
    except (OSError, ValueError) as e:
        emit_log("DEBUG", f"resolve_target checking symlink target file: {file_path} {type(e).__name__} error: {e}", log_q, log_entries, logger)
        return None


def find_dir_link_target(dirpath, log_q=None, log_entries=None, logger=None):
    try:
        target = os.readlink(dirpath)
        if target and target.endswith(os.sep):
            target = f"broken {target}"
            base = os.path.dirname(dirpath)
            return os.path.abspath(os.path.join(base, target))
    except OSError as e:
        emit_log("DEBUG", f"Error checking for broken dir symlinks {dirpath}: {e}", log_q, log_entries, logger)
    return None


def set_stat(line, checks, file_dt, file_st, file_us, inode, log_q=None, logger=None):

    mtime = file_dt
    mtime_us = file_us

    change_time = file_st.st_ctime
    ctime = epoch_to_date(change_time)  # .replace(microsecond=0)  # dt obj. convert to str .strftime(fmt)
    size_int = file_st.st_size

    a_ino = file_st.st_ino

    # if a_ino != inode:
    #     checks = None
    #     if isinstance(line, tuple):
    #         line = ', '.join(map(str, line))
    #     emit_log("DEBUG", f"set_stat file inode changed {a_ino} vs {inode} discarding checksum for line {line}", log_q, logger=logger)

    return checks, mtime, file_st, mtime_us, ctime, a_ino, size_int


def save_header(chunk: bytes, header: bytearray):
    if len(header) < 8192:
        header.extend(chunk[:8192 - len(header)])


def file_shannon(counts: Counter, total_size: int) -> float:
    entropy = 0.0

    for c in counts.values():
        p = c / total_size
        entropy -= p * math.log2(p)
    return round(entropy, 2)


def magic_entropy(file_path: str, header: bytearray, counts: Counter, total_size: int, log_q: multiprocessing.Queue, logger: logging.Logger) -> tuple[str, float]:
    """ use current bytes from the file to get the mime type and file shannon """
    entropy = mime = None

    if total_size:
        try:
            mime = magic.from_buffer(bytes(header), mime=True)
        except magic.MagicException as e:
            emit_log("ERROR", f"calculate_checksum was unable to resolve mime type for file: {file_path} err: {e}", log_q, logger=logger)
            pass

        entropy = file_shannon(counts, total_size)
    return mime, entropy


def get_hash_func(algo="md5"):
    if "blake" in algo:
        return hashlib.blake2b(digest_size=32)
    return hashlib.md5()


def calculate_checksum(file_path, mtime, mod_time, inode, size_int, prev_hash=None, algo="md5",  st=None, retry=1, max_retry=None, cacheable=True, log_q=None, logger=None):

    if max_retry is None:
        max_retry = retry

    counts = Counter()
    header = bytearray()
    entropy = None
    mime = None
    total_size = 0
    try:
        hash_func = get_hash_func(algo)
        with open(file_path, 'rb') as f:
            while chunk := f.read(8192):
                hash_func.update(chunk)
                counts.update(chunk)
                save_header(chunk, header)

                total_size += len(chunk)

        checks = hash_func.hexdigest()

        if prev_hash is not None:
            if checks == prev_hash:
                mime, entropy = magic_entropy(file_path, header, counts, total_size, log_q, logger)
                return checks, entropy, mime, mtime, mod_time, st, "Retried"

        if retry > 0:

            # if not total_size:
            #     emit_log("DEBUG", f"calculate_checksum Size was zero: {file_path} checksum {checks} and total_size {total_size}", log_q, logger=logger)

            re_st = goahead(file_path, log_q, logger=logger)
            if re_st == "Nosuchfile":
                emit_log("DEBUG", f"calculate_checksum file not found: {file_path}", log_q, logger=logger)
                return None, entropy, mime, mtime, mod_time, st, "Nosuchfile"

            elif re_st:

                a_mod = re_st.st_mtime_ns // 1000
                a_size = re_st.st_size
                a_ino = re_st.st_ino

                if total_size == size_int and mod_time == a_mod and inode and int(inode) == a_ino:
                    status = "Returned"
                    mime, entropy = magic_entropy(file_path, header, counts, total_size, log_q, logger)

                    if prev_hash:
                        mtime = epoch_to_date(re_st.st_mtime)
                        status = "Retried"
                    return checks, entropy, mime, mtime, mod_time, st, status
                # else:
                #     emit_log("DEBUG", f"File changed from first stat. the file is Cacheable: {cacheable} doesnt match: {file_path} the follow characteristics: ", log_q, logger=logger)
                #     emit_log("DEBUG", f"Retry #{retry}\\{max_retry}. Entry mtime {mod_time} size {size_int} inode {inode}", log_q, logger=logger)
                #     emit_log("DEBUG", f"calculate_checksum checksum size is {total_size} . mtime {a_mod} size {a_size} inode {a_ino}", log_q, logger=logger)

                mtime = epoch_to_date(re_st.st_mtime)
                return calculate_checksum(file_path, mtime, a_mod, a_ino, a_size, checks, algo, re_st, retry - 1, max_retry, cacheable, log_q)

        emit_log("DEBUG", f"calculate_checksum file changed returning None: {file_path}", log_q, logger=logger)

        return None, entropy, mime, mtime, mod_time, st, "Changed"

    except FileNotFoundError:
        emit_log("DEBUG", f"calculate_checksum file not found while calculating checksum: {file_path}", log_q, logger=logger)
        return None, entropy, mime, mtime, mod_time, st, "Nosuchfile"
    except PermissionError as e:
        emit_log("DEBUG", f"calculate_checksum: {file_path} error: {e}", log_q, logger=logger)
    except OSError as e:
        emit_log("DEBUG", f"calculate_checksum: {file_path} {type(e).__name__} error: {e}", log_q, logger=logger)
    except Exception as e:
        emit_log("ERROR", f"Exception calculating checksum for file: {file_path} total_size {total_size} size_int {size_int} error: {e}", log_q, logger=logger)
        raise

    return None, entropy, mime, mtime, mod_time, st, "Error"


def sha256_sum(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def get_md5(file_path):
    try:
        hash_func = hashlib.md5()
        with open(file_path, 'rb') as f:
            while chunk := f.read(8192):
                hash_func.update(chunk)
        return hash_func.hexdigest()
    except Exception:
        return None


def truncate_to_6_digits(timestamp):
    return float(f"{timestamp:.6f}")


def goahead(file_path, log_q=None, log_entries=None, logger=None):
    try:
        return os.lstat(file_path)
    except FileNotFoundError:
        return "Nosuchfile"
    except OSError as e:
        emit_log("DEBUG", f"goahead Skipping: {file_path} {type(e).__name__} error: {e} \n", log_q, log_entries, logger)
    return None


def get_stat(entry, log_q=None, log_entries=None, logger=None):
    try:
        return entry.stat(follow_symlinks=False)
    except OSError as e:
        emit_log("DEBUG", f"OSError cannot stat  {type(e).__name__} {e} : {entry}", log_q, log_entries, logger)
        return None


def hlink_count(st=None, file_path=None, log_q=None, log_entries=None, logger=None):
    try:
        if st is None and file_path is None:
            emit_log("DEBUG", "hlink_count no args given. returning None", log_q, log_entries, logger)
            return None

        if not st and file_path:
            if hasattr(file_path, "lstat"):
                st = file_path.lstat()
            else:
                st = os.stat(file_path, follow_symlinks=False)

        if st:
            return st.st_nlink

    except Exception as e:
        emit_log("DEBUG", f"hlink_count could not get hardlinks {f'file: {file_path}' if file_path else ''} {type(e).__name__} error: {e}", log_q, log_entries, logger)
    return None
