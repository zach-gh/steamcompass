"""Authored-only question denominator audit; zero provider I/O."""

import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from steamcompass.proton_cache import disposable_area
from steamcompass.restricted_outcomes import build_restricted, projection
from tests.test_proton_normalization import archive
from tools.restricted_fixture import NOW, record

with TemporaryDirectory(prefix="sc-question-audit-") as directory:
    path_root = Path(directory)
    failure = record(0)
    failure["responses"].update(
        installs="no", opens="unknown", startsPlay="unknown", verdict="unknown"
    )
    contradictory = record(0)
    contradictory["responses"]["type"] = "steamPlay"
    records = [{**failure, "notes": "authored negative " + str(i)} for i in range(3)]
    records.append(contradictory)
    filler = record(0)
    filler["app"] = {"steam": {"appId": 3000001}}
    records += [{**filler, "notes": "authored filler " + str(i)} for i in range(996)]
    path, source = archive(path_root, records)
    with disposable_area() as area:
        manifest = build_restricted(path, area, source, now=NOW)
        with sqlite3.connect(":memory:") as c:
            c.row_factory = sqlite3.Row
            c.execute("CREATE TABLE library(profile_id INTEGER,appid INTEGER)")
            c.execute("INSERT INTO library VALUES(1,3000000)")
            c.execute(
                "ATTACH DATABASE ? AS report_cache",
                (str(area.path / "licensed-cache/reports.sqlite3"),),
            )
            host = {
                "kind": "linux-desktop",
                "spec": {
                    "os": "linux",
                    "gpu": "amd",
                    "execution": "proton",
                    "variant": "official",
                    "proton_version": "",
                },
            }
            result = projection(c, 1, host, NOW)[3000000]
            question = result["questions"]["install"]
            output = {
                "data": "authored synthetic only",
                "actual_acquisitions": 0,
                "source_records": 1000,
                "structural_conflicts": manifest["structural"]["counts"]["conflicting"],
                "literal_install_answers": question["answers"],
                "qualified_install_occurrences": question["qualified"],
                "qualified_install_canonical": question["canonical_qualified"],
                "reported_install_classification": question["state"],
                "qualified_install_yes_occurrences": 0,
                "qualified_install_no_occurrences": 3,
                "expected_classification_from_qualified_population": "unfavorable",
                "configured_positive_contributions": result["favorable"],
                "overall_contradiction_count": result["conflicts"],
            }
        area_path = area.path
    output["qualification_area_removed"] = not area_path.exists()
output["authored_source_area_removed"] = not path_root.exists()
print(json.dumps(output, indent=2))
