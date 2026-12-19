import sys


def get_vrn(flg):
    if flg == "-v":

        print("version 6.8.0.0 h&k enterprisez 12/17/2026")
        print
        print("recentchanges aka Developer buddy")
        print
        return 0

    elif flg in ("--help", "-h", "help"):
        print("version 6.8.0.0")
        print()
        print("recentchanges aka Developer buddy")
        print()
        print("Modes available")
        print()
        print()
        print("\t\t\toutput /tmp")
        print()
        print("recentchanges\t\tsearch for files 5 minutes or newer")
        print("recentchanges s\t\twhere s is time in seconds")
        print()
        print()
        print("Modes")
        print()
        print("Search\t\t\toutput /Downloads")
        print()
        print("recentchanges search\tsearch for files 5 minutes or newer")
        print("recentchanges search s\twhere s is time in seconds")
        print()
        print("Search for files newer than a file or directory")
        print()
        print("recentchanges search /home/guest/myfile.txt\t\t\t\tsearch for files newer than myfile")
        print("recentchanges search myfile.txt")
        print("recentchanges search /home/guest/My\\ Directory\\ two/with\\ spaces/\t... newer than directory")
        print()
        print()
        print("SRC")
        print()
        print("recentchanges SRC \tTarget a root directory. Useful if you compiled an application.\n")
        print()
        print("recentchanges SRC, recentchanges 60 SRC or recentchanges SRC 180")
        print()
        print()
        print(
            "This feature will package a recently compiled application with a customized name into an .xzm\n"
            "It allows to focus on one directory and exclude even files that made it past the filter.\n"
            "This was the main intent of the concept of recentchanges and everything is fully automatic"
        )
        print()
        print("The fact that a large amount of files went")
        print("to one directory allows this to be possible.")
        print()
        print("Query")
        print()
        print("Find out information about files from searches.")
        print()
        print("Inverse the search")
        print()
        print("rnt \t\t\tsearch for filtered rather than unfiltered files\t\t\t output /tmp")
        print("rnt search \t\tsearch for filtered rather than unfiltered files\t\t\t output /Downloads")
        print("rnt search myfile.txt\tsearch for unfiltered rather than filtered files\t\t\t . ")
        print()
        print()
        print("If having problems with keys.")
        print("1. Try to delete the all .gpg to make new ones. 2. Failing that do the same as 1 but change email in config.toml to make a new keypair")
        print()
        print()
        print(
            "If having problem with gpg key\n"
            "delete the keys for user\n"
            "gpg --list-keys . grab the key fingerprint for the email in config.toml.\n"
            "as user gpg --delete-secret-keys <fingerprint>\n"
            "gpg --delete-keys <fingerprint>"
        )
        print()
        print("failing that use recentchanges reset to delete the key")
        return 0
    return 1


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(get_vrn(sys.argv[1]))
