import csv
import os
import re
import shlex
import subprocess
import sys
import tempfile
import traceback
from enum import IntEnum
from io import StringIO
from typing import Any
from .configfunctions import user_info
from .pyfunctions import cnc


class GPGStatus(IntEnum):
    ERR_OK = 0
    DECRYPT_FAIL = 1001
    NO_KEY = 1002
    NO_PINENTRY = 1003
    BAD_PASSPHRASE = 1004


HEX = b"0123456789abcdef"


def set_cmd(user):
    cmd = []
    if user:
        if user != 'root':
            cmd += ["sudo", "-u", user]
    return cmd


def wrap_key(p: bytearray) -> bytearray:
    '''
        convert the raw 32 byte stored cipher key to a 64 byte hex key for sqlcipher blob notation x'' (3 bytes).
        The final key being 67 bytes. This allows bypassing KDF and sqlcipher accepts it as the full key.
    '''
    k = bytearray(b"x'") + bytearray(2 * len(p)) + bytearray(b"'")
    for i, b in enumerate(p):
        k[2 + 2*i] = HEX[b >> 4]  # shift higher bits to lower
        k[3 + 2*i] = HEX[b & 15]  # mask lower bits
    return k


def get_cipher_key(src: str, r_email: str, user=None) -> bytearray | None:
    """ return raw 32 bytes """
    try:
        buf = bytearray(32)

        if not os.path.isfile(src):
            buf = create_cipher_key(src, r_email, user)
        else:
            # original
            # result = subprocess.run(['gpg', '--decrypt', src], capture_output=True, check=True)
            # return bytearray(result.stdout)  # return result.stdout

            view = memoryview(buf)

            oversized = False
            n = 0

            with tempfile.TemporaryFile() as err_file:
                cmd = set_cmd(user)
                cmd += ['gpg', '--quiet', '--decrypt', src]
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err_file, bufsize=0)  # stderr=subprocess.PIPE

                while n < 32 and (r := p.stdout.readinto(view[n:])):
                    n += r

                if n == 32 and p.stdout.read(1):
                    oversized = True
                    print("[ERROR] decrypted key exceeds 32 bytes")
                    p.terminate()

                p.stdout.close()
                # err = p.stderr.read()
                # p.stderr.close()

                rc = p.wait()
                err_file.seek(0)
                err = err_file.read()

            if rc or n != 32 or oversized:
                buf[:] = b'\00' * len(buf)
                raise subprocess.CalledProcessError(p.returncode, p.args, stderr=err)

        return buf

    except subprocess.CalledProcessError as e:
        err_msg = e.stderr.decode().strip() if e.stderr else str(e)
        print(f"[ERROR] could not get cipher key: {err_msg}")
        return None


def create_cipher_key(opt, r_email, user=None):
    cipher_key = os.urandom(32)  # random 256-bit
    cmd = set_cmd(user)
    cmd += ['gpg', '-e', '-r', r_email, '-o', opt]
    subprocess.run(cmd, input=cipher_key, check=True)

    return bytearray(cipher_key)


def encr_cache(cfr, cache_f, email, user, compLVL):
    data_to_write = dict_to_list(cfr)
    ctarget = dict_string(data_to_write)

    nc = cnc(cache_f, compLVL)

    new_file = False
    if not os.path.isfile(cache_f):
        new_file = True

    rlt = encrm(ctarget, cache_f, email, user=user, no_compression=nc, armor=False)
    if not rlt:
        print("Reencryption failed cache not saved.")

    return new_file


def encr_sys_cache(dir_data, cache_s, email, user=None):
    data_to_write = dict_to_list_sys(dir_data)
    ctarget = dict_string(data_to_write)
    if encrm(ctarget, cache_s, email, user=user, no_compression=False, armor=False):
        return True
    return False


