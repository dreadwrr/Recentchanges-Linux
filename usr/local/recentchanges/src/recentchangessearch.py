#!/usr/bin/env python3
# entry point for recentchanges.                     v6.8                                                       12/19/2026
#   recentchanges. Developer buddy      recentchanges/ recentchanges search
#   Provide ease of pattern finding ie what files to block we can do this a number of ways
#   1) if a file was there (many as in more than a few) and another search lists them as deleted its either a sys file or not but unwanted nontheless
#   2) Is a system file inherent to the specifc platform
#   3) intangibles ie trashed items that may pop up infrequently and are not known about
#
#   This script is called by two methods. recentchanges and recentchanges search. The former is discussed below

#   recentchanges
#           Searches are saved in /tmp and are unfiltered.
#           old search can be grabbed from /tmp/{moduleNAME}_MDY/
#
#   recentchanges search
#           Output to Downloads
#           The search is unfiltered and a filesearch is filtered.
#           old searches can be grabbed from /tmp or /tmp/{moduleNAME}_MDY/ for convenience
#           if there is no differences it displays the old search for specified search criteria
#
#   rnt inverses the results. from symlink rnt or rnt search will filter the results. For a file search it removes the filter.
#   Also borrowed script features from various scripts on porteus forums
import logging
import os
import re
import signal
import sqlcipher3
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from . import processha
from .config import load_j_settings
from .configfunctions import check_config
from .configfunctions import find_install
from .configfunctions import get_config
from .configfunctions import get_toml
from .dirwalkerfunctions import get_base_folders
from .dirwalkerfunctions import get_relavant_mounts
from .dirwalkerfunctions import MOUNT_FOLDERS
from .filterhits import update_filter_csv
from .fsearch import process_line
from .fsearchparallel import process_lines
from .gpgcrypto import decr_ctime
from .gpgcrypto import encr_cache
from .gpgcrypto import get_cipher_key
from .gpgcrypto import wrap_key
from .inotifyfunctions import init_recentchanges
from .logs import setup_logger
from .pstsrg import move_searches
from .pstsrg import main as pst_srg
from .pyfunctions import cache_clear_patterns
from .pyfunctions import cprint
from .pyfunctions import fmt
from .pyfunctions import user_path
from .pysql import create_db
from .qtdrivefunctions import get_idx_tables
from .qtdrivefunctions import setup_drive_cache
from .recentchangessearchparser import build_parser
from .rntchangesfunctions import build_tsv
from .rntchangesfunctions import change_perm
from .rntchangesfunctions import check_basedir
from .rntchangesfunctions import check_stop
from .rntchangesfunctions import clear_logs
from .rntchangesfunctions import copy_files
from .rntchangesfunctions import display
from .rntchangesfunctions import filter_lines_from_list
from .rntchangesfunctions import filter_output
from .rntchangesfunctions import find_files
from .rntchangesfunctions import get_runtime_exclude_list
from .rntchangesfunctions import logic
from .rntchangesfunctions import name_of
from .rntchangesfunctions import porteus_linux_check
from .rntchangesfunctions import removefile
from .rntchangesfunctions import resolve_editor
from .rntchangesfunctions import set_xdg
from .rntchangesfunctions import time_convert
from .dirwalkerfunctions import files_search
from .fsearchscan import process_scan


# Globals
stopf = False
is_mcore = False


def sighandle(signum, frame):
    global stopf
    # global is_mcore
    if signum in (signal.SIGINT, signal.SIGTERM):
        if signum == 2:
            print("Exit on ctrl-c", flush=True)
            sys.exit(0)
        stopf = True
        # print("Sending stop request", flush=True)
        # if is_mcore:
        # else:
        #     print("Exit on ctrl-c", flush=True)
        #     sys.exit(0)


'''
 init 0 - 20 %
 main search 20 - 60 %
 processing 60 - 65%
 pstsrg 65% - 90%
 pstsrg with postop 65 - 85%
 pstsrg with scanIDX 65 - 80%
 pstsrg with postop and scanIDX 65 - 75%
'''


