"""Fixture runner and golden-output comparison shared by Actor test suites and health checks."""

from .fixtures import Fixture, FixtureUnavailable, load_manifest, resolve_fixture
from .golden import compare, normalize

__all__ = ["Fixture", "FixtureUnavailable", "compare", "load_manifest", "normalize", "resolve_fixture"]
