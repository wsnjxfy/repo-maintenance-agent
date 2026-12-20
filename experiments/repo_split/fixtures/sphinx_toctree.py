"""Public reproduction for Sphinx issue 10673 using an HTML build."""

import re
import subprocess
import sys


def test_toctree_generated_pages(tmp_path):
    source = tmp_path / "source"
    output = tmp_path / "html"
    source.mkdir()
    (source / "conf.py").write_text("html_theme = 'basic'\nlanguage = 'en'\n", encoding="utf-8")
    (source / "index.rst").write_text(
        "Root\n====\n\n.. toctree::\n   :maxdepth: 1\n   :caption: Indices and tables\n\n"
        "   ordinary\n   genindex\n   search\n",
        encoding="utf-8",
    )
    (source / "ordinary.rst").write_text("Ordinary\n========\n\nNormal chapter.\n", encoding="utf-8")

    build = subprocess.run(
        [sys.executable, "-B", "-m", "sphinx", "-N", "-q", "-W", "--keep-going",
         "-b", "html", str(source), str(output)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40,
    )
    assert build.returncode == 0, build.stderr or build.stdout

    root_page = (output / "index.html").read_text(encoding="utf-8")
    toc = re.search(r'<div class="toctree-wrapper compound">(.*?)</div>', root_page, flags=re.S)
    assert toc is not None, "The HTML body should render the toctree"
    for page in ("ordinary", "genindex", "search"):
        assert f'href="{page}.html"' in toc.group(1), f"Missing {page} link in the toctree"
        assert (output / f"{page}.html").is_file(), f"Broken {page} link"
