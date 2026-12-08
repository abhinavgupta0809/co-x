"""Make the six join codes (five members plus admin).

Prints the plain codes once to stdout. Writes only the COX_CODE_HASHES line:
to stdout for you to paste into .env, or to a NEW file at the path given as the first
argument (it refuses if that file exists, so a real .env is never overwritten).
This script never reads or edits .env itself.
"""

import hashlib
import os
import secrets
import sys

KEYS = ["rina", "theo", "ishan", "dalia", "peter", "admin"]


def make() -> tuple[dict[str, str], str]:
    codes = {k: secrets.token_urlsafe(12) for k in KEYS}
    pairs = ",".join(f"{k}:{hashlib.sha256(c.encode()).hexdigest()}" for k, c in codes.items())
    return codes, f"COX_CODE_HASHES={pairs}"


def main(argv: list[str]) -> int:
    if argv and os.path.exists(argv[0]):
        print(f"Refusing to overwrite {argv[0]}: it already exists. No codes were made.\n"
              "Pick a new path, or run with no argument to print the hash line.")
        return 1
    codes, line = make()
    print("Join codes (shown once, save them now):")
    for key, code in codes.items():
        print(f"  {key:6} {code}")
    if argv:
        try:
            with open(argv[0], "x") as f:
                f.write(line + "\n")
        except FileExistsError:  # lost a race with another writer
            print(f"Refusing to overwrite {argv[0]}: it already exists.")
            return 1
        print(f"\nHash line written to {argv[0]}")
    else:
        print("\nPaste this line into your env:\n" + line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
