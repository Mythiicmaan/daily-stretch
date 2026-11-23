"""Static checks on the PowerShell service scripts: they must leave the other apps alone.

The scripts need admin rights and a real Windows service account, so they can't run in tests.
These checks catch the dangerous mistakes instead.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = sorted((Path(__file__).resolve().parents[1] / "scripts").glob("*.ps1"))
NAMES = {p.name for p in SCRIPTS}


def code_lines(path: Path) -> list[str]:
    """Lines that run (comments and help blocks dropped)."""
    text = re.sub(r"<#.*?#>", "", path.read_text(encoding="utf-8"), flags=re.S)
    return [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def test_all_scripts_present():
    assert {
        "common.ps1",
        "install.ps1",
        "uninstall.ps1",
        "restart.ps1",
        "restore.ps1",
        "check_service.ps1",
    } <= NAMES


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_ascii_only(path):
    # Windows PowerShell 5.1 reads a BOM-less file as ANSI, so keep the scripts plain ASCII.
    path.read_bytes().decode("ascii")


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_never_touches_other_apps(path):
    code = "\n".join(code_lines(path)).lower()
    forbidden = {
        "serve reset": "tailscale serve reset wipes the other apps' 443 and 8443",
        "tailscale reset": "never reset Tailscale",
        "/reset": "icacls /reset would wipe the shared Python folder's permissions",
        "/inheritance": "never change inheritance",
        "/setowner": "never change owners",
        "powercfg": "power settings belong to the budget app",
        "-m budget": "only this app's processes",
        "-m netwatch": "only this app's processes",
        "budgetsvc": "only this app's account",
        "netwatchsvc": "only this app's account",
        "stop-process -name": "never stop processes by name (all of python)",
        "get-process python": "find processes by command line, not by name",
        "pip install": "never pip install (the venv is set up by hand)",
    }
    for needle, why in forbidden.items():
        assert needle not in code, f"{path.name}: {why}"


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_icacls_only_for_this_account(path):
    for line in code_lines(path):
        if "icacls" in line.lower():
            assert "$ServiceUser" in line or "${ServiceUser}" in line, line
            assert "/grant" in line or "/remove:g" in line, line


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_tailscale_serve_only_on_our_port(path):
    for line in code_lines(path):
        if re.search(r"&\s*\$ts\s+serve\b", line, flags=re.I) and "status" not in line:
            assert '"--https=$TailscalePort"' in line, line


def test_processes_filtered_by_command_line():
    common = (SCRIPTS[0].parent / "common.ps1").read_text(encoding="utf-8")
    assert "$_.CommandLine -like '*-m stretch*'" in common
    for path in SCRIPTS:
        for line in code_lines(path):
            if "stop-process" in line.lower():
                assert "ProcessId" in line, f"{path.name}: {line}"


def test_ports_and_names():
    install = (SCRIPTS[0].parent / "install.ps1").read_text(encoding="utf-8")
    assert "[int]$Port = 8767" in install and "[int]$TailscalePort = 10000" in install
    assert "[string]$ServiceUser = 'stretchsvc'" in install
    assert "[string]$TaskName = 'Daily Stretch'" in install
    common = (SCRIPTS[0].parent / "common.ps1").read_text(encoding="utf-8")
    assert "$ProtectedServePorts = @(443, 8443)" in common
    assert "$SisterPorts = @(8765, 8766)" in common


def test_batch_logon_right_is_appended_and_checked():
    common = (SCRIPTS[0].parent / "common.ps1").read_text(encoding="utf-8")
    assert "$entries + $ours" in common, "append to the current entries"
    code = "\n".join(code_lines(SCRIPTS[0].parent / "common.ps1"))
    rights = set(re.findall(r"\bSe[A-Z]\w+(?:Right|Privilege)\b", code))
    assert rights == {"SeBatchLogonRight"}, "the secedit template touches no other right"
    assert "these lost 'Log on as a batch job'" in common, "verify nobody else lost it"
    install = (SCRIPTS[0].parent / "install.ps1").read_text(encoding="utf-8")
    assert install.count("Get-TaskAccountsWithoutBatchRight $TaskName") == 2, "before and after"


@pytest.mark.skipif(os.name != "nt" or not shutil.which("powershell"), reason="Windows only")
def test_batch_right_logic_with_fake_secedit():
    """Runs the real helpers in Windows PowerShell with secedit and Task Scheduler faked."""
    script = Path(__file__).parent / "ps" / "batch_right.ps1"
    r = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0 and "FAIL" not in r.stdout, r.stdout + r.stderr
