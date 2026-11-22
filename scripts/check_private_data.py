"""Pre-commit guard: keep real personal, network, and household data out of the repo.

Fails if any staged file, or the commit message, contains:

- a term from any of the three deny lists, all kept OUTSIDE the repo:
  ``%STRETCH_DATA_DIR%\\denylist.txt`` (default ``C:\\StretchData``),
  ``%NETWATCH_DATA_DIR%\\denylist.txt`` (default ``C:\\NetWatchData``), and
  ``%BUDGET_DATA_DIR%\\denylist.txt`` (default ``C:\\BudgetData``).
  Terms are literal text (regex characters are escaped), case-insensitive,
  matched as whole tokens; whitespace inside a phrase matches any whitespace.
- a real-looking MAC address (anything outside the ``02:00:00`` sample range)
- a private IPv4 host address (10/8, 172.16/12, 192.168/16), a Tailscale
  address (100.64/10, fd7a:115c:a1e0::/48), or any public IPv4/IPv6 address
- a Tailscale (``*.ts.net``) or ISP DNS name (see ``ISP_DOMAINS``)
- a spreadsheet, database, capture, image, archive, or any binary file

The ONLY binaries allowed are licensed exercise images under ``static/exercises/``
that are listed, with their SHA-256, in ``scripts/image_allowlist.txt``. Changing
an image changes its hash, so it has to be re-approved (and re-credited).

Allowed on purpose: the range definitions themselves (10.0.0.0/8,
172.16.0.0/12, 192.168.0.0/16, 100.64.0.0/10, fd7a:115c:a1e0::/48, fe80::/10),
127.0.0.1, and the sample range 192.0.2.0/24 with its addresses. Other
non-routable addresses (loopback, link-local, multicast groups, documentation)
are not identifying and are allowed.

Usage (wired up in .pre-commit-config.yaml):
    python scripts/check_private_data.py FILE [FILE ...]
    python scripts/check_private_data.py --commit-msg .git/COMMIT_EDITMSG
    python scripts/check_private_data.py --all          # every tracked file

If a deny list is missing, the check FAILS, except in CI (``CI`` env var set),
where no private data exists to compare against. The pattern checks always run.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST_FILE = ROOT / "scripts" / "image_allowlist.txt"
IMAGE_DIR = "static/exercises/"
IMAGE_SUFFIXES = {".webp", ".png", ".jpg", ".jpeg"}

BLOCKED_SUFFIXES = {
    ".xlsx",
    ".xls",
    ".xlsm",
    ".ods",
    ".csv",
    ".tsv",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".bak",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".heic",
    ".ico",
    ".zip",
    ".7z",
    ".pcap",
    ".pcapng",
    ".cap",
    ".gnmap",
    ".nmap",
    ".pem",
    ".key",
}
BLOCKED_NAMES = {"config.toml", ".env", "manuf", "manuf.txt", "oui.txt"}
DATA_DIRS = (
    ("STRETCH_DATA_DIR", r"C:\StretchData"),
    ("NETWATCH_DATA_DIR", r"C:\NetWatchData"),
    ("BUDGET_DATA_DIR", r"C:\BudgetData"),
)

# ---------------------------------------------------------------- patterns

SAMPLE_MAC_PREFIX = "020000"
_MAC = re.compile(
    r"(?<![0-9A-Fa-f:\-.])"
    r"(?:[0-9A-Fa-f]{2}([:\-])(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}"  # xx:xx:xx:xx:xx:xx
    r"|[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4})"  # xxxx.xxxx.xxxx
    r"(?![0-9A-Fa-f:\-]|\.[0-9A-Fa-f])"
)
_IPV4 = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(/\d{1,2})?(?![\d.]*\d)")
_IPV6_CANDIDATE = re.compile(
    r"(?<![0-9A-Za-z:])([0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7})(?![0-9A-Za-z:])(/\d{1,3})?"
)
# ISP reverse-DNS suffixes. Some brand names are split in two so this file doesn't trip
# the deny lists it enforces (they're on them, so they're blocked everywhere else).
ISP_DOMAINS = [
    "com" "cast.net",
    "com" "castbusiness.net",
    "xfin" "ity.com",
    "verizon.net",
    "att.net",
    "sbcglobal.net",
    "charter.com",
    "spectrum.net",
    "rr.com",
    "cox.net",
    "frontiernet.net",
]  # fmt: skip
_HOSTNAMES = re.compile(
    r"[A-Za-z0-9-]+\.(?:[A-Za-z0-9-]+\.)*(?:"
    + "|".join(re.escape(d) for d in ["ts.net", *ISP_DOMAINS])
    + r")\b",
    re.IGNORECASE,
)

ALLOWED_V4_DEFINITIONS = {"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10"}
ALLOWED_V6_DEFINITIONS = {"fd7a:115c:a1e0::/48", "fe80::/10", "2001:db8::/32"}
SAMPLE_V4 = ipaddress.IPv4Network("192.0.2.0/24")
BLOCKED_V4 = [
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
    ipaddress.IPv4Network("100.64.0.0/10"),
]
DOC_V6 = ipaddress.IPv6Network("2001:db8::/32")


def mac_problems(text: str) -> list[str]:
    out = []
    for m in _MAC.finditer(text):
        digits = re.sub(r"[^0-9A-Fa-f]", "", m.group(0)).lower()
        if not digits.startswith(SAMPLE_MAC_PREFIX):
            out.append(f"real-looking MAC address ({mask(m.group(0))})")
    return out


def ipv4_problems(text: str) -> list[str]:
    out = []
    for m in _IPV4.finditer(text):
        addr_s, prefix = m.group(1), m.group(2) or ""
        try:
            addr = ipaddress.IPv4Address(addr_s)
        except ValueError:
            continue  # e.g. 999.1.1.1, a version string
        if f"{addr_s}{prefix}" in ALLOWED_V4_DEFINITIONS:
            continue
        if addr in SAMPLE_V4 or addr_s == "127.0.0.1" or addr.is_multicast:
            continue
        if any(addr in net for net in BLOCKED_V4):
            out.append(f"private or Tailscale IPv4 address ({mask(addr_s)})")
        elif addr.is_global:
            out.append(f"public IPv4 address ({mask(addr_s)})")
    return out


def ipv6_problems(text: str) -> list[str]:
    out = []
    for m in _IPV6_CANDIDATE.finditer(text):
        addr_s, prefix = m.group(1), m.group(2) or ""
        if addr_s.count(":") < 2:
            continue
        try:
            addr = ipaddress.IPv6Address(addr_s)
        except ValueError:
            continue
        if f"{addr_s.lower()}{prefix}" in ALLOWED_V6_DEFINITIONS:
            continue
        if addr.is_loopback or addr.is_unspecified or addr.is_multicast or addr in DOC_V6:
            continue
        out.append(f"IPv6 address ({mask(addr_s)})")
    return out


def hostname_problems(text: str) -> list[str]:
    return [f"Tailscale or ISP host name ({mask(m.group(0))})" for m in _HOSTNAMES.finditer(text)]


def pattern_problems(text: str) -> list[str]:
    return mac_problems(text) + ipv4_problems(text) + ipv6_problems(text) + hostname_problems(text)


# ---------------------------------------------------------------- deny lists


def default_denylists() -> list[Path]:
    return [Path(os.environ.get(var, default)) / "denylist.txt" for var, default in DATA_DIRS]


def load_denylist(path: Path) -> list[str]:
    terms = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            terms.append(line)
    return terms


def compile_terms(terms: list[str]) -> list[tuple[str, re.Pattern[str]]]:
    """Literal, whole-token, case-insensitive patterns. Inner whitespace matches any whitespace."""
    out = []
    for term in terms:
        body = r"\s+".join(re.escape(p) for p in term.split())
        # Look-arounds instead of \b so terms that start or end with a symbol still match.
        out.append((term, re.compile(rf"(?<![\w]){body}(?![\w])", re.IGNORECASE)))
    return out


def denylist_problems(text: str, patterns) -> list[str]:
    return [f"deny-listed term ({mask(term)})" for term, pat in patterns if pat.search(text)]


# ---------------------------------------------------------------- image allow-list


def load_image_allowlist(path: Path = ALLOWLIST_FILE) -> dict[str, str]:
    """``{repo-relative posix path: sha256}`` from lines of ``<sha256>  <path>``."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        digest, _, rel = line.partition("  ")
        out[rel.strip()] = digest.strip().lower()
    return out


