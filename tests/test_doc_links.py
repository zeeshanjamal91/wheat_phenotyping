"""Offline checks that README.md and docs/*.md use only working relative links."""
import re
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]

INLINE_LINK = re.compile(r"\]\(\s*<?([^)>\s]+)>?[^)]*\)")
REFERENCE_LINK = re.compile(r"^ {0,3}\[[^\]]+\]:\s*<?([^>\s]+)>?", re.MULTILINE)
CODE_FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
EDITOR_URI = re.compile(r"file:/|vscode-(?:resource|webview|file|remote)|vscode://", re.IGNORECASE)
SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)


def find_link_problems(text, doc, root):
    """Return a description of every bad link in the Markdown `text` of file `doc`."""
    problems = [f"editor/file URI: {m.group(0)}" for m in EDITOR_URI.finditer(text)]
    body = CODE_FENCE.sub("", text)
    for target in INLINE_LINK.findall(body) + REFERENCE_LINK.findall(body):
        if target.lower().startswith(("http://", "https://", "mailto:", "#")):
            continue
        if EDITOR_URI.match(target):
            continue  # already reported above
        if SCHEME.match(target) or target.startswith(("/", "\\")):
            problems.append(f"not a relative link: {target}")
            continue
        path = (doc.parent / unquote(target.split("#")[0])).resolve()
        if not path.is_relative_to(root):
            problems.append(f"points outside the repository: {target}")
        elif not path.exists():
            problems.append(f"target does not exist: {target}")
    return problems


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_doc_links_are_relative_and_resolve(doc):
    assert find_link_problems(doc.read_text(encoding="utf-8"), doc, ROOT) == []


@pytest.mark.parametrize("target", [
    "file:///home/user/repo/docs/ok.md",
    "vscode-resource:/home/user/repo/docs/ok.md",
    "https://file%2B.vscode-resource.vscode-cdn.net/home/user/repo/docs/ok.md",
    "/home/user/repo/docs/ok.md",
    "C:/repo/docs/ok.md",
    "missing.md",
    "../../outside.md",
])
def test_checker_flags_bad_links(tmp_path, target):
    doc = tmp_path / "docs" / "report.md"
    doc.parent.mkdir()
    (doc.parent / "ok.md").touch()
    assert find_link_problems(f"[x]({target})", doc, tmp_path)


def test_checker_accepts_good_links(tmp_path):
    doc = tmp_path / "docs" / "report.md"
    doc.parent.mkdir()
    (doc.parent / "ok.md").touch()
    text = "[a](ok.md) [b](ok.md#section) [c](../docs/ok.md) [d](https://example.com) [e](#top)"
    assert find_link_problems(text, doc, tmp_path) == []
