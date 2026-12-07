import warnings

import pytest

_SWIG_DEPRECATION_MESSAGE = (
    r"builtin type (SwigPyPacked|SwigPyObject|swigvarlink) has no __module__ attribute"
)


def pytest_unconfigure(config: pytest.Config) -> None:
    """Keep PyMuPDF's known SWIG warning filtered during interpreter shutdown."""
    warnings.filterwarnings(
        "ignore",
        message=_SWIG_DEPRECATION_MESSAGE,
        category=DeprecationWarning,
    )
