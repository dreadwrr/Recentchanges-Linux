#!/usr/bin/env python3
# v6.8                                                       12/12/2026
# This script is the entry point for recentchanges. The inv flag is passed in from from /usr/local/recentchanges/filteredsearch script from /usr/local/bin/rnt symlink
#
# There are 2 positional arguments. a third is the inv flag
# the filtered arg just changes a regular search to the inverse for recentchanges search, recentchanges search n, recentchanges search myfile
#
# for recentchanges the arguments shift. as its recentchanges or recentchanges n. There is a SRC tag which will make a .xzm
# from a root directory with the most recent files.
#
# the main purpose is to output unfiltered system files and tmp files. 
#
# recentchanges - output to /tmp
# can take 1 argument the time n or no arguments for 5 minutes. 
# as well as the SRC tag recentchanges SRC 60, recentchanges 60 SRC or recentchanges SRC
#
# recentchanges search - output to Downloads 
# can take 1 argument the time n or no arguments for 5 minutes. 
# as well as newer than file with recentchanges search myfile or recentchanges search /home/guest/myfile. it is filtered rather than unfiltered and if called from rnt symlink its unfiltered
# .
# recentchanges query - show stats from the database from past searches
#
# recentchanges reset - delete gpg key and gpg files and prompt to reset config files
#
# argone - the search time for `recentchanges` or the keyword search for `recentchanges search` or keyword query to get stats from database
# argtwo - search time for `recentchanges search`
# argf - inv flag from rnt symlink
# flake8: noqa: E402
import os
import shlex
import sys
import tomllib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.configfunctions import find_install
from src.configfunctions import get_config
from src.gpgcrypto import GPGStatus
from src.gpgcrypto import start_user_agent
from src.gpgkeymanagement import iskey
from src.logs import check_log_perms
from src.query import main as query_main
from src.recentchangessearch import main as recentchanges_main


def get_exports():
    if len(sys.argv) < 2:
        print("Usage: get_exports.py <username>", file=sys.stderr)
        return 1
    user = sys.argv[1]
    is_reset = sys.argv[2] if len(sys.argv) > 2 else None
    appdata_local = find_install()  # software install aka workdir

    config, toml_file, json_file, home_dir, xdg_config, xdg_runtime, xdg_state, user, uid, gid = get_config(appdata_local, user, platform="Linux")
    if not config:
        return 1
    log_dir = home_dir / ".local" / "state" / "recentchanges" / "logs"

    if xdg_state:
        log_dir = Path(xdg_state) / "recentchanges" / "logs"

    user_log = config.get("logs", {}).get("userLOG")
    root_log = config.get("logs", {}).get("rootLOG")
    log_file = user_log if user != "root" else root_log
    log_path = log_dir / log_file
    check_log_perms(user, log_path, log_dir)
    # ll_level = config['search']['logLEVEL']
    # setup_logger(log_path, ll_level, "EXPORTS")

    # to /usr/local/bin/recentchanges
    nested_sections = {
        'email': ['backend'],
        'name': ['backend'],
        'dspEDITOR': ['display'],
        'dspPATH': ['display']
    }

    for key_name, parent_sections in nested_sections.items():
        for section in parent_sections:
            value = config.get(section, {}).get(key_name)
            if value is not None:
                val = str(value).lower() if isinstance(value, bool) else str(value)
                print(f'export {key_name}={shlex.quote(val)}')

    # all
    # flatten_sections = ['backend', 'logs', 'search', 'analytics', 'display', 'diagnostics', 'paths']
    #
    # for section in flatten_sections:
    #    section_data = config.get(section, {})
    #    for k, v in section_data.items():
    #        val = str(v).lower() if isinstance(v, bool) else str(v)
    #        print(f'export {k}={shlex.quote(val)}')

    home_dir = os.path.join(home_dir, ".local", "share", "recentchanges")

    export_a = {
        "home_dir": home_dir,
        "tomlf": str(toml_file),
        "CMD_LINE": "1",
        "LAUNCHED_NON_ROOT": user,
        "XDG_CONFIG_HOME": xdg_config,
        "XDG_RUNTIME_DIR": xdg_runtime,
        "XDG_STATE_DIR": xdg_state
    }

    for name, value in export_a.items():
        if value is not None:
            print(f"export {name}={shlex.quote(str(value))}")
    if is_reset != "reset":

        pst_data = Path(home_dir) / ".local" / "share" / "save-changesnew"
        # os.makedirs(pst_data, mode=0o755, exist_ok=True)
        # with open('/tmp/debug-output', 'w') as k:
        #     k.write(str(pst_data) + '\n')

        # Warm the user gpg agent for root
        email = config['backend']['email']
        is_key = iskey(email)
        if is_key:

            cache_f_frm = pst_data / "ctimecache.gpg"
            dbtarget = pst_data / "recent.gpg"

            cache_f = None
            if cache_f_frm.is_file():
                cache_f = str(cache_f_frm)
            elif dbtarget.is_file():
                cache_f = str(dbtarget)
            if cache_f:

                res = start_user_agent(user, email, cache_f, str(toml_file))  # pass the config as a temp file as input
                if res != GPGStatus.ERR_OK:
                    if res == GPGStatus.DECRYPT_FAIL:
                        return 2
                    elif res == GPGStatus.NO_KEY:
                        return 3
                    elif res == GPGStatus.NO_PINENTRY:
                        # or inappropriate ioctl for device
                        return 4
                    elif res == GPGStatus.BAD_PASSPHRASE:
                        return 7
                    else:
                        return res


if __name__ == "__main__":
    sys.exit(get_exports())

# Notes and drafting:
# using an app specific gpupg home cluttered the folder and proved to be more difficult than just using the users homedir
# gnupg_home = appdata_local / "gnupg"
# print(f'export GNUPGHOME={shlex.quote(str(gnupg_home))}')


def main(argv):
    max_len = 6
    arglen = len(argv)
    if arglen > max_len:
        print("Incorrect usage. max args 6. provided: ", arglen)
        print("Required <username> <PWD>")
        print("please call from /usr/local/bin/recentchanges")
        return 1
    elif arglen < 3:
        print("Incorrect usage. <username> <PWD> please call from /usr/local/bin/recentchanges")
        return 1

    usr = argv[1]
    pwd = argv[2]

    argone = argv[3] if len(sys.argv) > 3 and argv[3] else "noarguser"
    argtwo = argv[4] if len(sys.argv) > 4 and argv[4] else "noarguser"

    srcMODE = ("SRC", "--SRC")

    srcDIR = ""
    method = ""
    argf = ""

    if argone == "inv":
        argf="filtered"
        argone="noarguser"
    elif argtwo == "inv":
        argf="filtered"
        argtwo="noarguser"
    elif "inv" in argv:
        argf = "filtered"

    if argone == "query" or argone == "reset":
        reset = argone == "reset"
        return query_main(user=usr, reset=reset)

    elif argone == "search":  # recentchanges search
        thetime = argtwo
        return recentchanges_main(argone, thetime, usr, pwd, argf, method)

    else:  # recentchanges

        thetime = argone  # shift for recentchanges
        method = "rnt"

        if thetime in srcMODE:
            thetime = argtwo if argtwo not in srcMODE else "noarguser"

        if argtwo == "search":
            print("Exiting not a search.")
            return 1

        srcDIR = next((x for x in sys.argv[1:] if x in srcMODE), "noarguser")

        return recentchanges_main(thetime, srcDIR, usr, pwd, argf, method)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
