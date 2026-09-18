"""The one place the application version is written.

It is reported by `/health` and by the OpenAPI document. A deployment that reports a version
nobody can match to a commit is worse than one that reports nothing, so this constant and the
git tag are bumped together.
"""

__version__ = "0.9.0"
