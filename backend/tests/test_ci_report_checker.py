import importlib.util
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[2]
    / ".github"
    / "scripts"
    / "assert_no_skips.py"
)


def load_checker():
    spec = importlib.util.spec_from_file_location("assert_no_skips", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def write_report(tmp_path, body):
    path = tmp_path / "report.xml"
    path.write_text(body, encoding="utf-8")
    return path


def suites(tests, skipped=0):
    return (
        '<?xml version="1.0"?><testsuites>'
        f'<testsuite name="pytest" tests="{tests}" skipped="{skipped}"/>'
        "</testsuites>"
    )


def test_valid_report_meeting_minimum_is_accepted(tmp_path):
    report = write_report(tmp_path, suites(139))

    assert checker.check_report(report, 139) == []


def test_report_above_minimum_is_accepted(tmp_path):
    report = write_report(tmp_path, suites(150))

    assert checker.check_report(report, 139) == []


def test_single_testsuite_root_is_accepted(tmp_path):
    report = write_report(tmp_path, '<testsuite tests="2" skipped="0"/>')

    assert checker.check_report(report, 2) == []


def test_missing_report_is_rejected(tmp_path):
    problems = checker.check_report(tmp_path / "absent.xml", 1)

    assert problems and "not found" in problems[0]


def test_malformed_xml_is_rejected(tmp_path):
    report = write_report(tmp_path, "<testsuites><testsuite")

    problems = checker.check_report(report, 1)

    assert problems and "not valid XML" in problems[0]


def test_unexpected_root_is_rejected(tmp_path):
    report = write_report(tmp_path, "<html/>")

    assert checker.check_report(report, 1)


def test_report_without_suites_is_rejected(tmp_path):
    report = write_report(tmp_path, "<testsuites/>")

    assert checker.check_report(report, 1)


def test_non_numeric_counts_are_rejected(tmp_path):
    report = write_report(
        tmp_path,
        '<testsuites><testsuite tests="many" skipped="0"/></testsuites>',
    )

    assert checker.check_report(report, 1)


def test_zero_tests_are_rejected(tmp_path):
    report = write_report(tmp_path, suites(0))

    assert "No tests were executed." in checker.check_report(report, 1)


def test_skipped_tests_are_rejected(tmp_path):
    report = write_report(tmp_path, suites(139, skipped=1))

    problems = checker.check_report(report, 139)

    assert any("skipped" in problem for problem in problems)


def test_insufficient_count_is_rejected(tmp_path):
    report = write_report(tmp_path, suites(138))

    problems = checker.check_report(report, 139)

    assert any("at least 139" in problem for problem in problems)


@pytest.mark.parametrize("minimum", [0, -1])
def test_invalid_minimum_is_rejected(tmp_path, minimum):
    report = write_report(tmp_path, suites(5))

    assert checker.check_report(report, minimum)


def test_main_exit_codes(tmp_path, capsys):
    good = write_report(tmp_path, suites(3))
    assert checker.main([str(good), "--min-tests", "3"]) == 0
    assert checker.main([str(good), "--min-tests", "4"]) == 1
    assert checker.main([str(tmp_path / "absent.xml"), "--min-tests", "1"]) == 1
    assert "Only 3 tests" in capsys.readouterr().out
