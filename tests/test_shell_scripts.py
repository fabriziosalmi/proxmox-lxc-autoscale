"""Tests for install.sh, uninstall.sh and lxc_autoscale_autoconf.sh.

The scripts are run for real, with bash, as `curl ... | bash` runs them (the
script on standard input). System paths are remapped to a temporary directory
and the commands that act on the host (systemctl, apt, pct, ...) are stubs.
"""

import os
import pty
import re
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "lxc_autoscale"
SCRIPTS = [ROOT / "install.sh", ROOT / "uninstall.sh", PACKAGE / "lxc_autoscale_autoconf.sh"]
PATHS = ("/etc/", "/usr/local/bin", "/var/log", "/var/lib", "/var/backups")

sys.path.insert(0, str(PACKAGE))
from config import load_config  # noqa: E402


def bash_major():
    out = subprocess.run(["bash", "-c", "echo ${BASH_VERSINFO[0]}"], capture_output=True, text=True)
    return int(out.stdout.strip() or 0)


@pytest.fixture
def host(tmp_path):
    """A fake host: (directory standing for /, function that runs a script on it)."""
    fs, stubs, calls = tmp_path / "fs", tmp_path / "bin", tmp_path / "calls.log"
    for d in ("etc/systemd/system", "usr/local/bin", "var/log", "var/lib", "var/backups"):
        (fs / d).mkdir(parents=True)
    stubs.mkdir()

    def stub(name, body):
        p = stubs / name
        p.write_text(f'#!/bin/bash\necho "{name} $*" >> "{calls}"\n{body}\n')
        p.chmod(0o755)

    for name in ("apt", "pip3", "pkill", "tput", "sudo"):
        stub(name, "exit 0")
    stub("systemctl", "exit 0")
    stub("pgrep", "exit 1")
    stub("id", "echo 0")
    stub("free", "printf 'Mem: 8192 0 0\\n'")
    stub("pct", '''case "$1" in
list) printf 'VMID Status Lock Name\\n101 running x\\n102 running y\\n103 stopped z\\n' ;;
config) printf 'cores: 2\\nmemory: 1024\\n' ;;
esac''')
    # Serve the repository's own files instead of the network.
    stub("curl", f'''while [ $# -gt 0 ]; do case "$1" in -o) dest="$2"; shift 2;; http*) url="$1"; shift;; *) shift;; esac; done
src="{ROOT}/${{url#*/proxmox-lxc-autoscale/main/}}"
[ -f "$src" ] || exit 22
cat "$src" > "$dest"''')
    stub("python3", f'case "$*" in *pydantic*) exit 0;; esac\nexec "{sys.executable}" "$@"')

    def script(path):
        text = path.read_text()
        for p in PATHS:
            text = text.replace(p, f"{fs}{p}")
        return text

    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "TERM": "dumb"}

    def run(path):
        return subprocess.run(["bash"], input=script(path), env=env, cwd=tmp_path,
                              capture_output=True, text=True, timeout=60)

    run.fs, run.env, run.script, run.calls = fs, env, script, calls
    run.cwd = tmp_path
    return run


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_script_parses(path):
    out = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


def package_files():
    block = re.search(r"PACKAGE_FILES=\((.*?)\)", (ROOT / "install.sh").read_text(), re.S).group(1)
    return re.findall(r'"([^"]+)"', block)


def test_install_on_a_clean_host(host):
    """/usr/local/bin/lxc_autoscale does not exist before the first install."""
    out = host(ROOT / "install.sh")
    installed = host.fs / "usr/local/bin/lxc_autoscale"
    assert out.returncode == 0, out.stdout[-800:] + out.stderr[-800:]
    assert "Installation process complete" in out.stdout
    for name in package_files():
        assert (installed / name).read_bytes() == (PACKAGE / name).read_bytes()
    assert (host.fs / "etc/systemd/system/lxc_autoscale.service").is_file()
    assert (host.fs / "etc/lxc_autoscale/lxc_autoscale.yaml").is_file()


def test_reinstall_keeps_a_copy_of_the_configuration(host):
    host(ROOT / "install.sh")
    cfg = host.fs / "etc/lxc_autoscale/lxc_autoscale.yaml"
    cfg.write_text("DEFAULT:\n  poll_interval: 42\n")
    out = host(ROOT / "install.sh")
    assert out.returncode == 0
    copies = list(cfg.parent.glob("lxc_autoscale.yaml_backup_*"))
    assert [c.read_text() for c in copies] == ["DEFAULT:\n  poll_interval: 42\n"]


