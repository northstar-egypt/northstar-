"""ml/write_flags.py: which flags the batch job may write.

The job applies the API's own rule (flags.TALENT_TYPES, access.consent_subquery); this checks
the decision it makes with them. The end-to-end run against a database is in the PR that added
it, since the job opens its own connection and commits.
"""

from __future__ import annotations

from ml.write_flags import withheld_for_consent

TALENT = ("overlooked", "breakout")


def test_a_talent_flag_needs_analytics_consent():
    assert withheld_for_consent("overlooked", "p1", analytics=set(), talent_types=TALENT)
    assert withheld_for_consent("breakout", "p1", analytics={"p2"}, talent_types=TALENT)
    assert not withheld_for_consent("overlooked", "p1", analytics={"p1"}, talent_types=TALENT)


def test_an_integrity_flag_is_written_without_it():
    """Withdrawing analytics consent must not hide a falsified record from review."""
    for flag_type in ("fraud", "duplicate", "anomaly"):
        assert not withheld_for_consent(flag_type, "p1", analytics=set(), talent_types=TALENT)


def test_a_name_on_a_squad_list_is_too_thin_for_a_duplicate_case():
    from ml.write_flags import too_thin

    lists = {"with_birthday": True, "also_with": True, "name_only": False}
    assert too_thin(("other", "name_only"), lists)
    assert too_thin(("with_birthday", "also_with"), lists)
    assert not too_thin(("other", "with_birthday"), lists)
    assert not too_thin(("other", "another"), lists)