def main(argone, argtwo, usr, pwrd, argf="bnk", method="", iqt=False, drive=None,  dtype=None, dbopt=None, cache_s=None, post_OP=False, gnupg_home=None, xdg_settings=""):
    # t = time.perf_counter()
    # for key, value in os.environ.items():
    #     print(f"{key}={value}")

    # has_tty = sys.stdin.isatty() and sys.stderr.isatty()
    # if has_tty:
    #     print("tty from qt")
    # else:
    #     print("no tty")

    signal.signal(signal.SIGINT, sighandle)
    signal.signal(signal.SIGTERM, sighandle)

    if argf not in ("bnk", "filtered", ""):
        print("please call from /usr/local/bin/recentchanges")
        sys.exit(1)
    if method != "rnt" and argone.lower() != "search":
        print("exiting not a search")
        sys.exit(1)
    # if not iqt:
    #     caller_script = Path(sys.argv[0]).resolve()
    #     launcher = os.path.basename(caller_script)
    #     if str(launcher) != "rntchanges.py":
    #         print("please call from recentchanges from /usr/local/bin")
    #         sys.exit(1)

    # global is_mcore

    # setup the environment as pkexec sanitizes it
    set_xdg(xdg_settings)

    appdata_local = find_install()  # appdata software install aka workdir
    config, toml_file, json_file, home_dir, xdg_config, xdg_runtime, xdg_state, usr, uid, gid = get_config(appdata_local, usr, platform="Linux")
    if not config:
        return 1
    script_dir = appdata_local / "scripts"

    pst_data = home_dir / ".local" / "share" / "recentchanges"
    filters_toml = pst_data / "filter.toml"
    flth_frm = pst_data / "flth.csv"  # filter hits
    dbtarget_frm = pst_data / "recent.gpg"
    cache_f_frm = pst_data / "ctimecache.gpg"
    cache_s_frm = pst_data / "systimeche.gpg"
    toml_default = home_dir / ".config" / "config.bak"
    file_out = xdg_runtime / "file_output"  # holds result filename for bash
    flth = str(flth_frm)
    dbtarget = str(dbtarget_frm)
    cache_f = str(cache_f_frm)
    cache_s_str = str(cache_s_frm)

    feedback = config['analytics']['feedback']
    analytics = config['analytics']['analytics']
    email = config['backend']['email']  # email_name = config['backend']['name']
    cachermPATTERNS = config['backend']['cachermPATTERNS']  # cache clear patterns
    cachermPATTERNS = cache_clear_patterns(usr, cachermPATTERNS)
    checksum = config['diagnostics']['checkSUM']
    checkMETHOD = config['diagnostics']['checkMETHOD']
    cdiag = config['diagnostics']['cdiag']
    suppress_browser = config['diagnostics']['supbrw']
    supbrwLIST = config['diagnostics']['supbrwLIST']
    suppress = config['diagnostics']['suppress']
    postop = config['diagnostics']['postop']
    dspEDITOR = config['display']['dspEDITOR']
    dspPATH_frm = config['display']['dspPATH'].rstrip('/')
    compLVL = config['logs']['compLVL']
    ll_level = config['logs']['logLEVEL']
    root_log_file = config['logs']['rootLOG']
    log_file = config['logs']['userLOG'] if usr != "root" else root_log_file
    moduleNAME = config['paths']['moduleNAME']
    archivesrh = config['search']['archivesrh']
    basedir = config['search']['drive']  # main drive for search
    exclDIRS = user_path(config['search']['exclDIRS'], usr)
    driveTYPE_frm = config['search']['driveTYPE']
    python = config['search']['python']
    xRC = config['search']['xRC']
    _time = config['search']['_time']
    ps = config['shield']['proteusSHIELD']  # proteus shield
    autooutput = config['src']['autooutput']
    xzmname = config['src']['xzmname']
    cmode = config['src']['cmode']

    escaped_user = re.escape(usr)

    # config = get_toml(toml_file, default_conf, "config.toml", "configuration", user, uid, gid, first_time_setup=True, platform="linux")
    # appdata_local, "filter.toml"
    default_filter = appdata_local / "config" / "filter.toml"
    filters = get_toml(filters_toml, default_filter, "filter.toml", "filter", usr, uid, gid, platform="Linux")
    if not filters:
        return 1

    filter_toml = filters.get("_filter", None)  # _toml

    filter_escaped = [
        p.replace("\\", "\\\\")
        for p in filter_toml
    ]

    # suppress browser list in config. regex
    supbrwLIST = [
        p.replace("{{user}}", escaped_user)
        for p in supbrwLIST
    ]

    # init

    # 12/05/2026
    ch = "/mnt/live/memory/changes"
    target = basedir  # added so changes will work with setup_drive_cache. /mnt/live/memory/changes would fail so pass / to it with target instead of basedir
    has_changes = False
    if basedir.rstrip('/') == ch:
        target = '/'
        has_changes = True

    # convenience for commandline if basedir other than / always have available.
    # if basedir is "/" dont not touch json for speed as its set that way most of the time **
    j_settings = {}
    load_j_settings(basedir, appdata_local, json_file, j_settings, usr, uid, gid, platform="Linux", iqt=False)

    if iqt:

        basedir = drive  # original passed from qt
        # 12/05/2026 change the passed drive to whats in the config file if its /mnt/live/memory/changes
        if has_changes:
            basedir = ch

        driveTYPE = driveTYPE_frm
        if dtype in ("HDD", "SSD"):
            driveTYPE = dtype
        else:
            print("driveTYPE for drive", basedir, " was null check json file", json_file)

        postop = post_OP
    else:

        gnupg_home = os.getenv("GNUPGHOME")
        if not gnupg_home:
            gnupg_home = home_dir / ".gnupg"

        # opening editor as root is disabled
        # dspPATH = ""
        # if dspEDITOR:  # user wants results output in text editor
        #       dspEDITOR, dspPATH = resolve_editor(dspEDITOR, dspPATH_frm, toml_file)  # verify we have a working one
        #       if not dspEDITOR and not dspPATH:
        #           return 1

        outfile = name_of(dbtarget, '.db')
        dbopt = os.path.join(pst_data, outfile)

        if ps:
            proteusPATH = config['shield']['proteusPATH']
            nogo = user_path(config['shield']['nogo'], usr)
            suppress_list = user_path(config['shield']['filterout'], usr)
            if not check_config(proteusPATH, nogo, suppress_list):
                return 1

        # if the drive type is not set auto detect it and update toml. look in json for partuuid and build cache_s
        # if for some reason the mount changed for the drive update the json, rename the cache files and rename database tables

        # summary if the drive is unkown its detected and the toml is updated
        cache_s, _, suffix, driveTYPE = setup_drive_cache(
            target, appdata_local, dbopt, dbtarget, json_file, toml_file, cache_s_str, driveTYPE_frm, usr, uid, gid, email, j_settings=j_settings
        )
        if not cache_s or not suffix:
            return 1
        if not j_settings:
            if basedir != "/":
                print("failed to load json in setup_drive_cache")
                return 1

    # make a named tuple or dict for args and to pass less args for clarity
    user_setting = {
        'usr': usr,
        'email': email,
        'basedir': basedir,
        'driveTYPE': driveTYPE,
        'feedback': feedback,
        'analytics': analytics,
        'checksum': checksum,
        'checkMETHOD': checkMETHOD,
        'ps': ps,
        'cdiag': cdiag,
        'compLVL': compLVL
    }

    # end init

    # VARS
    log_file = home_dir / ".local" / "state" / "recentchanges" / "logs" / log_file

    if xdg_state:
        log_file = Path(xdg_state) / "recentchanges" / "logs" / log_file

    tmpoutput = []  # holding
    # Searches
    recent = []  # main results
    # tout = []  # ctime results # formerly seperate ctime search
    sortcomplete = []  # combined
    tmpopt = []  # filtered from sortcomplete

    # NSF
    complete_1, complete_2 = [], []
    complete = []  # combined

    # Diff file
    difference = []
    absent = []  # actions
    rout = []  # actions from ha

    cfr = {}  # cache dict
    p, k = bytearray(), bytearray()
    recentnul = b""  # filepaths `recentchanges`

    start = end = cstart = cend = ag = 0
    validrlt = tmn = filename = search_time = search_paths = goahead = conn = None

    diffrlt = False
    nodiff = False
    syschg = False
    flsrh = False
    filtered = False
    valid_data = False
    return_early = False

    # is_porteus = False

    flnm = ""
    parseflnm = ""
    diff_file = ""

    filepath = ""
    dirSRC = ""

    tsv_doc = "doctrine.tsv"

    proval = 20  # progress
    endval = 30

    usrDIR = os.path.join(home_dir, "Downloads")
    # if usr == "root":
    #     os.makedirs(usrDIR, mode=0o755, exist_ok=True)
    os.makedirs(usrDIR, mode=0o755, exist_ok=True)

    TAIL = []

    # build TAIL. experiment using changes as target for search
    # basedir = "/mnt/live/memory/changes"
    basedir, is_porteus = check_basedir(basedir, ch, TAIL, has_changes)

    # basedir = "/"  # original
    F = ["find", basedir, "-xdev"]  # what is on the device

    # this will make sure files and directories that are in base of / or /mnt or some other oscure place are listed.
    # but mountpoints are not

    search_list = []

    excluded_paths = [os.path.join(basedir, d) for d in exclDIRS]

    if not python:

        try:

            baselen = len(excluded_paths)
            skipped = [os.path.join(basedir, m) for m in MOUNT_FOLDERS]  # using xdev skip the mount excludes
            prune = ["("]
            for i, d in enumerate(excluded_paths):
                if d in skipped:
                    continue
                prune += ["-path", d]
                if i < baselen - 1:
                    prune.append("-o")
            prune += [")", "-prune",  "-o"]

            mounts = get_relavant_mounts(basedir, exclDIRS, excluded_paths)

            # build the folders that are searched to output to user

            base_folders, _ = get_base_folders(basedir, excluded_paths)
            for folder in base_folders:
                # if folder == "/":
                #     continue
                search_list.append(folder)

        except Exception as e:
            print("Problem with exclDIRS setting. using default search", toml_file)
            print("Error: ", e)
            if basedir != "/":
                sys.exit(1)
            F = [
                "find",
                "/bin", "/etc", "/home", "/lib", "/lib64", "/opt", "/root", "/sbin", "/tmp", "/usr",  "/var"
            ]
            prune = []
            search_list = []
    # else:
    #     xRC = False

    mmin = []
    cmin = []

    tempd = tempfile.gettempdir()

    with tempfile.TemporaryDirectory(dir=tempd) as tempwork:

        scr = os.path.join(tempwork, "scr")  # feedback
        cerr = os.path.join(tempwork, "cerr")  # priority

        # Windows key gen
        # if not iqt:
        #     is_key, err = iskey(email)
        #     if is_key is False:

        #         if not genkey(appdata_local, usr, email, email_name, dbtarget, cache_f, cache_s, flth, tempwork):
        #             print("Failed to generate a gpg key. quitting")
        #             return 1
        #     elif is_key is None:
        #         print(err)
        #         return 1

        if argtwo != "--SRC":
            cfr = decr_ctime(cache_f, usr, iqt)
        else:
            checksum = False
            user_setting['checksum'] = False
            return_early = True

        start_dt = datetime.now()  # 11/22/2026 added for start of file_creation_log.txt for created dict
        start = start_dt.timestamp()  # start = time.time()

        # make a named tuple to pass less args
        logging_values = (log_file, ll_level, appdata_local, tempwork, scr, cerr, cache_f, cache_s, json_file, gnupg_home)  # append to so pass less args in pstsrg

        setup_logger(log_file, logging_values[1], "MAIN")
        change_perm(log_file, uid, gid)

        # initialize

        # load ctime or files created or copied with preserved metadata.
        # if xRC

        if argone != "search":
            thetime = argone
        else:
            thetime = argtwo

        if argf == "filtered":
            filtered = True

        # search criteria

        if thetime != "noarguser":
            i = 60
            try:
                argone = int(thetime)
                tmn = time_convert(argone, i, 3)
                search_time = tmn
                search_string = f"files {argone} seconds old or newer"

            except ValueError:  # its a file search

                argone = ".txt"
                if not os.path.isdir(pwrd):
                    print(f'Invalid argument {pwrd}. PWD required.')
                    sys.exit(1)
                os.chdir(pwrd)

                filename = argtwo  # sys.argv[2]
                if not os.path.isfile(filename) and not os.path.isdir(filename):
                    print('No such directory, file, or integer.')
                    sys.exit(1)

                parseflnm = os.path.basename(filename)
                if not parseflnm:  # get directory name
                    parseflnm = filename.rstrip('/').split('/')[-1]
                if parseflnm.endswith('.txt'):
                    argone = ""

                filtered = True if not filtered else False

                flsrh = True
                ct = int(time.time())
                frmt = int(os.stat(filename).st_mtime)
                ag = ct - frmt
                ag = time_convert(ag, i, 3)
                search_time = ag
                search_string = f"files newer than {filename}"

        else:
            tmn = search_time = argone = 5
            search_string = "files 5 minutes old or newer"

        cprint.cyan(f'Searching for{" filtered" if filtered else ""} {search_string}\n')
        if iqt:
            print(f"Progress: {proval}", flush=True)
        # sys.stdout.flush()
        created = []

        current_time = datetime.now()
        search_start_dt = (current_time - timedelta(minutes=search_time))
        logger = logging.getLogger("FSEARCH")

        # Main search
        if not python or return_early:
            records = []
            mmin = ["-mmin", f"-{search_time}"]
            cmin = ["-cmin", f"-{search_time}"]
            _start = datetime.now()

            find_command = F + prune + ["("] + mmin + ["-o"] + cmin + [")"] + TAIL
            if search_list:

                search_paths = 'Running command:' + ' '.join(["find"] + search_list + ["("] + mmin + ["-o"] + cmin + [")"] + TAIL)

            init = True

            # t2 = time.perf_counter()
            # print(f'elapsed is {t2 - t:.3f}')  # time to get to this point

            records, recentnul = find_files(find_command, search_paths, records, recentnul, feedback)
            _end = time.time()

            if mounts:

                find_offset = time_convert(_end - _start, 60, 3)
                check_stop(stopf)
                mmin = ["-mmin", f"-{search_time + find_offset:.2f}"]
                cmin = ["-cmin", f"-{search_time + find_offset:.2f}"]

                find_command = ["find", *mounts] + ["("] + mmin + ["-o"] + cmin + [")"] + TAIL

                records, recentnul = find_files(find_command, search_paths, records, recentnul, feedback)
            end = time.time()

            proval += 10
            endval += 30

            if checksum:
                if init:
                    cstart = time.time()
                    cprint.cyan("Running checksum")

                # load cache after file search
                tout_start_dt = (start_dt - timedelta(minutes=search_time))
                _, created = init_recentchanges(script_dir, appdata_local, usrDIR, home_dir, tempwork, gnupg_home, cfr, tout_start_dt, xRC, _time, checksum, usr, moduleNAME, log_file, ll_level, supbrwLIST, algo=checkMETHOD, platform="Linux")

            recent, complete_1 = process_lines(process_line, records, search_start_dt, 'FSEARCH', user_setting, logging_values, cfr, iqt=iqt, strt=proval, endp=endval)

        # python
        else:
            init = True

            # original commented out was find files and hash after reading cache from xrc inotify
            #
            # recent, complete_1, end, cstart = find_scan(
            #     recent, complete_1, init, cfr, search_start_dt, user_setting, logging_values,
            #     end, cstart, exclDIRS, excluded_paths, iqt=iqt, logger=logger,
            #     strt=proval, endp=endval
            # )

            # t2 = time.perf_counter()
            # print(f'elapsed is {t2 - t:.3f}')  # time to get to this point
            records, _ = files_search(basedir, search_start_dt, feedback, exclDIRS, excluded_paths=excluded_paths, iqt=iqt, logger=logger, strt=proval, endp=endval)
            proval += 15
            end = time.time()

            if records:

                # load cache after file search
                tout_start_dt = (start_dt - timedelta(minutes=search_time))
                _, created = init_recentchanges(script_dir, appdata_local, usrDIR, home_dir, tempwork, gnupg_home, cfr, tout_start_dt, xRC, _time, checksum, usr, moduleNAME, log_file, ll_level, supbrwLIST, algo=checkMETHOD, platform="Linux")

                endval += 30

                if init and user_setting['checksum']:
                    out_text = "Running checksum."
                    if user_setting['feedback']:
                        out_text = "\n" + out_text
                    cprint.cyan(out_text)
                    cstart = time.time()

                recent, complete = process_lines(process_scan, records, search_start_dt, 'FSEARCH', user_setting, logging_values, cfr, iqt, proval, endval)
        cend = time.time()

        sys.stdout.flush()

        # end Main search

        if recent is None:
            sys.exit(1)

        check_stop(stopf)
        if cfr and recent:
            encr_cache(cfr, cache_f, email, usr, compLVL)
            # change_perm(cache_f, uid, gid)

        if not recent:
            cprint.cyan("No new files found")
            if iqt:
                print("Progress: 100.00%")
            return 0
            # for entry in recent:
            #     tss = entry[0].strftime(fmt)
            #     fp = entry[1]
            #     print(f'{tss} {fp}')

        proval = 60  # current progress
        endval = 90  # next

        complete = complete_1 + complete_2  # nsf append to rout in pstsrg before stat insert

        sortcomplete = recent

        sortcomplete.sort(key=lambda x: x[0])  # get everything from the start time

        srttime = sortcomplete[0][0]  # store the start time
        merged = sortcomplete[:]

        seen = {}

        for entry in merged:
            if len(entry) < 12:
                continue

            filepath = entry[1]
            cam_flag = entry[11]

            key = filepath

            if key not in seen:
                seen[key] = entry
            else:
                existing_entry = seen[key]
                existing_cam = existing_entry[11]

                if existing_cam == "y" and cam_flag is None:
                    seen[key] = entry

        deduped = list(seen.values())

        # inclusions from this script /  sort -u
        exclude_patterns = get_runtime_exclude_list(usrDIR, moduleNAME, usr, str(file_out), flth, dbtarget, cache_f, cache_s, gnupg_home, str(log_file), str(toml_default))

        def filepath_included(filepath, exclude_patterns):
            filepath = filepath.lower()
            return not any(filepath.startswith(p) for p in exclude_patterns)

        sortcomplete = [
            entry for entry in deduped
            if filepath_included(entry[1], exclude_patterns)
        ]

        # get everything before the end time to exclude weird files created in the future. Doesnt happen on windows **
        if not flsrh:
            start_dt = srttime
            range_sec = 300 if thetime == 'noarguser' else int(thetime)
            end_dt = start_dt + timedelta(seconds=range_sec)
            lines = [entry for entry in sortcomplete if entry[0] <= end_dt]
        else:
            lines = sortcomplete

        # filter out the /tmp files
        patterns = tuple(p for p in ('/tmp',) if isinstance(p, str) and p)
        tmp_lines = []
        non_tmp_lines = []

        for entry in lines:
            if entry[1].startswith(patterns):
                tmp_lines.append(entry)
            else:
                non_tmp_lines.append(entry)

        # tmp_lines = [entry for entry in lines if entry[1].startswith("/tmp")]  # original
        # non_tmp_lines = [entry for entry in lines if not entry[1].startswith("/tmp")]

        sortcomplete = non_tmp_lines
        tmpoutput = tmp_lines

        filtered_lines = []
        for entry in sortcomplete:
            if len(entry) > 18:
                ts_str = entry[0]
                escf_path = entry[18]
                filepath = entry[1]
                filtered_lines.append((ts_str, escf_path, filepath))

        tmpopt = filtered_lines  # human readable
        recent = tmpopt[:]

        # Apply filter. recent is unfiltered all data to store in db
        tmpopt = filter_lines_from_list(tmpopt, escaped_user, filter_escaped)

        logf = recent
        if filtered:
            logf = tmpopt

        temp_flnm = f"{moduleNAME}xSystemTmpfiles{argone}.txt"

        # Merge/Move old searches
        if sortcomplete:

            if method == 'rnt':

                check_stop(stopf)

                # if not iqt
                if "SRC" in argtwo:
                    if basedir != '/mnt/live/memory/changes':
                        res = porteus_linux_check(any_version=True)
                        if res:
                            is_porteus = True

                    # check
                    if is_porteus:
                        root_target, _, validrlt = copy_files(basedir, sortcomplete, tmpopt, argone, thetime, argtwo, usr, uid, gid, tempwork, autooutput, xzmname, cmode, start_dt, end_dt, range_sec, fmt, script_dir, return_early, logger)  # endtm

                        if return_early:
                            if root_target and validrlt:
                                if iqt:
                                    print(f"SRC: {root_target}")
                                else:
                                    print("Root:", root_target)
                                return 0
                            else:
                                return 1
                        else:

                            if validrlt:
                                cprint.cyan("Your module has been created. in /tmp")
                                # if argtwo == "SRC":
                                cprint.cyan(f"{filename}.xzm")
                                # else:
                                #     cprint.cyan("Total pull range:", endtm)
                                #     cprint.cyan(chxzm, "including a file manifest") ; print()
                            else:
                                cprint.cyan("There were no files to grab.")
                            print()

                    elif res is not None:
                        print("inconclusive if porteus SRC skipped.")
                        # is_porteus = False
                        # else:
                        # validrlt = copy_files(recent, recentnul, tmpopt, argone, thetime, argtwo, usr, tempwork, archivesrh, autooutput, xzmname, cmode, fmt, appdata_local)
                    # else:
                    #     print("An error occured in porteus_linux_check")

            sys.stdout.flush()
            oldsort = []
            if flsrh:
                flnm = f'xNewerThan_{parseflnm}{argone}'
                flnmdff = f'xDiffFromLast_{parseflnm}{argone}'
                temp_flnm = f"{moduleNAME}xSystemTmpfiles{parseflnm}{argone}"
            elif argf == "filtered":
                flnm = f'xFltchanges_{argone}'
                flnmdff = f'xFltDiffFromLastSearch_{argone}'
            else:
                flnm = f'xSystemchanges{argone}'
                flnmdff = f'xSystemDiffFromLastSearch{argone}'

            if method == "rnt":
                dirSRC = "/tmp"  # recentchanges
            else:
                dirSRC = usrDIR  # recentchanges search

            # is old search?
            result_output = os.path.join(dirSRC, f'{moduleNAME}{flnm}')

            if os.path.isfile(result_output):
                with open(result_output, 'r') as f:
                    oldsort = f.readlines()

            # Reset. move old searches
            clear_logs(dirSRC, method, '/tmp', moduleNAME, archivesrh)

            target_path = None

            # output /tmp file results
            # send Temp results to user
            if tmpoutput:
                # b_argone = '' if parseflnm.endswith('.txt') else str(argone)
                # target_filename = f"{moduleNAME}xSystemTmpfiles{parseflnm}{argone}"
                target_filename = temp_flnm

                target_path = os.path.join(usrDIR, target_filename)
                with open(target_path, 'w') as dst:
                    for entry in tmpoutput:
                        tss = entry[0].strftime(fmt)
                        fp = entry[1]
                        dst.write(f'{tss} {fp}\n')

            # Send search result sortcomplete to user
            removefile(result_output)
            with open(result_output, 'w') as f:
                for entry in logf:
                    tss = entry[0].strftime(fmt)
                    fp = entry[1]
                    f.write(f'{tss} {fp}\n')

            # 11/07/2026
            # moved connection from pstsrg to move current search into database before diffing
            # 07/31/2026
            # changed to sqlcipher

            # unlock the conn

            sys_tables, _, _ = get_idx_tables(basedir, cache_s)

            if iqt and not os.path.isfile(dbopt):
                print("recentchangessearch: cant find db unable to continue", dbopt)
                return 1

            p = get_cipher_key(dbtarget, email, usr)   # email was added
            if not p:
                return 1  # key missing or broken
            k = wrap_key(p)
            p = b'\x00' * len(p)

            if not iqt:
                try:
                    if not os.path.isfile(dbopt):
                        conn = create_db(dbopt, dbtarget, sys_tables, email, user=usr, action=True, key=k)
                        change_perm(dbopt, uid, gid, 0o644)
                        cprint.green('Persistent database created')
                        goahead = False
                except Exception as e:
                    print("Failed to create db:", e)
                    return 1

            if not conn:
                try:
                    conn = sqlcipher3.connect(dbopt)  # conn = create_conn(dbopt, dbtarget, email, key=k)
                    conn.set_key(k)
                    conn.execute("PRAGMA foreign_keys = ON")
                except Exception as e:
                    print(f'failed with error: {e}')
                    print()
                    print("Unable to connect to database and do hybrid analysis")
                    return 1

            # conn.execute("PRAGMA foreign_keys = ON")  foreign keys set in create_db from create_conn
            c = conn.cursor()

            if move_searches(c, logf, oldsort, argone, argf, search_start_dt, flsrh, validrlt, archivesrh, fmt):
                conn.commit()

            diff_file = os.path.join(dirSRC, moduleNAME + flnmdff)

            # Difference file
            if oldsort:
                nodiff = True

                clean_oldsort = [line.rstrip('\n') for line in oldsort if line]
                clean_logf_set = set(f'{entry[0].strftime(fmt)} {entry[1]}' for entry in logf)
                difference = [line for line in clean_oldsort if line not in clean_logf_set]  # the files not in this search

                if difference:
                    diffrlt = True
                    removefile(diff_file)
                    with open(diff_file, 'w') as file2:
                        for entry in difference:
                            print(entry, file=file2)
                        file2.write("\n")

                    # preprocess before db/ha. The differences before ha and then sent to processha after ha
                    processha.isdiff(sortcomplete, absent, rout, diff_file, difference, flsrh, srttime, fmt)

            proval = 65  # - 90%   normal for finishing pstsrg

            # file doctrine
            if postop:
                endval = 85  # adjust 65% - 85%
            # if scanIDX:
            #     endval = 80  # adjust 65% - 80%
            # if postop and scanIDX:
            #     endval = 75

            check_stop(stopf)
            if iqt:
                print(f"Progress: {proval}", flush=True)

            # pass some analytics into pstsrg
            el = end - start
            el2 = cend - cstart
            total_time = el + el2
            total_files = len(sortcomplete)

            # Backend
            # def main(dbopt, dbtarget, xdata, complete, rout, created, cachermPATTERNS, user_setting, logging_values, total_time, total_files, sys_tables, goahead, conn, k, iqt=False, strt=65, endp=90):
            dbopt, data = pst_srg(
                dbopt, dbtarget, sortcomplete, complete, rout, created, cachermPATTERNS, user_setting, logging_values,
                total_time, total_files, sys_tables, goahead, conn, k, iqt=iqt, strt=proval, endp=endval
            )
            # dbopt return from pst_srg is either path, encr_error, new_profile or None
            proval = endval
            endval = 100

            if not dbopt:
                print("There is a problem in pst_srg no return value. likely database wasnt created, path to database did not exist or permission issue")
                return 1
            # if iqt:
            #     proval += 1
            #     print(f"Progress: {proval}")  # print +1 for stop request polling Linux *
            # if dbopt and dbopt != "encr_error":
            #     if os.path.isfile(dbtarget):
            #         change_perm(dbtarget, uid, gid, 0o644)

            #
            csum, unique_files, lifetime_throughput, ha_total_time, logger_total_time = data

            # for benchmarking pstsrg returned the time for multiprocessing ect. This can help verify if any changes or new designs improve performance and also
            # where the bulk of the work is. This data isnt stored so it is essentially free and adds no complexity.
            if analytics:
                if dbopt not in ("new_database", "encr_error", "db_error"):  # "new_profile" would be not to scan index as it was just made
                    valid_data = True

                    # see hanly python overhead
                    # if ha_total_time:
                    #     print("Hanly total time:", format(ha_total_time, ".3f"), "seconds", "logger:", format(logger_total_time, ".4f"), "seconds")

            # Diff output to user
            processha.processha(rout, absent, diff_file, cerr, flsrh, argf, srttime, escaped_user, supbrwLIST, filter_escaped, suppress_browser, suppress)

            # Filter hits
            update_filter_csv(recent, flth, escaped_user, filter_escaped)
            sys.stdout.flush()

            # File doctrine
            if postop:
                outpath = os.path.join(usrDIR, tsv_doc)
                # if not os.path.isfile(outpath):
                # run_doctrine(appdata_local, usrDIR, sortcomplete, tmpopt, logf, rout, toml_file, escaped_user, method, fmt)
                # cprint.green(f"File doctrine.tsv created {usrDIR}/{tsv_doc}")
                # change_perm(outpath, uid, gid)
                if build_tsv(sortcomplete, tmpopt, logf, rout, created, escaped_user, filter_escaped, outpath, method, fmt):
                    # change_perm(outpath, uid, gid)
                    cprint.green(f"File doctrine.tsv created {usrDIR}/{tsv_doc}")
                if os.path.isfile(outpath):
                    change_perm(outpath, uid, gid)
                # elif not iqt:
                #     # update_toml_values({'diagnostics': {'postop': False}}, toml_file)  # if one was already made disable the setting
                #     config['diagnostics']['postop'] = False
                #     dump_toml(None, config, toml_file)

            # Terminal output process scr/cer

            # csum could be and was returned from filter_output in processha but instead is returned from hanly incase scr or cerr
            # files are stale by somehow being reused

            # terminal output is filtered for browser suppressions or entirely suppressed except for critical events
            # critical events are Suspect and COLLISION

            # scr feedback
            #
            # this is the second filter_output call after cerr in processha
            #
            # if there was a critical event nothing gets output to terminal
            #
            # primary: Checksum color: blue
            # other: any color: yellow
            # scr is added to the end

            if not csum and not suppress:
                if os.path.exists(scr):
                    filter_output(scr, escaped_user, 'Checksum', 'no', 'blue', 'yellow', 'scr', supbrwLIST, suppress_browser, suppress)

            # cerr priority
            #
            # can start with Warning file, Warning symlink, Warning high, Suspect and COLLISION
            #
            # filter_output output earlier with call in processha
            #
            # primary: Warning color: yellow
            # cricital: Suspect color: red
            # elevated is added to the end

            if csum:
                if os.path.isfile(cerr):
                    with open(cerr, 'r') as src, open(diff_file, 'a') as dst:
                        dst.write("\ncerr\n")
                        for line in src:
                            if line.startswith("Warning"):
                                continue
                            dst.write(line)
                    removefile(cerr)

            # summary
            #
            # Instead of having more than two colors. Colors are split between scr and cerr. The variety is from the different conditions of the file output
            # from hanly. Adding too many specific conditions is unnecessary.
            #
            # the only sorting is cerr comes before scr. normal output will be blue or yellow from scr. If there is a critical event
            # output will be yellow or red.

            # end Terminal output

            if os.path.isfile(result_output) and os.path.getsize(result_output) != 0:
                syschg = True
                change_perm(result_output, uid, gid)  # 0o600

                if iqt:
                    print(f"RESULT: {result_output}")  # alternative wrapper to open text editor
                # # print(result_output)
                # else:
                # # write search file location to open as non root
                #    with open(file_out, 'w') as f1:
                #        f1.write(result_output)
                #    change_perm(file_out, uid, gid)

            # Cleanup
            if os.path.isfile(scr):
                removefile(scr)

            if target_path:
                change_perm(target_path, uid, gid)

            change_perm(flth, uid, gid)

        try:

            logic(syschg, nodiff, diffrlt, validrlt, thetime, argone, argf, result_output, filename, flsrh, method)  # feedback

            if not iqt:
                dspEDITOR, dspPATH = resolve_editor(dspEDITOR, dspPATH_frm, toml_file)
                display(dspEDITOR, result_output, dspPATH, syschg, usr)  # open text editor?

            if analytics:

                print(f'Search took {el:.3f} seconds')
                if checksum:
                    print(f'Checksum took {el2:.3f} seconds')
                print()

                print("Files scanned:", total_files)
                throughput = total_files / total_time
                if total_files != 0:

                    output = "Perceived throughput: {:.3f} files per second".format(throughput)
                    if valid_data:
                        output += f" Lifetime throughput: {lifetime_throughput:.3f}" if lifetime_throughput else ""
                    print(output)
                    if unique_files:
                        print()
                        print("Total unique files in logs:", unique_files)
            print()

        except Exception as e:
            print(f"Error in logic or display {type(e).__name__} : {e}")

        # removed below to handle scan idx after this script in qt as scanning a profile index from commandline is unecessary hence
        # why its removed from the script. Makes it less complex and its a feature that wouldnt be used because there is a gui
        #

        # Scan system index. If it is from the command line and a new profile was just made dont scan it.
        # Encryption failure dont scan as there is a problem.
        # if dbopt not in ("new_profile", "encr_error", "db_error") and scanIDX:  # Scan system index. If it is from the command line and a new profile was just made dont scan it. Encryption failure dont scan as there is a problem.

        #     cprint.green('Running postop system index scan.')

        #     # append to old or use new default
        #     diff_file = diff_file if diffrlt else get_diff_file(usrDIR, moduleNAME)

        #     check_stop(stopf)
        #     rlt = scan_system(appdata_local, dbopt, dbtarget, basedir, usr, cache_s, email, diff_file, analytics, show_diff, show_previous, iqt=iqt, strt=proval, endp=endval)
        #     if not iqt and not autoIDX:  # if commandline, turn off so doesnt scan every time
        #         # update_toml_values({'diagnostics': {'scanIDX': False}}, toml_file)
        #         config['diagnostics']['scanIDX'] = False
        #         dump_toml(None, config, toml_file)
        #         #
        #         #
        #         #
        #     if rlt != 0:
        #         if rlt == 1:
        #             print("Post op index scan failed scan_system dirwalker.py")
        #             return 1
        #         if rlt == 7:
        #             if not iqt:
        #                 print("No profile created. set proteusSHIELD to create profile")
        #             else:
        #                 print("No profile created. run build IDX on pg2")
        #         else:
        #             print(f"Unexpected error scan_system : error code {rlt}")
        #             return rlt

        change_perm(diff_file, uid, gid)

        if syschg:
            if iqt:
                print("Progress: 100%", flush=True)
            return 0
        return 1


def main_entry(argv):
    parser = build_parser()
    args = parser.parse_args(argv)

    calling_args = [
        args.argone,
        args.argtwo,
        args.usr,
        args.pwd,
        args.argf,
        args.method,
        args.iqt,
        args.drive,
        args.dtype,
        args.db_output,
        args.cache_file,
        args.post_OP,
        args.gnupghome
    ]

    result = main(*calling_args)
    sys.exit(result)
