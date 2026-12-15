import pytest

from app.services.name_matching import compare_names


@pytest.mark.parametrize("expected,extracted,result", [
    ("Arpit Sahu", "SAHU ARPIT", "match"),
    ("Arpit Sahu", "  ARPIT   SAHU ", "match"),
    ("Arpit Sahu", "Ajit Kumar Sahu", "mismatch"),
    ("Arpit Sahu", "A Sahu", "mismatch"),
    ("Arpit Sahu", "Arpit Kumar Sahu", "mismatch"),
    ("Ann A", "Anna", "mismatch"),
    ("Ram Ram Sahu", "Ram Sahu", "mismatch"),
    ("अरपित साहू", "साहू अरपित", "match"),
    ("Arpit Sahu", None, "unreadable"),
    ("", "Arpit Sahu", "unreadable"),
])
def test_document_name_policy(expected, extracted, result):
    assert compare_names(expected, extracted) == result


def test_missing_ocr_fields_are_unreadable():
    from app.engine.records import name_checks
    class EmptyAudit:
        def execute(self, *args):
            return []
    person = {"id": "record", "name": "Arpit Sahu", "fields": "{}"}
    docs = [{"id": "pan", "kind": "PAN_CARD", "extraction": {"extracted_data": None}}]
    assert name_checks(EmptyAudit(), person, docs)[0]["result"] == "unreadable"
