#!/usr/bin/env python3
# flake8: noqa: E402
import sys
from src.dirwalker import main_entry as dirwalker_main
from src.dirwalkersrg import set_hardlinks
from src.findfile import main_entry as findfile_main
from src.inotify import start_watchdog
from src.gpgkeymanagement import import_key
from src.qtdrivefunctions import perform_read_test
from src.qtfunctions import load_file_manager
from src.qtfunctions import load_konsole
from src.qtfunctions import kill_process
from src.qtfunctions import set_clock
from src.recentchangessearch import main as recentchanges_main
from src.recentchangessearchparser import build_subparser
from src.rntchanges import main as rntchanges_main
from src.rntchangesfunctions import display
from scripts.watchdog_linux import main as watchdog_main
# 12/18/2026


def dispatch_internal(argv):
    arglen = len(argv)
    if arglen >= 3:
        script = argv[1].lower()
        args = argv[2:]
        cmd = args[0]

        if arglen > 6:

            DISPATCH_MAP = {
                "dirwalker.py": {
                    "hardlink": 9,
                    "scan": 8,
                    "build": 8,
                    "downloads": 7,
                },
                "recentchangessearch.py": recentchanges_main,
                "findfile.py": findfile_main,
                "import": import_key,
                "watchdog_linux.py": watchdog_main
            }

            entry = DISPATCH_MAP.get(script)

            # uid_str = os.environ.get("PKEXEC_UID")
            # if uid_str:
            # usr_name = pwd.getpwuid(os.geteuid()).pw_name

            # set process group for SIGINT SIGTERM
            # os.setsid()
            # p_id = os.getpgid(0)  # print("pid",  p_id)

            if isinstance(entry, dict):
                if cmd not in entry:
                    print(
                        f"Invalid parameter for dirwalker; expected one of: "
                        f"{'/'.join(entry.keys())}, got {cmd}"
                    )
                    sys.exit(1)
                min_args = entry[cmd]
                if len(args) < min_args:
                    print(f"Not enough args for '{cmd}', expected {min_args}, got {len(args)}")
                    sys.exit(1)

                sys.exit(dirwalker_main(args))

            elif entry:
                if script == "recentchangessearch.py":
                    recent_args = build_subparser(script)
                    sys.exit(entry(*recent_args))
                elif script == "findfile.py":
                    sys.exit(entry(args))
                elif script == "import":
                    sys.exit(entry(args))  # return(entry(args))
                elif script == "watchdog_linux.py":
                    sys.exit(entry(*args[1:]))

        if script == "run":
            if arglen >= 4:
                if cmd == "benchmark":
                    sys.exit(perform_read_test(*args[1:]))
                elif cmd == "watchdog":
                    sys.exit(start_watchdog(*args[1:]))
                elif cmd == "hardlinks":
                    sys.exit(set_hardlinks(*args[1:]))
                elif cmd == "filemanager":
                    sys.exit(load_file_manager(*args[1:]))  # lclhome, popPATH=
                elif cmd == "terminal":
                    sys.exit(load_konsole(*args[1:]))  # lclhome, popPATH=
                elif cmd == "kill":
                    sys.exit(kill_process(*args[1:]))
                elif cmd == "display":
                    sys.exit(display(*args[1:], True))
                elif cmd == "setclock":
                    sys.exit(set_clock(*args[1:]))
                
            print("invalid run command", cmd)
            sys.exit(1)
    # with open("/home/guest/parser", "w") as f:
    #     f.write("bp")
    sys.exit(rntchanges_main(argv))

