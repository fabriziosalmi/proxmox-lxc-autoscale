"""CITATION.cff names the current release, and the bump moves every file that states it.

GitHub's "Cite this repository" reads CITATION.cff, and a citation that names the
previous release points a reader at code that is not the code they ran.
"""

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("bump_version", ROOT / "scripts" / "bump_version.py")
bump_version = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bump_version)

# What each file's version lines become when 9.8.7 is released on 2031-02-03.
MOVED = {
    "lxc_autoscale/__init__.py": {"__version__": '__version__ = "9.8.7"'},
    "CITATION.cff": {"version:": 'version: "9.8.7"', "date-released:": 'date-released: "2031-02-03"'},
}


def read(name, root=ROOT):
    return (root / name).read_text(encoding="utf-8")


def stated(name, pattern):
    """The one value a file states."""
    found = re.findall(pattern, read(name), re.M)
    assert len(found) == 1, f"{name}: {len(found)} matches of {pattern}"
    return found[0]


def test_the_citation_names_the_current_release_and_its_day():
    version = stated("lxc_autoscale/__init__.py", r'^__version__ = "(.*)"$')
    assert stated("CITATION.cff", r'^version: "(.*)"$') == version, "scripts/bump_version.py moves both"
    day = stated("CHANGELOG.md", rf"^## \[{re.escape(version)}\] - (\d{{4}}-\d{{2}}-\d{{2}})$")
    assert stated("CITATION.cff", r'^date-released: "(.*)"$') == day



@pytest.fixture
def tree(tmp_path):
    for name in MOVED:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(read(name), encoding="utf-8")
    return tmp_path


def test_the_bump_moves_the_release_and_no_other_line(tree, monkeypatch):
    monkeypatch.setattr(bump_version, "ROOT", tree)
    assert bump_version.main(["9.8.7", "2031-02-03"]) == 0
    for name, lines in MOVED.items():
        expected = [next((new for start, new in lines.items() if line.startswith(start)), line)
                    for line in read(name).splitlines()]
        assert read(name, tree).splitlines() == expected, name


def test_the_bump_writes_nothing_when_a_line_is_missing(tree):
    broken = read("CITATION.cff").replace("date-released:", "released:")
    (tree / "CITATION.cff").write_text(broken, encoding="utf-8")
    with pytest.raises(ValueError):
        bump_version.bump(tree, "9.8.7", "2031-02-03")
    assert {n: read(n, tree) for n in MOVED} == {**{n: read(n) for n in MOVED}, "CITATION.cff": broken}


@pytest.mark.parametrize("arguments", [[], ["v9.8.7"], ["9.8.7", "tomorrow"]])
def test_the_bump_refuses_what_is_not_a_version_or_a_day(tree, monkeypatch, arguments):
    monkeypatch.setattr(bump_version, "ROOT", tree)
    assert bump_version.main(arguments) != 0
    assert {n: read(n, tree) for n in MOVED} == {n: read(n) for n in MOVED}
