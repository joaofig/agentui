import io
import unittest
import zipfile

from src.services.opendocument import extract_odp_slides, extract_odt_paragraphs


def _opendocument_bytes(mime_type: str, content_xml: str) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("mimetype", mime_type, compress_type=zipfile.ZIP_STORED)
        archive.writestr("content.xml", content_xml)
    return stream.getvalue()


def _odt_bytes() -> bytes:
    return _opendocument_bytes(
        "application/vnd.oasis.opendocument.text",
        """<?xml version="1.0" encoding="UTF-8"?>
        <office:document-content
            xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
            xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
            xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
            xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0">
          <office:body>
            <office:text>
              <text:p>  First <text:span>paragraph</text:span><text:s text:c="3"/>with
                <text:note><text:note-body><text:p>Footnote text must not be included.
                </text:p></text:note-body></text:note>
              </text:p>
              <text:p>short</text:p>
              <text:h>Heading with café and enough characters</text:h>
              <text:list>
                <text:list-item>
                  <text:p>List item includes more than twenty characters.</text:p>
                </text:list-item>
              </text:list>
              <text:section>
                <text:p>Section text remains in body order.</text:p>
              </text:section>
              <table:table>
                <table:table-row>
                  <table:table-cell>
                    <text:p>Table content is excluded from Writer indexing.</text:p>
                  </table:table-cell>
                </table:table-row>
              </table:table>
              <draw:frame>
                <draw:text-box>
                  <text:p>Text boxes are excluded from Writer body paragraphs.</text:p>
                </draw:text-box>
              </draw:frame>
            </office:text>
          </office:body>
        </office:document-content>""",
    )


def _odp_bytes() -> bytes:
    return _opendocument_bytes(
        "application/vnd.oasis.opendocument.presentation",
        """<?xml version="1.0" encoding="UTF-8"?>
        <office:document-content
            xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
            xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"
            xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
            xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
            xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">
          <office:body>
            <office:presentation>
              <draw:page>
                <draw:frame>
                  <draw:text-box>
                    <text:p>  Slide   one café text.</text:p>
                  </draw:text-box>
                </draw:frame>
                <draw:g>
                  <draw:custom-shape>
                    <text:p>Grouped slide text</text:p>
                  </draw:custom-shape>
                </draw:g>
                <draw:frame>
                  <table:table>
                    <table:table-row>
                      <table:table-cell>
                        <text:p>Slide table text</text:p>
                      </table:table-cell>
                    </table:table-row>
                  </table:table>
                </draw:frame>
                <presentation:notes>
                  <draw:page>
                    <text:p>Speaker notes must not be indexed.</text:p>
                  </draw:page>
                </presentation:notes>
                <draw:object>
                  <draw:object-content>
                    <text:p>Embedded object text must not be indexed.</text:p>
                  </draw:object-content>
                </draw:object>
              </draw:page>
              <draw:page />
              <draw:page>
                <draw:custom-shape>
                  <text:p>Hi</text:p>
                </draw:custom-shape>
              </draw:page>
            </office:presentation>
          </office:body>
        </office:document-content>""",
    )


class ExtractOdtParagraphsTests(unittest.TestCase):
    def test_extracts_normalized_body_paragraphs_in_order(self) -> None:
        """Include eligible body paragraphs and exclude short or non-body text."""
        self.assertEqual(
            extract_odt_paragraphs(_odt_bytes()),
            [
                {"page": 0, "text": "First paragraph with"},
                {"page": 0, "text": "Heading with café and enough characters"},
                {"page": 0, "text": "List item includes more than twenty characters."},
                {"page": 0, "text": "Section text remains in body order."},
            ],
        )

    def test_rejects_mime_mismatch_and_malformed_archives(self) -> None:
        """Reject archives that do not identify themselves as Writer documents."""
        mismatched = _opendocument_bytes(
            "application/vnd.oasis.opendocument.presentation", "<content />"
        )
        malformed_xml = _opendocument_bytes(
            "application/vnd.oasis.opendocument.text", "<office:document-content"
        )
        for content in (b"not a zip archive", mismatched, malformed_xml):
            with self.subTest(content=content[:20]), self.assertRaises(ValueError):
                extract_odt_paragraphs(content)


class ExtractOdpSlidesTests(unittest.TestCase):
    def test_extracts_nonempty_slides_and_preserves_positions(self) -> None:
        """Preserve slide text order and numbering while excluding notes and objects."""
        slide_count, slides = extract_odp_slides(_odp_bytes())

        self.assertEqual(slide_count, 3)
        self.assertEqual(
            slides,
            [
                {
                    "page": 1,
                    "text": "Slide one café text. Grouped slide text Slide table text",
                },
                {"page": 3, "text": "Hi"},
            ],
        )

    def test_rejects_mime_mismatch_and_malformed_archives(self) -> None:
        """Reject archives that do not identify themselves as Impress documents."""
        mismatched = _opendocument_bytes(
            "application/vnd.oasis.opendocument.text", "<content />"
        )
        malformed_xml = _opendocument_bytes(
            "application/vnd.oasis.opendocument.presentation",
            "<office:document-content",
        )
        for content in (b"not a zip archive", mismatched, malformed_xml):
            with self.subTest(content=content[:20]), self.assertRaises(ValueError):
                extract_odp_slides(content)


if __name__ == "__main__":
    unittest.main()
