import io

from openpyxl import load_workbook


def test_master_preserves_literal_formula_text_and_strips_invalid_control_characters():
    from app.services.excel import export_excel

    record = {
        "id": "one",
        "name": "=1+1",
        "email": "a@example.com",
        "phone": "0123456789",
        "status": "draft",
        "fields": {"PAN_CARD": {"name": "A\x0cB"}},
    }
    data = export_excel([record])
    book = load_workbook(io.BytesIO(data), data_only=False)
    assert book.active["B2"].data_type == "s" and book.active["B2"].value == "=1+1"
    assert book.active["D2"].value == "0123456789"
    book.close()
