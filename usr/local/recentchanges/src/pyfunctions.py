import fnmatch
import os
import re
from datetime import datetime
from .configfunctions import not_absolute


fmt = "%Y-%m-%d %H:%M:%S"


def suppress_list(escaped_user, suppress_list):
    compiled = [re.compile(re.escape(p)) for p in suppress_list]
    return compiled


def cache_clear_patterns(usr, cachermPATTERNS):
    return [
        f"%{p.replace("{{user}}", usr)}%"
        for p in cachermPATTERNS
    ]


def user_path(settingName, theusr):

    if isinstance(settingName, list):
        processed = []
        if theusr == "root":
            for p in settingName:
                out = p
                if "{{user}}" in p and not p.startswith("{{user}}"):
                    _, end = p.split("{{user}}", 1)
                    out = "/{{user}}"
                    if not_absolute(p, quiet=True):
                        out = "{{user}}"
                    out = out + end
                processed.append(out)
        else:
            processed = settingName
        return [s.replace("{{user}}", theusr) for s in processed]
    elif isinstance(settingName, str):
        if theusr == "root":
            if "{{user}}" in settingName and not settingName.startswith("{{user}}"):
                _, end = settingName.split("{{user}}", 1)
                out = "/root"
                if not_absolute(settingName, quiet=True):
                    out = "root"
                return out + end
        return settingName.replace("{{user}}", theusr)
    else:
        raise ValueError(f"Invalid type for settingName: {type(settingName).__name__}, expected str or list")


# Convert SQL-like % wildcard to fnmatch *
def matches_any_pattern(s, patterns):

    for pat in patterns:
        pat = pat.replace('%', '*')
        if fnmatch.fnmatch(s, pat):
            return True
    return False


# Initialize check no compression
def cnc(target_file, compLVL):
    CSZE = 1024*1024
    if os.path.isfile(target_file):
        _, ext = os.path.splitext(target_file)
        try:
            file_size = os.stat(target_file).st_size
            size = file_size
            if ext == ".gpg":
                size = file_size // 2

            return size // CSZE >= compLVL
        except Exception as e:
            print(f"Error setting compression of {target_file}: {e}")
    return False


class cprint:
    CYAN = "\033[36m"
    RED = "\033[31m"
    GREEN = "\033[1;32m"
    BLUE = "\033[34m"
    YELLOW = "\033[33m"
    MAGENTA = "\033[35m"
    WHITE = "\033[37m"
    RESET = "\033[0m"

    @staticmethod
    def colorize(color, *args, fp=None, **kwargs):
        """Return ANSI string; print to stdout if fp is None."""
        text = f"{color}{kwargs.get('sep', ' ').join(map(str, args))}{cprint.RESET}"
        if fp is None:
            print(text, **kwargs)  # default: print to console
        else:
            return text  # just return string, don’t print

    @staticmethod
    def cyan(*args, **kwargs): return cprint.colorize(cprint.CYAN, *args, **kwargs)
    @staticmethod
    def red(*args, **kwargs): return cprint.colorize(cprint.RED, *args, **kwargs)
    @staticmethod
    def green(*args, **kwargs): return cprint.colorize(cprint.GREEN, *args, **kwargs)
    @staticmethod
    def blue(*args, **kwargs): return cprint.colorize(cprint.BLUE, *args, **kwargs)
    @staticmethod
    def yellow(*args, **kwargs): return cprint.colorize(cprint.YELLOW, *args, **kwargs)
    @staticmethod
    def magenta(*args, **kwargs): return cprint.colorize(cprint.MAGENTA, *args, **kwargs)
    @staticmethod
    def white(*args, **kwargs): return cprint.colorize(cprint.WHITE, *args, **kwargs)
    @staticmethod
    def reset(*args, **kwargs): return cprint.colorize(cprint.RESET, *args, **kwargs)

    @staticmethod
    def plain(*args, fp=None, **kwargs):
        if fp is None:
            print(*args, **kwargs)  # default: print to console
        else:
            # buffer = io.StringIO()
            # print(*args, file=buffer, **kwargs)
            # return buffer.getvalue()
            text = kwargs.get('sep', ' ').join(map(str, args))
            return text  # just return string without printing


def epoch_to_str(epoch, fmt="%Y-%m-%d %H:%M:%S"):
    try:
        dt = datetime.fromtimestamp(float(epoch))
        return dt.strftime(fmt)
    except (TypeError, ValueError):
        return None


def epoch_to_date(epoch):
    try:
        return datetime.fromtimestamp(float(epoch))
    except (TypeError, ValueError):
        return None


# obj from obj or str
def parse_datetime(value, fmt="%Y-%m-%d %H:%M:%S"):
    if isinstance(value, datetime):
        return value
    try:
        return datetime.strptime(str(value).strip(), fmt)
        # return dt.strftime(fmt)
    except (ValueError, TypeError, AttributeError):
        return None


# encoding
# 01/09/2025 11/11/2026


# used for txt output so doesnt break on newlines
def escf_py(filename):
    filename = filename.replace('\\', '\\ap5c')
    filename = filename.replace('\n', '\\ap0A')
    filename = filename.replace('\r', '\\ap0D')
    # # filename = filename.replace('\t', '\\ap09')
    # # filename = filename.replace('$', '\\ap24')
    # # filename = filename.replace('"', '\\ap22')
    return filename


