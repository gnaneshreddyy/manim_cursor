import io
import zipfile

import pytest

from lessonkit import documents
from lessonkit.documents import DocumentError, choose, numbers_from, read

W = 'xmlns:w="w" xmlns:m="m" xmlns:a="a"'


def office(**files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, xml in files.items():
            archive.writestr(name.replace("__", "/") + ".xml", xml)
    return data.getvalue()


def test_word_text_and_equations_are_read_in_order():
    body = "<w:p><w:r><w:t>Torque is force times distance: </w:t></w:r><m:oMath><m:t>τ = F r</m:t></m:oMath></w:p>"
    page = read("a.docx", office(word__document=f"<w:document {W}>{body}</w:document>"))["pages"][0]
    assert page == "Torque is force times distance: τ = F r"


def test_slides_are_read_in_number_order():
    slide = "<a:x {}><a:p><a:t>This is the text on slide number {}</a:t></a:p></a:x>"
    files = {f"ppt__slides__slide{n}": slide.format(W, n) for n in (10, 2, 1)}
    document = read("a.pptx", office(**files))
    assert document["unit"] == "slide" and [p[-2:].strip() for p in document["pages"]] == ["1", "2", "10"]


def test_pdf_pages_are_read():
    stream = b"BT /F1 12 Tf 72 700 Td (The slope of a straight line is rise over run.) Tj ET"
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]  # fmt: skip
    data = b"%PDF-1.4\n" + b"".join(b"%d 0 obj%s endobj\n" % (i, o) for i, o in enumerate(objects, 1))
    assert "rise over run" in read("a.pdf", data + b"trailer<</Root 1 0 R>>\nstartxref\n0\n%%EOF")["pages"][0]


def test_a_file_that_unpacks_to_something_huge_is_refused(monkeypatch):
    monkeypatch.setattr(documents, "MAX_UNPACKED", 1000)
    with pytest.raises(DocumentError, match="unpacks"):
        read("a.docx", office(word__document=" " * 2000))


def test_page_numbers():
    assert numbers_from("3 - 5, 8", 10) == [3, 4, 5, 8]
    for wrong in ("0", "4-2", "11", "two"):
        with pytest.raises(DocumentError, match="1 to 10"):
            numbers_from(wrong, 10)


def test_a_long_document_is_narrowed_to_the_topic():
    pages = ["Nothing to see here. " * 100] * 60
    pages[41] = "Torque turns things. Torque is force times lever arm. " * 20
    document = {"pages": pages, "unit": "page"}
    assert choose(document, "What is torque?") == [42]
    assert choose(document, "", "2-3") == [2, 3]
    with pytest.raises(DocumentError, match="Say which pages"):
        choose(document, "")
    with pytest.raises(DocumentError, match="too much"):
        choose(document, "", "1-60")