# enc mem
def encrm(c_data: str, opt: str, r_email: str, user=None, no_compression=False, armor=False) -> bool:
    # user = None  # force root gpg agent
    try:
        cmd = set_cmd(user)
        cmd += ["gpg", "--batch", "--yes", "--encrypt", "-r", r_email, "-o", opt]

        if no_compression:
            cmd.extend(["--compress-level", "0"])

        if armor:
            cmd.append("--armor")

        subprocess.run(
            cmd,
            input=c_data.encode("utf-8"),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        return True

    except subprocess.CalledProcessError as e:
        err_msg = e.stderr.decode().strip() if e.stderr else str(e)
        print(f"[ERROR] Cache Encryption failed: {err_msg}")
    return False


# # dec mem
# def decrm(src: str, user=None) -> str | None:
    # # user = None
    # cmd = set_cmd(user)
    # cmd += ["gpg", "--decrypt", src]
    # ret = subprocess.run(cmd, stdout=subprocess.PIPE)
    # if ret.returncode != 0:
    #     return None
    # return ret.stdout.decode("utf-8")
# dec mem
def decrm(src: str, user=None) -> str | None:
    # user = None
    cmd = set_cmd(user)
    cmd += ["gpg", "--decrypt", src]
    ret = subprocess.run(cmd, stdout=subprocess.PIPE)
    if ret.returncode != 0:
        return None
    return ret.stdout.decode("utf-8")


def encr(database, opt, email, user=None, no_compression=False, dcr=False):
    try:
        # user = None
        cmd = set_cmd(user)
        cmd += ["gpg", "--yes", "--encrypt", "-r", email, "-o", opt,]
        if no_compression:
            cmd.extend(["--compress-level", "0"])
        cmd.append(database)
        subprocess.run(cmd, capture_output=True, text=True, check=True)
        if not dcr:
            os.remove(database)
        return True
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] Failed to encrypt:  {e} return_code: {e.returncode}")
        combined = "\n".join(filter(None, [e.stdout, e.stderr]))
        if combined:
            print("[OUTPUT]\n" + combined)
    except FileNotFoundError:
        print("[ERROR] GPG not found. Please ensure GPG is installed.")
    except Exception as e:
        print(f"[ERROR] : {e} {type(e).__name__} \n {traceback.format_exc()}")
    return False


def decr(src, opt, user=None):
    if os.path.isfile(src):
        # user = None
        cmd = set_cmd(user)
        cmd += ["gpg", "--yes", "--decrypt", "-o", opt, src]
        result = subprocess.run(cmd, capture_output=True, text=True)  #
        return result.returncode == 0, result.stderr

    return False, f"[ERROR] File {src} not found. Ensure the .gpg file exists."


def decr_ctime(cache_f: str, user: str, iqt: bool) -> dict:
    if not cache_f or not os.path.isfile(cache_f):
        return {}

    # if not iqt:
    #   res = start_user_agent(user, cache_f)
    #   if res != GPGStatus.ERR_OK:
    #       print(f"there may be no key for {cache_f} delete the file to reset")
    #       sys.exit(res)

    csv_path = decrm(cache_f, user)
    if not csv_path:
        if csv_path is None:
            print("if having problems run recentchanges reset to clear .gpg files and keys")
        print(f"Unable to retrieve cache file {cache_f}. cache file might be corrupt removing the file may resolve issue. quitting.")
        sys.exit(1)

    cfr_src = {}
    reader = csv.DictReader(StringIO(csv_path), delimiter='|')

    for row in reader:
        root = row.get('root')
        if not root:
            continue

        # normalize types
        try:
            entropy = float(row['entropy'] if row.get('entropy') else None)
        except ValueError:
            entropy = None
        try:
            size = int(row['size']) if row.get('size') else None
        except ValueError:
            size = None
        try:
            modified_ep = int(row['modified_ep']) if row.get('modified_ep') else None
        except ValueError:
            modified_ep = None
        if modified_ep is None:
            continue
        cfr_src.setdefault(root, {})[modified_ep] = {
            "checksum": row.get('checksum', None),
            "entropy": entropy,
            "mime": row.get('mime', None),
            "size": size,
            "modified_time": row.get('modified_time', None),
            "owner": row.get('owner', None),
            "domain": row.get('domain', None)
        }

    return cfr_src


