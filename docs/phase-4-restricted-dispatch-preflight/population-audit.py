"""Authored-only readback counterexample; no request transport or reservation is invoked."""

import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from steamcompass.proton_cache import disposable_area
from steamcompass.restricted_outcomes import build_restricted, coverage_report, validate
from tests.test_proton_normalization import archive
from tools.restricted_fixture import NOW, record

result = {
    "approved_commit_url": "https://github.com/zach-gh/steamcompass/commit/528ae100e0657adf2b82edaebc9ac5de2777858f",
    "actual_acquisitions": 0,
    "request_count": 0,
    "retries": 0,
    "real_reservation_created": False,
    "data": "authored synthetic only",
}
with TemporaryDirectory(prefix="sc-approved-audit-") as directory:
    root = Path(directory)
    positive, legacy = record(0), record(8)
    records = [{**positive, "notes": "authored positive " + str(i)} for i in range(3)]
    records += [{**legacy, "notes": "authored legacy " + str(i)} for i in range(3)]
    path, source = archive(root, records)
    with disposable_area() as area:
        area_path = area.path
        manifest = build_restricted(path, area, source, now=NOW)
        cache = area.path / "licensed-cache/reports.sqlite3"
        with sqlite3.connect(cache) as c:
            validate(c, manifest, full=True)
            before = c.execute("SELECT sum(n),sum(d) FROM observations").fetchone()
            result["original_validation_passed"] = True
            result["original_source_recognized"] = manifest["structural"]["counts"][
                "partial_fields"
            ]
            result["original_derivative_occurrences_canonical"] = list(before)
            result["generation_occurrence_counts"] = manifest["structural"]["supported_generations"]
            result["coverage_report_dimensions"] = sorted(manifest["coverage"])
            result["generation_report_dimensions"] = [
                key for key in manifest["coverage"] if "generation" in key
            ]
            result["generation_canonical_counts_in_report"] = bool(
                result["generation_report_dimensions"]
            )
            # Simulate one recognized occurrence/canonical content being omitted by
            # a derivative writer while retaining the independently counted source.
            c.execute("UPDATE observations SET n=n-1,d=d-1 WHERE generation='questionnaire_2022'")
            manifest["coverage"] = coverage_report(c, NOW)
            c.execute("UPDATE manifest SET value=?", (json.dumps(manifest),))
            c.commit()
            after = c.execute("SELECT sum(n),sum(d) FROM observations").fetchone()
            rejected = False
            try:
                validate(c, manifest, full=True)
            except ValueError:
                rejected = True
            result["after_omission_derivative_occurrences_canonical"] = list(after)
            result["source_recognized_count_after_omission"] = manifest["structural"]["counts"][
                "partial_fields"
            ]
            result["source_eligible_canonical_after_omission"] = manifest["structural"][
                "distinct_eligible_canonical"
            ]
            result["full_validation_rejected_population_omission"] = rejected
            result["integrity_after_omission"] = c.execute("PRAGMA integrity_check").fetchone()[0]
    result["qualification_area_removed"] = not area_path.exists()
result["authored_source_area_removed"] = not root.exists()
result["disposition"] = "HOLD_BEFORE_DISPATCH" if not rejected else "counterexample_not_reproduced"
print(json.dumps(result, indent=2))