def test_uninstall_removes_the_installation_and_keeps_the_configuration(host):
    host(ROOT / "install.sh")
    cfg = host.fs / "etc/lxc_autoscale/lxc_autoscale.yaml"
    cfg.write_text("DEFAULT:\n  poll_interval: 42\n")
    host.calls.write_text("")  # the installer calls systemctl too
    out = host(ROOT / "uninstall.sh")
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stderr == "", "an error was printed on the way"
    for gone in ("usr/local/bin/lxc_autoscale", "etc/lxc_autoscale",
                 "var/lib/lxc_autoscale", "etc/systemd/system/lxc_autoscale.service"):
        assert not (host.fs / gone).exists(), gone
    saved = [p for p in host.fs.rglob("*.yaml") if p.read_text() == "DEFAULT:\n  poll_interval: 42\n"]
    assert len(saved) == 1, "the backup was removed with the directory it was written to"
    calls = host.calls.read_text()
    assert "systemctl disable --now lxc_autoscale.service" in calls
    assert "systemctl daemon-reload" in calls


def test_uninstall_on_a_host_without_an_installation(host):
    out = host(ROOT / "uninstall.sh")
    assert out.returncode == 0, out.stdout + out.stderr


def test_uninstall_does_not_kill_by_a_pattern_that_matches_other_processes(host):
    """`-f lxc_autoscale` also matches an editor open on the YAML file."""
    host(ROOT / "install.sh")
    host.calls.write_text("")
    host(ROOT / "uninstall.sh")
    for line in host.calls.read_text().splitlines():
        if line.startswith(("pgrep", "pkill")):
            assert "lxc_autoscale.py" in line, line


def run_on_terminal(host, path, answers):
    """Run the script from standard input with a terminal, as `curl | bash` does."""
    master, slave = pty.openpty()

    def as_session_leader():
        os.setsid()
        import fcntl
        import termios
        fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

    proc = subprocess.Popen(["bash"], stdin=subprocess.PIPE, stdout=slave, stderr=slave,
                            env=host.env, cwd=host.cwd, preexec_fn=as_session_leader)
    os.close(slave)
    proc.stdin.write(host.script(path).encode())
    proc.stdin.close()
    seen, pending, end = b"", list(answers), time.time() + 60
    while time.time() < end:
        if select.select([master], [], [], 0.2)[0]:
            try:
                data = os.read(master, 65536)
            except OSError:
                break
            if not data:
                break
            seen += data
        elif proc.poll() is not None:
            break
        elif pending:
            os.write(master, (pending.pop(0) + "\n").encode())
        else:
            os.write(master, b"\n")
    proc.kill()
    proc.wait()
    os.close(master)
    return seen.decode(errors="replace")


needs_bash4 = pytest.mark.skipif(bash_major() < 4, reason="the script uses mapfile (bash 4)")


@needs_bash4
@pytest.mark.parametrize("ignored", ["", "102"], ids=["no container ignored", "one ignored"])
def test_autoconf_asks_on_the_terminal_and_writes_a_valid_configuration(host, ignored):
    cfg = host.fs / "etc/lxc_autoscale/lxc_autoscale.yaml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("DEFAULT:\n  poll_interval: 42\n")
    per_container = 6
    tiers = 2 if not ignored else 1
    answers = [ignored] + [""] * (17 + per_container * tiers) + ["yes"]
    seen = run_on_terminal(host, PACKAGE / "lxc_autoscale_autoconf.sh", answers)
    assert "configuration process completed" in seen, seen[-1500:]
    data = yaml.safe_load(cfg.read_text())
    assert data["DEFAULT"]["ignore_lxc"] == ([int(ignored)] if ignored else [])
    assert ("TIER_102" in data) is (not ignored)
    config = load_config(str(cfg))
    assert config.defaults.poll_interval == 600
    copies = list(cfg.parent.glob("lxc_autoscale.yaml_backup_*"))
    assert [c.read_text() for c in copies] == ["DEFAULT:\n  poll_interval: 42\n"]
    assert "sudo" not in host.calls.read_text(), "a stock Proxmox VE host has no sudo"


@needs_bash4
def test_autoconf_without_a_terminal_stops_before_writing_anything(host):
    # A new session has no controlling terminal.
    out = subprocess.run(["bash"], input=host.script(PACKAGE / "lxc_autoscale_autoconf.sh"),
                         env=host.env, cwd=host.cwd, capture_output=True, text=True, timeout=60,
                         start_new_session=True)
    assert out.returncode != 0
    assert "terminal" in (out.stdout + out.stderr)
    assert not (host.fs / "etc/lxc_autoscale").exists()
