import io
import unittest

from pptx import Presentation
from pptx.util import Inches

from src.services.pptx import extract_pptx_slides


def _presentation_bytes() -> bytes:
    presentation = Presentation()
    blank_layout = presentation.slide_layouts[6]

    first_slide = presentation.slides.add_slide(blank_layout)
    first_slide.shapes.add_textbox(
        Inches(1), Inches(1), Inches(4), Inches(1)
    ).text = "  First   slide text\ncontinues "

    group = first_slide.shapes.add_group_shape()
    group.shapes.add_textbox(
        Inches(1), Inches(2), Inches(4), Inches(1)
    ).text = "Grouped café text"

    table_shape = first_slide.shapes.add_table(
        1, 2, Inches(1), Inches(3), Inches(4), Inches(1)
    )
    table_shape.table.cell(0, 0).text = "First table cell"
    table_shape.table.cell(0, 1).text = "Second table cell"
    first_slide.notes_slide.notes_text_frame.text = "Speaker notes are excluded."

    presentation.slides.add_slide(blank_layout)
    third_slide = presentation.slides.add_slide(blank_layout)
    third_slide.shapes.add_textbox(
        Inches(1), Inches(1), Inches(4), Inches(1)
    ).text = "Slide three text stays on slide three."
    presentation.slides.add_slide(blank_layout)

    stream = io.BytesIO()
    presentation.save(stream)
    return stream.getvalue()


class ExtractPptxSlidesTests(unittest.TestCase):
    def test_extracts_slide_text_in_shape_order(self) -> None:
        """Preserve text order, slide numbers, and total count while skipping blanks."""
        slide_count, slides = extract_pptx_slides(_presentation_bytes())

        self.assertEqual(slide_count, 4)
        self.assertEqual(
            slides,
            [
                {
                    "page": 1,
                    "text": (
                        "First slide text continues Grouped café text First table "
                        "cell Second table cell"
                    ),
                },
                {"page": 3, "text": "Slide three text stays on slide three."},
            ],
        )
        self.assertNotIn(
            "Speaker notes", " ".join(str(slide["text"]) for slide in slides)
        )

    def test_returns_zero_slides_for_empty_presentation(self) -> None:
        """Return an empty result for a valid presentation without slides."""
        stream = io.BytesIO()
        Presentation().save(stream)

        self.assertEqual(extract_pptx_slides(stream.getvalue()), (0, []))


if __name__ == "__main__":
    unittest.main()
