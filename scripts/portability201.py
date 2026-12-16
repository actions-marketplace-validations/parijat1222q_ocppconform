#!/usr/bin/env python3
"""Work out, case by case, whether an Edition 4 charging-station test case can be
run against OCPP 2.0.1 or needs the 2.1 message surface.

Input is never committed: the two JSON-schema directories and the two Part 6
PDFs are the Alliance's documents. What this writes is a small JSON record of
ids, actions and verdicts, which is committed.

    scripts/portability201.py \
        --schemas-201 /tmp/s201/OCPP-2.0.1_part3_JSON_schemas \
        --schemas-21  /tmp/s21/OCPP-2.1_part3_JSON_schemas \
        --doc-201 /tmp/part6_201_ed4.txt \
        --doc-21  /tmp/part6_21.txt \
        --inventory src/ocppconform/part6_inventory.json \
        --out src/ocppconform/portability201.json

A case is portable when every action its Edition 4 block names exists in the
2.0.1 schema set. Otherwise it is 2.1-only and the verdict names the actions
that are missing from 2.0.1. Cases that name a 2.1-only field only inside a
"must be omitted" clause stay portable, with a note: under 2.0.1 the field does
not exist, so the requirement holds without any work.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re

from pathlib import Path

CASE_HEADER = re.compile(r"^(TC_[A-Z]_\d+_CS):\s*(.+)$", re.M)
BLOCK_END = re.compile(
    r"^(Memory states|Reusable states|Test Cases Charging Station Management System|"
    r"OCPP 2\.1 Edition|OCPP 2\.0\.1 Edition|Annex|Appendix)",
    re.M,
)


def camel_split(name: str) -> str:
    out = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", out)


def schema_universe(root: str):
    """Return (actions, property names per action)."""
    actions, props = set(), {}
    for path in glob.glob(os.path.join(root, "**", "*.json"), recursive=True):
        match = re.match(r"([A-Za-z0-9]+?)(Request|Response)\.json$", os.path.basename(path))
        if not match:
            continue
        action = match.group(1)
        actions.add(action)
        try:
            with open(path, encoding="utf-8") as handle:
                schema = json.load(handle)
        except (OSError, ValueError):
            continue
        found = set()

        def walk(node):
            if isinstance(node, dict):
                block = node.get("properties")
                if isinstance(block, dict):
                    found.update(block)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(schema)
        props.setdefault(action, set()).update(found)
    return actions, props


def case_blocks(path: str) -> dict[str, str]:
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    headers = list(CASE_HEADER.finditer(text))
    blocks = {}
    for index, match in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(text)
        body = text[match.start():end]
        stop = BLOCK_END.search(body, match.end() - match.start())
        if stop:
            body = body[: stop.start()]
        blocks[match.group(1)] = body
    return blocks


def action_patterns(actions):
    patterns = {}
    for action in sorted(actions):
        forms = {
            action,
            camel_split(action),
            action + "Request",
            action + "Response",
            action + ".req",
            action + ".conf",
        }
        patterns[action] = re.compile("|".join(r"\b" + re.escape(f) + r"\b" for f in forms))
    return patterns


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--schemas-201", required=True)
    parser.add_argument("--schemas-21", required=True)
    parser.add_argument("--doc-201", required=True)
    parser.add_argument("--doc-21", required=True)
    parser.add_argument("--inventory", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    actions_201, props_201 = schema_universe(args.schemas_201)
    actions_21, props_21 = schema_universe(args.schemas_21)
    only_21 = actions_21 - actions_201

    blocks_201 = case_blocks(args.doc_201)
    blocks_21 = case_blocks(args.doc_21)
    with open(args.inventory, encoding="utf-8") as handle:
        inventory = json.load(handle)
    known = {entry["id"] for entry in inventory}

    missing = sorted(set(blocks_201) - known)
    patterns = action_patterns(actions_21)

    records = []
    for case_id in missing:
        body = blocks_201[case_id]
        actions = [action for action in sorted(actions_21) if patterns[action].search(body)]
        foreign = [action for action in actions if action not in actions_201]
        notes = []
        if case_id not in blocks_21:
            notes.append("not_in_2_1_document")
        extra_fields = set()
        for action in actions:
            if action not in actions_201:
                continue
            extra_fields |= props_21.get(action, set()) - props_201.get(action, set())
        used_fields = sorted(
            field
            for field in extra_fields
            if len(field) >= 8
            and re.search(r"[a-z][A-Z]", field)
            and re.search(r"(?<![A-Za-z0-9])" + re.escape(field) + r"(?![A-Za-z0-9])", body)
        )
        if used_fields:
            notes.append("mentions_2_1_field:" + ",".join(used_fields))
        if foreign:
            verdict = "2.1-only"
            reason = "action not in 2.0.1: " + ", ".join(foreign)
        elif actions:
            verdict = "portable"
            reason = "every action exists in 2.0.1"
        else:
            verdict = "undetermined"
            reason = "no action named in the block"
        records.append(
            {
                "id": case_id,
                "block": case_id.split("_")[1],
                "verdict": verdict,
                "actions": actions,
                "reason": reason,
                "notes": notes,
            }
        )

    summary = {
        "total": len(records),
        "portable": sum(1 for record in records if record["verdict"] == "portable"),
        "2_1_only": sum(1 for record in records if record["verdict"] == "2.1-only"),
        "undetermined": sum(1 for record in records if record["verdict"] == "undetermined"),
        "with_2_1_field_note": sum(
            1 for record in records if any(note.startswith("mentions_2_1_field:") for note in record["notes"])
        ),
    }
    payload = {
        "method": {
            "question": "can an Edition 4 charging-station case run against OCPP 2.0.1",
            "surface_201": {
                "actions": len(actions_201),
                "property_names": len(set().union(*props_201.values())) if props_201 else 0,
                "source": "OCPP 2.0.1 Edition 4 part 3 JSON schemas",
            },
            "surface_21": {
                "actions": len(actions_21),
                "actions_not_in_201": len(only_21),
                "property_names": len(set().union(*props_21.values())) if props_21 else 0,
                "source": "OCPP 2.1 Edition 2 part 3 JSON schemas",
            },
            "rule": (
                "the case block in the Edition 4 charging-station document is searched for every "
                "2.1 action name in camel case, spaced form and Request/Response form; a case whose "
                "actions all exist in 2.0.1 is portable, a case naming an action that 2.0.1 does not "
                "define is 2.1-only"
            ),
        },
        "summary": summary,
        "edition4_ids": sorted(blocks_201),
        "cases": records,
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, sort_keys=False)
        handle.write("\n")
    if args.md_out:
        lines = [
            "# Can the Edition 4 charging-station cases run against OCPP 2.0.1?",
            "",
            "Generated by `scripts/portability201.py`; do not edit by hand.",
            "",
            "The Edition 4 Part 6 charging-station document lists "
            f"{len(blocks_201)} cases. Our 2023 inventory accounts for "
            f"{len(blocks_201) - summary['total']} of them. "
            f"The other {summary['total']} are checked here against the 2.0.1 message surface.",
            "",
            "Method: every action name that the 2.1 schemas define is searched for in the case block, in "
            "camel case, spaced form and Request/Response form. A case whose actions all exist in the "
            "2.0.1 schema set is portable: the same actions and fields are available, so it can be run "
            "under 2.0.1. A case that names an action 2.0.1 does not define is 2.1-only.",
            "",
            "| | cases |",
            "| --- | --- |",
            f"| portable to 2.0.1 | {summary['portable']} |",
            f"| 2.1-only | {summary['2_1_only']} |",
            f"| undetermined | {summary['undetermined']} |",
            f"| total | {summary['total']} |",
            "",
            f"Of the portable cases, {summary['with_2_1_field_note']} name a field in their block that only "
            "2.1 defines. They stay portable on the action check, but each needs a look before it is written: "
            "if the case has to send that field, it cannot be a 2.0.1 case.",
            "",
        ]
        for record in records:
            if record["verdict"] != "portable":
                lines.append(f"- `{record['id']}` is 2.1-only: {record['reason']}.")
            elif record["notes"]:
                detail = ", ".join(record["notes"]).replace("mentions_2_1_field:", "names the 2.1-only field ")
                lines.append(f"- `{record['id']}` is portable, but {detail}.")
        lines.append("")
        lines.extend(
            [
                "One table number means two different cases across the editions. Table 25 of the 2023",
                "document is the charge-point case `TC_B_08_CS` (Get Variables - limit to maximum number",
                "of values, requirement B06.FR.05), which this suite implements and counts on the 2023",
                "line. Edition 4 puts a CSMS-side case at that table number instead, `TC_B_08_CSMS`, which",
                "no charge-point implementation can satisfy; it is not in the Edition 4 charge-point list.",
                "So `TC_B_08_CS` has no Edition 4 counterpart, and this record does not claim a reason",
                "for the change beyond what the two documents say.",
                "",
            ]
        )
        lines.append("The per-case record, with the actions found in each block, is in")
        lines.append("`src/ocppconform/portability201.json`.")
        Path(args.md_out).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("wrote", args.md_out)

    print(json.dumps(summary, indent=1))
    for record in records:
        if record["verdict"] != "portable" or record["notes"]:
            print(record["id"], record["verdict"], "|", record["reason"], "|", ",".join(record["notes"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
