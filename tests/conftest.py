"""Shared by every test."""

import pytest


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path_factory):
    """Give each test an empty home folder, because CLI games save themselves there."""
    folder = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    return folder
