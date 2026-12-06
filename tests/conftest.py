import pytest

from app import court


@pytest.fixture
def saved_answers():
    """Skips a test that needs the saved model answers when they are absent, as in a copy of the public repository; the
    deployed app reads them from its secret files (AA_SAVED_DIR, /etc/secrets by default). When they are present every
    such test runs, so a saved sample answer that cannot be found fails instead of skipping."""
    if not all(court.has_answers(by) for by in ("hume", "words_and_timing", "words_only")):
        pytest.skip("needs the saved model answers, which are not in the public repository")