# not used here
def unescf_py(s):
    s = s.replace('\\ap0A', '\n')
    s = s.replace('\\ap0D', '\r')
    # s = s.replace('\\ap09', '\t')
    # s = s.replace('\\ap24', '$')
    # s = s.replace('\\ap22', '"')
    s = s.replace('\\ap5c', '\\')
    return s


def escf_to_ap(filename):
    filename = filename.replace('\t', '\\ap09')
    filename = filename.replace('"', '\\ap22')
    # filename = filename.replace('$', '\\ap24')
    filename = filename.replace(' ', '\\ap20')
    return filename


def ap_to_escf(s):
    s = s.replace('\\ap09', '\t')
    s = s.replace('\\ap22', '"')
    # s = s.replace('\\ap24', '$')
    s = s.replace('\\ap20', ' ')
    return s


# used in bash to allow for parsing in bash ha and arrives in  this format.
def ap_encode(filename):
    filename = filename.replace('\\', '\\ap5c')
    filename = filename.replace('\n', '\\ap0A')
    filename = filename.replace('\r', '\\ap0D')
    filename = filename.replace('\t', '\\ap09')
    filename = filename.replace('"', '\\ap22')
    # filename = filename.replace('$', '\\ap24')
    filename = filename.replace(' ', '\\ap20')
    return filename


# 12/22/2025 used to decode bash input. default used during parsing
def ap_decode(s):
    s = s.replace('\\ap0A', '\n')
    s = s.replace('\\ap0D', '\r')
    s = s.replace('\\ap09', '\t')
    s = s.replace('\\ap22', '"')
    # s = s.replace('\\ap24', '$')
    s = s.replace('\\ap20', ' ')
    s = s.replace('\\ap5c', '\\')
    return s


# not used. final file output same as above but leaves newlines and carriage returns escaped for text file output
def ap_filedecode(s):
    s = s.replace('\\ap09', '\t')
    s = s.replace('\\ap22', '"')
    s = s.replace('\\ap20', ' ')
    # s = s.replace('\\ap0A', '\\n')
    # s = s.replace('\\ap0D', '\\r')
    # s = s.replace('\\ap5c', '\\')
    return s


# end encoding


def is_integer(value):
    try:
        int(value)
        return True
    except (ValueError, TypeError):
        return False


def to_int(value):
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def is_valid_datetime(value, fmt):
    try:
        datetime.strptime(str(value).strip(), fmt)
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def date_from_stat(st, fmt):
    a_mod = st.st_mtime
    afrm_dt = datetime.fromtimestamp(a_mod)  # datetime.utcfromtimestamp(a_mod)
    afrm_str = afrm_dt.strftime(fmt)
    return afrm_dt, afrm_str


def new_meta(record, metadata):
    return (
        record[0] != metadata[0] or  # onr
        record[1] != metadata[1] or  # grp
        record[2] != metadata[2]  # perm
    )


def sys_record_flds(record, sys_records, prev_count):
    sys_records.append((
        record[0],  # timestamp
        record[1],  # filename
        record[2],  # changetime
        record[3],  # inode
        record[4],  # accesstime
        record[5],  # checksum
        record[6],  # entropy
        record[7],  # mime_id
        record[8],  # filesize
        record[9],  # symlink
        record[10],  # owner
        record[11],  # group
        record[12],  # permissions
        record[13],  # casmod
        record[14],  # target
        record[15],  # lastmodified
        record[16],  # hardlinks
        prev_count + 1,  # count
        record[17]  # mtime_us
    ))


def convert_mime_to_int(xdata: tuple, mime_hashmap: dict, id_to_mime: dict, next_mime_id: int = None, new_mime_rows: list | None = None, ) -> tuple[list, list, int]:
    """ convert tuple from mime str to int from hashmap
        update mime hashmap and id_to_mime hashmap and
        generate insertion list of unseen mime types
        for db """

    if not new_mime_rows:
        new_mime_rows = []  # for updating mime_types tbl and maintaining the index of mimes
    if not next_mime_id:
        next_mime_id = max(id_to_mime.keys(), default=0) + 1

    parsed_revised = []  # convert the mime field which is a str to an id
    for row in xdata:
        mime = row[7]

        if mime:
            if mime in mime_hashmap:
                mime_id = mime_hashmap[mime]["id"]
            else:
                mime_id = next_mime_id
                primary = subtype = None
                if "/" in mime:
                    primary, subtype = mime.split("/", 1)

                info = {
                    "id": next_mime_id,
                    "mime": mime,
                    "mime_primary": primary,
                    "mime_subtype": subtype

                }

                mime_hashmap[mime] = info
                id_to_mime[next_mime_id] = info

                new_mime_rows.append(
                    (mime_id, mime, primary, subtype)
                )

                next_mime_id += 1

            parsed_revised.append(
                row[:7] + (mime_id,) + row[8:]
            )
        else:
            parsed_revised.append(row)

    return parsed_revised, new_mime_rows, next_mime_id
