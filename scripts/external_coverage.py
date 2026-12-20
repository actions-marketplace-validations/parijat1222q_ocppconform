#!/usr/bin/env python3
"""Re-derive the external-mode coverage table in docs/EXTERNAL-COVERAGE.md.

External mode runs the suite against a charge point that is already connected, so the
suite is a CSMS and nothing more. A case that reads the station's own state - its
transaction table, its display, its monitor table - cannot run there:
``ExternalChargePoint`` raises ``StationInternal``, which is an ``ActionUnavailable``, and
the runner turns that into a skip. A skip is not a failure, so a run against a real station
can be green over cases that never ran.

This script finds those cases the way the runner does: it reads each case body, collects
the ``ctx.cp.<name>`` attributes it touches, and keeps the names ``ExternalChargePoint``
does not define. Those are the reads that make the case skip.

Two of the table's columns are not derivable from the code: the substitute that would
answer the read, and which of the four groups that substitute falls in. They are curated
in the document and carried across by this script, keyed by case id, so a re-derivation
keeps the judgement already made and leaves a blank for a case it has not seen before.

    python3 scripts/external_coverage.py            # print the table
    python3 scripts/external_coverage.py --check    # exit 1 if the document is stale

The count this derivation reports does not yet match the table in the document: it finds
179 cases across the 2.0.1 and 2.1 registries (84 and 95), where the document lists 112 of
475 case bodies. The difference is unresolved - the document may have been derived with a
narrower reading, or from a registry that has since changed - so the script reports rather
than rewrites. Reconcile the two before quoting either number.

Standard library only, on purpose: the script has to run wherever the suite is checked
out, including a machine with nothing installed.
"""

from __future__ import annotations

import argparse
import ast
import inspect
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

DOC = ROOT / "docs" / "EXTERNAL-COVERAGE.md"


def _members(cls) -> set[str]:
    """Every name an instance of cls has: class attributes plus what __init__ sets."""
    names = {name for name in dir(cls) if not name.startswith("__")}
    try:
        source = inspect.getsource(cls.__init__)
    except (OSError, TypeError):  # pragma: no cover - a built-in class
        return names
    for node in ast.walk(ast.parse(_dedent(source))):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == "self" and isinstance(node.ctx, ast.Store):
                names.add(node.attr)
    return names


def _dedent(source: str) -> str:
    lines = source.splitlines()
    if not lines:
        return source
    indent = len(lines[0]) - len(lines[0].lstrip())
    return "\n".join(line[indent:] if line.strip() else line for line in lines)


def _reads(case) -> list[str]:
    """The ctx.cp.<name> attributes one case body touches, in the order it touches them."""
    try:
        source = _dedent(inspect.getsource(case.run))
    except (OSError, TypeError):  # pragma: no cover - a case built in a REPL
        return []
    try:
        tree = ast.parse(source)
    except SyntaxError:  # pragma: no cover - generated source
        return []
    seen: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        owner = node.value
        if not isinstance(owner, ast.Attribute):
            continue
        if owner.attr != "cp" or not isinstance(owner.value, ast.Name) or owner.value.id != "ctx":
            continue
        if node.attr not in seen:
            seen.append(node.attr)
    return seen


def _registry():
    from ocppconform.cases import all_cases
    from ocppconform.cases21 import all_cases21
    from ocppconform.external import ExternalChargePoint

    cases = list(all_cases()) + list(all_cases21())
    return cases, _members(ExternalChargePoint)


def derive() -> list[dict]:
    cases, defined = _registry()
    rows = []
    for case in cases:
        reads = [name for name in _reads(case) if name not in defined]
        if not reads:
            continue
        rows.append(
            {
                "id": case.id,
                "title": case.title,
                "block": case.block,
                "reads": reads,
            }
        )
    return rows


def curated() -> dict[str, tuple[str, str]]:
    """The substitute and group already recorded in the document, by case id."""
    if not DOC.exists():
        return {}
    out: dict[str, tuple[str, str]] = {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| TC_"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 5:
            continue
        case_id, _block, _reads, substitute, group = cells[0], cells[1], cells[2], cells[-2], cells[-1]
        out[case_id] = (substitute, group)
    return out


def table(rows: list[dict], known: dict[str, tuple[str, str]]) -> str:
    lines = ["| Case | Title | Block | Reads | Substitute | Group |", "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        substitute, group = known.get(row["id"], ("", ""))
        reads = ", ".join(f"`{name}`" for name in row["reads"])
        lines.append(
            f"| {row['id']} | {row['title']} | {row['block']} | {reads} | {substitute} | {group} |"
        )
    return "\n".join(lines)


def counts(rows: list[dict], known: dict[str, tuple[str, str]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in rows:
        group = known.get(row["id"], ("", ""))[1] or "?"
        out[group] = out.get(group, 0) + 1
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 when the document does not match the code")
    args = parser.parse_args(argv)

    rows = derive()
    known = curated()
    derived = table(rows, known)
    missing = sorted(set(known) - {row["id"] for row in rows})

    if args.check:
        text = DOC.read_text(encoding="utf-8") if DOC.exists() else ""
        stale = [
            row["id"]
            for row in rows
            if f"| {row['id']} |" not in text
        ]
        if stale or missing:
            print(f"{len(stale)} case(s) skip in external mode and are not in the document: {', '.join(stale[:8])}")
            if missing:
                print(f"{len(missing)} row(s) are in the document and no longer skip: {', '.join(missing[:8])}")
            return 1
        print(f"{len(rows)} cases skip in external mode; the document lists them all")
        return 0

    print(f"{len(rows)} cases of the registry skip in external mode")
    print(f"groups: {counts(rows, known)}")
    if missing:
        print(f"document rows that no longer skip: {', '.join(missing)}")
    print()
    print(derived)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
