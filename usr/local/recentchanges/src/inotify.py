from pathlib import Path
from src.inotifyfunctions import init_recentchanges
from src.logs import setup_logger
# import logging


def start_watchdog(script_dir, appdata_local, usrDIR, home_dir, temp_dir, gnupg_home, _time, user, moduleNAME, log_file, ll_level, checkMETHOD, *supbrwLIST):

    setup_logger(log_file, ll_level, "INOTIFY")

    appdata_local = Path(appdata_local)

    checksum = True
    xRC = True
    tout_start_dt = None
    cfr = None

    ret, _ = init_recentchanges(script_dir, appdata_local, usrDIR, home_dir, temp_dir, gnupg_home, cfr, tout_start_dt, xRC, _time, checksum, user, moduleNAME, log_file, ll_level, supbrwLIST, algo=checkMETHOD, platform="Linux")
    # logging.debug("out")
    # with open("/home/guest/inotify", "a") as f:
    #     f.write(str(ret) + "\n")
    if ret:
        return 0
    return 1
