"""Validate a pytest JUnit report for a required CI job.

Usage: assert_no_skips.py REPORT --min-tests N

The job fails when the report is missing or malformed, fewer than N tests ran,
or any test was skipped. N is set per job and must be raised deliberately,
after review, when the verified test inventory legitimately grows or shrinks.
"""

import argparse
import sys
import xml.etree.ElementTree as ET  # noqa: S405 (report is produced by pytest in this job)
from pathlib import Path


def check_report(report_path: Path, min_tests: int) -> list[str]:
    """Return a list of problems; an empty list means the report is acceptable."""

    if min_tests < 1:
        return ["The minimum test count must be at least 1."]
    if not report_path.is_file():
        return [f"Report not found: {report_path}"]

    try:
        root = ET.parse(report_path).getroot()  # noqa: S314
    except ET.ParseError as error:
        return [f"Report is not valid XML: {error}"]

    if root.tag == "testsuite":
        suites = [root]
    elif root.tag == "testsuites":
        suites = root.findall("testsuite")
    else:
        return [f"Unexpected report root element: {root.tag!r}"]
    if not suites:
        return ["Report contains no test suites."]

    try:
        tests = sum(int(suite.get("tests", "0")) for suite in suites)
        skipped = sum(int(suite.get("skipped", "0")) for suite in suites)
    except ValueError:
        return ["Report contains non-numeric test counts."]

    problems = []
    if tests == 0:
        problems.append("No tests were executed.")
    elif tests < min_tests:
        problems.append(
            f"Only {tests} tests were executed; at least {min_tests} are required."
        )
    if skipped:
        problems.append(f"{skipped} required tests were skipped.")
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--min-tests", type=int, required=True)
    arguments = parser.parse_args(argv)

    problems = check_report(arguments.report, arguments.min_tests)
    for problem in problems:
        print(problem)
    if problems:
        return 1
    print(f"Report OK (minimum {arguments.min_tests} tests, no skips).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