# commandline start the users gpg agent before decrypting the cache file above ***
# also used for processhandler.py to start the gpg agent before QProcess
def start_user_agent(user, email, gpg_file=None, input_source=None):

    # user = None  # force root gpg agent
    cmd = set_cmd(user)
    if gpg_file:
        cmd += ["gpg", "--decrypt", "--dry-run", gpg_file]
    elif input_source:
        cmd += ["gpg", "--local-user", email, "--output", "/dev/null", "--sign", input_source]
    else:
        # print("start user agent no input")
        return GPGStatus.DECRYPT_FAIL
    result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode == 0:
        return GPGStatus.ERR_OK
    stderr = result.stderr
    if stderr:
        for line in stderr.splitlines():
            ln = line.lower()
            if "no secret key" in ln:
                return GPGStatus.NO_KEY
            elif "ioctl" in ln or "no pinentry" in ln:
                return GPGStatus.NO_PINENTRY
            elif "bad passphrase" in ln:
                return GPGStatus.BAD_PASSPHRASE
        print(stderr)
    return GPGStatus.DECRYPT_FAIL


# Qt precache or refresh gpg passphrase.
# this function either refreshes the passphrase or can detect when passphrase has expired so can prompt
# the user in the gui to user terminal as many would have curses or tty pinentry
def start_gpg_agent(email):
    """ purpose to know when passphrase has expired then prompt with Qt dialog """
    result = subprocess.run(["gpg", "--default-key", email, "--pinentry-mode", "loopback", "--passphrase", "phraseunkown", "-s"], input=b"", capture_output=True)
    if result.returncode == 0:
        return True
    for line in result.stderr.split(b'\n'):
        # print(line.decode('utf-8', errors='ignore'))
        # if b"ioctl" in line.lower():  # wont show up with loopback
        #     return None
        if email.encode() not in line:
            if b"bad passphrase" in line.lower():
                # print(line.decode('utf-8', errors='ignore'))
                return False
            # print(line.decode('utf-8', errors='ignore'))
    for line in result.stdout.split(b'\n'):
        if b"bad passphrase" in line.lower():
            # print(line)
            return False

    return None


# probe the gpg agent for pin-entry program
def test_gpg_agent(email):
    """ If result is None there is no tty and user is using tty or curses
    purpose is to refresh the cached passphrase or see if passphrase has expired """
    result = subprocess.run(["gpg", "--default-key", email, "-s"], input=b"", capture_output=True)
    # for line in result.stdout.decode('utf-8', errors='ignore').split('\n'): # slower
    #     if 'bad passphrase' in line.lower():
    #         return False
    # for line in result.stderr.decode('utf-8', errors='ignore').split('\n'): # slower
    #     if 'ioctl' in line.lower():
    for line in result.stderr.split(b'\n'):
        # print(line.decode('utf-8', errors='ignore'))
        if b"ioctl" in line.lower():
            return None
        if email.encode() not in line:
            if b"bad passphrase" in line.lower():
                return False
            # print(line.decode('utf-8', errors='ignore'))
    for line in result.stdout.split(b'\n'):
        if b"bad passphrase" in line.lower():
            return False
    return result.returncode == 0


def parse_gpg_agent_conf(gnupg_home, home_dir) -> dict[str, Any]:
    if not gnupg_home:
        gnupg_home = home_dir / ".gnupg"

    conf = gnupg_home / "gpg-agent.conf"
    opts = {}
    if not conf.is_file():
        return opts

    for raw in conf.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            parts = shlex.split(line, comments=True, posix=True)
        except ValueError:
            continue
        if not parts:
            continue

        key = parts[0]
        val = True if len(parts) == 1 else " ".join(parts[1:])
        opts[key] = val
    return opts


