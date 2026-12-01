"""The documentation does not offer what the code refuses."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs" / "guide").glob("*.md")),
         *sorted((ROOT / "docs" / "reference").glob("*.md"))]
SAMPLE = ROOT / "lxc_autoscale" / "lxc_autoscale.yaml"


def test_no_page_or_sample_configures_the_removed_rest_backend():
    """config.py refuses `backend: api`; design notes are not configuration."""
    for path in [*PAGES, SAMPLE]:
        blocks = re.findall(r"^```\w*\n(.*?)^```", path.read_text(), re.S | re.M) if path.suffix == ".md" else [path.read_text()]
        for block in blocks:
            assert not re.search(r"backend:\s*api|proxmox_api:", block), path.name


def test_proxmox_versions_agree():
    """Every page that states supported Proxmox VE versions states the README's."""
    want = re.search(r"\*\*Proxmox VE ([\d.x]+ or [\d.x]+)\*\*", (ROOT / "README.md").read_text()).group(1)
    stated = {p.name: m.group(1) for p in PAGES
              if (m := re.search(r"Proxmox VE (\d\.x or \d\.x)", p.read_text()))}
    assert stated and set(stated.values()) == {want}, stated


def test_no_env_file_is_tracked():
    """.gitignore does not cover a file that is already tracked; .env.example is the template."""
    if not (ROOT / ".git").exists() or not shutil.which("git"):
        pytest.skip("not a git checkout")
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert [p for p in out.split() if p.rsplit("/", 1)[-1] == ".env"] == []
