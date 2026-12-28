"""Lets fixtures know whether their test failed (used by the live AI acceptance report)."""
import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    report = (yield).get_result()
    if report.when == "call" and not report.passed:
        item.failed_call = True