# can also delete the key with the subid from fingerprint of the .gpg file
def get_subkey_id(gpg_file) -> str | None:
    result = subprocess.run(
        ["gpg", "--decrypt", "--dry-run", gpg_file],
        capture_output=True,
        text=True,
        stderr=subprocess.STDOUT
    )
    for line in result.stdout.split('\n'):
        if 'encrypted' in line.lower():
            match = re.search(r'ID ([A-F0-9]+)', line)
            if match:
                return match.group(1)

    return None


# ensure recent.gpg is owned by user. checks if the user can
# decrypt the encrypted file and confirm valid key
def gpg_can_decrypt(usr, dbtarget):
    if not os.path.isfile(dbtarget):
        return True
    # cmd = []
    if usr != 'root':
        st = os.stat(dbtarget)
        is_owned_by_root = (st.st_uid == 0)
        if is_owned_by_root:
            print(f"{dbtarget} is owned by root. permission must be owned by {usr}. set permission to continue.")
            uinp = input(f"change permission to {usr} for {dbtarget} (Y/N): ").strip().lower()
            if uinp == 'y':
                _, _, _, uid, gid = user_info(usr)
                res = subprocess.run(["sudo", "chown", f"{uid}:{gid}", dbtarget], capture_output=True, text=True)
                if res.returncode != 0:
                    print("failed to set permissions.")
                    return False
                if res.stdout:
                    print(res.stdout)
            elif uinp == 'n':
                return False
            else:
                print("Invalid input, please enter 'Y' or 'N'.")
    return True


# prepare for file output
def dict_to_list(cachedata: dict[str, dict[Any, dict[str, Any]]]) -> list[dict[str, Any]]:
    data_to_write = []
    for root, versions in cachedata.items():
        for modified_ep, metadata in versions.items():
            row = {
                "checksum": metadata.get("checksum") or '',
                "entropy": '' if metadata.get("entropy") is None else metadata["entropy"],
                "mime": '' if metadata.get("mime") is None else metadata["mime"],
                "size": '' if metadata.get("size") is None else metadata["size"],
                "modified_time": '' if metadata.get("modified_time") is None else metadata["modified_time"],
                "modified_ep": '' if modified_ep is None else modified_ep,
                # "user": metadata.get("user"),
                # "group": metadata.get("group"),
                "root": root,
            }
            data_to_write.append(row)
    return data_to_write


# prepare for file output
def dict_to_list_sys(cachedata: dict[str, dict[str, Any]]) -> list[dict[str,  Any]]:
    data_to_write = []
    for root, metadata in cachedata.items():
        row = metadata.copy()
        row['root'] = root
        data_to_write.append(row)
    return data_to_write


def dict_string(data: list[dict]) -> str:
    if not data:
        return ""
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=data[0].keys(), delimiter='|', quoting=csv.QUOTE_MINIMAL)
    writer.writeheader()
    writer.writerows(data)
    return output.getvalue()


def encrypt_to_text(notes: str, email: str) -> str | None:  # , user=None

    # cmd = set_cmd(user)
    cmd = ["gpg", "--batch", "--yes", "--armor", "--encrypt", "-r", email]

    res = subprocess.run(
        cmd,
        input=notes.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if res.returncode != 0:
        return None  # or raise with res.stderr.decode()
    return res.stdout.decode("utf-8")


def decrypt_from_text(cipher_text: str) -> str | None:
    cmd = ["gpg", "--decrypt"]
    res = subprocess.run(
        cmd,
        input=cipher_text.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    if res.returncode != 0:
        stderr_text = res.stderr.decode("utf-8", errors="replace")
        for line in stderr_text.splitlines():
            print(line)
        return None
    return res.stdout.decode("utf-8")
