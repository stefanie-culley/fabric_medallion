"""Convert the '# %%' notebook templates to .ipynb files for Fabric import.

Run from the repo root after changing a template:
    python scripts/convert_templates_to_notebooks.py
The .py files are the source; never edit the .ipynb files by hand.
"""
import json
import re
import sys
from pathlib import Path


def convert(py_path: Path) -> Path:
    text = py_path.read_text(encoding="utf-8")
    blocks = re.split(r"^# %%(.*)$", text, flags=re.M)
    header, rest = blocks[0], blocks[1:]
    cells = []

    header_lines = [re.sub(r"^# ?", "", l) for l in header.strip().splitlines()]
    if header_lines:
        cells.append({"cell_type": "markdown", "metadata": {},
                      "source": "  \n".join(header_lines).splitlines(keepends=True)})

    for title, body in zip(rest[0::2], rest[1::2]):
        title = title.strip()
        is_parameters = title.startswith("[parameters]")
        if is_parameters:
            title = title[len("[parameters]"):].strip(" -")
        body = body.strip("\n")
        if not body:
            continue
        # %run and %%magic must be the first line of a cell, so the title goes in a markdown cell instead.
        if body.lstrip().startswith("%"):
            if title:
                cells.append({"cell_type": "markdown", "metadata": {}, "source": [title]})
            source = body
        else:
            source = (f"# {title}\n" if title else "") + body
        cell = {"cell_type": "code", "execution_count": None, "outputs": [],
                "metadata": {"tags": ["parameters"]} if is_parameters else {},
                "source": source.splitlines(keepends=True)}
        cells.append(cell)

    notebook = {
        "cells": cells,
        "metadata": {
            "kernelspec": {"name": "synapse_pyspark", "display_name": "Synapse PySpark", "language": "Python"},
            "language_info": {"name": "python"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    out = py_path.with_suffix(".ipynb")
    out.write_text(json.dumps(notebook, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return out


paths = [Path(a) for a in sys.argv[1:]] or sorted(Path("templates/notebooks").glob("*.py"))
for path in paths:
    out = convert(path)
    cells = json.loads(out.read_text(encoding="utf-8"))["cells"]
    print(out.name, len(cells), "cells")
