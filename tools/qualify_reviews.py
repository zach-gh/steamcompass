"""Only the eight A requests authorized 2026-12-01; no app activation or credentials."""

import json
import time
from pathlib import Path
from urllib.parse import urlencode

from steamcompass.engine_models import bounded_json
from steamcompass.records import integer
from tools.qualification_io import QualificationStop, deadline, open_response, save, spacing, utc

ENDPOINT = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
OUTPUT = Path("docs/phase-2b-qualification/reviews.json")
BASE = dict(
    languages=["all"],
    review_type=0,
    purchase_type=0,
    num_per_page=1,
    filter_offtopic_activity=True,
    filter=0,
    display_language="english",
)
CASES = [(appid, {}) for appid in (620, 440, 570, 730)] + [
    (620, {"languages": ["english"]}),
    (620, {"purchase_type": 1}),
    (620, {"filter_offtopic_activity": False}),
    (620, {"filter": 1}),
]


def aggregate(data):
    try:
        summary = data["response"]["query_summary"]
        counts = {
            key: integer(summary["total_" + key], minimum=0)
            for key in ("positive", "negative", "reviews")
        }
        if counts["positive"] + counts["negative"] != counts["reviews"]:
            raise QualificationStop("denominator mismatch")
        page = integer(summary["num_reviews"], 100, minimum=0)
        code = integer(summary["review_score"], 100, minimum=0)
        description = summary.get("review_score_desc")
        allowed = {
            "Overwhelmingly Positive",
            "Very Positive",
            "Positive",
            "Mostly Positive",
            "Mixed",
            "Mostly Negative",
            "Negative",
            "Very Negative",
            "Overwhelmingly Negative",
            "No user reviews",
        }
        return {
            **counts,
            "page_count": page,
            "rating_code": code,
            "rating_description": description if description in allowed else "unrecognized",
            "denominator_reconciles": True,
            "page_count_is_denominator": page == counts["reviews"],
        }
    except (KeyError, TypeError, ValueError):
        raise QualificationStop("unexpected aggregate contract") from None


def main():
    if OUTPUT.exists():
        raise SystemExit("Existing A ledger: do not repeat or reset the eight-request budget")
    report = {
        "authorization": "maintainer A+B, 2026-12-01; no C/D",
        "requests": [],
        "endpoint": ENDPOINT,
        "limit": 8,
        "status": "running",
    }
    save(OUTPUT, report)
    last = None
    for appid, change in CASES:
        spacing(last)
        scope = {"appid": appid, **BASE, **change}
        row = {"scope": scope, "attempt_started": utc(), "state": "dispatch_intent"}
        report["requests"].append(row)
        save(OUTPUT, report)
        last = time.monotonic()
        try:
            with (
                deadline(10),
                open_response(
                    ENDPOINT
                    + "?"
                    + urlencode({"input_json": json.dumps(scope, separators=(",", ":"))}),
                    10,
                ) as response,
            ):
                if response.status != 200 or response.geturl().split("?")[0] != ENDPOINT:
                    raise QualificationStop("unexpected status or destination")
                if (
                    response.headers.get("Content-Encoding", "identity") != "identity"
                    or response.headers.get_content_type() != "application/json"
                ):
                    raise QualificationStop("unexpected response encoding/type")
                body = response.read(1024**2 + 1)
                if len(body) > 1024**2:
                    raise QualificationStop("response byte limit exceeded")
                row.update(
                    status=200,
                    response_bytes=len(body),
                    summary=aggregate(bounded_json(body)),
                    cache_headers={
                        k: response.headers[k][:256]
                        for k in (
                            "Cache-Control",
                            "Age",
                            "Expires",
                            "ETag",
                            "Last-Modified",
                            "Date",
                            "Vary",
                        )
                        if k in response.headers
                    },
                )
                del body
            row.update(state="complete", elapsed_seconds=round(time.monotonic() - last, 3))
        except Exception as exc:
            row.update(
                state="stopped",
                reason=str(exc)
                if isinstance(exc, QualificationStop)
                else "transport or validation failure",
            )
            report["status"] = "stopped"
            save(OUTPUT, report)
            print(
                "A stopped safely after",
                len(report["requests"]),
                "request(s):",
                row["reason"],
                flush=True,
            )
            return
        save(OUTPUT, report)
        print("A aggregate request", len(report["requests"]), "complete", flush=True)
    report["status"] = "complete"
    save(OUTPUT, report)


if __name__ == "__main__":
    import sys

    if sys.argv[1:] != ["--authorized-a-b-2026-12-01"]:
        raise SystemExit("Explicit bounded A+B qualification authorization argument required")
    main()
    if json.loads(OUTPUT.read_text())["status"] != "complete":
        raise SystemExit(2)