def rel_posix(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def allowed_image(path: Path, data: bytes, allowlist: dict[str, str]) -> bool:
    rel = rel_posix(path)
    if not rel.startswith(IMAGE_DIR) or path.suffix.lower() not in IMAGE_SUFFIXES:
        return False
    expected = allowlist.get(rel)
    return expected is not None and hashlib.sha256(data).hexdigest() == expected


# ---------------------------------------------------------------- files


def is_binary(data: bytes) -> bool:
    return b"\x00" in data[:8192]


def check_text(text: str, patterns) -> list[str]:
    return denylist_problems(text, patterns) + pattern_problems(text)


def check_file(path: Path, patterns, allowlist: dict[str, str] | None = None) -> list[str]:
    allowlist = load_image_allowlist() if allowlist is None else allowlist
    name = path.name.lower()
    try:
        data = path.read_bytes()
    except OSError as exc:  # deleted/renamed files
        return [f"{path}: could not read ({exc})"] if path.exists() else []
    if allowed_image(path, data, allowlist):
        return []
    if name in BLOCKED_NAMES or path.suffix.lower() in BLOCKED_SUFFIXES:
        hint = ""
        if rel_posix(path).startswith(IMAGE_DIR):
            hint = " (list exercise images with their hash in scripts/image_allowlist.txt)"
        return [f"{path}: file type is not allowed in this repo{hint}"]
    if is_binary(data):
        return [f"{path}: binary files are not allowed in this repo"]
    text = data.decode("utf-8", errors="replace")
    return [f"{path}: contains a {p}" for p in check_text(text, patterns)]


def mask(term: str) -> str:
    """Never echo a full private value into logs; show a hint only."""
    if len(term) <= 2:
        return "*" * len(term)
    return term[0] + "*" * (len(term) - 2) + term[-1]


def tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode("utf-8")
    return [str(ROOT / p) for p in out.split("\0") if p]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*")
    parser.add_argument("--commit-msg", dest="commit_msg")
    parser.add_argument("--all", action="store_true", help="check every tracked file")
    parser.add_argument(
        "--denylist", action="append", help="deny list path (repeatable; overrides the defaults)"
    )
    args = parser.parse_args(argv)

    deny_paths = [Path(p) for p in args.denylist] if args.denylist else default_denylists()
    terms: list[str] = []
    for path in deny_paths:
        if path.exists():
            terms.extend(load_denylist(path))
        elif not os.environ.get("CI"):
            print(f"check_private_data: deny list not found at {path}. Refusing to continue.")
            return 1
    patterns = compile_terms(terms)
    allowlist = load_image_allowlist()

    problems: list[str] = []
    if args.commit_msg:
        text = Path(args.commit_msg).read_text(encoding="utf-8", errors="replace")
        text = "\n".join(ln for ln in text.splitlines() if not ln.startswith("#"))
        problems.extend(f"commit message: contains a {p}" for p in check_text(text, patterns))
    files = list(args.files)
    if args.all:
        files.extend(tracked_files())
    for f in files:
        problems.extend(check_file(Path(f), patterns, allowlist))

    if problems:
        print("Private-data check FAILED:")
        for p in problems:
            print("  - " + p)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
