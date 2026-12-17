"""Tests for the application version source of truth."""

import re

from version import APP_VERSION


def test_app_version_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+", APP_VERSION)
