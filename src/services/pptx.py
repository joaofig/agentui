import io

from beartype import beartype
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.shapes.base import BaseShape

from src.services.text import clean_block


def _extract_shape_text(shape: BaseShape) -> list[str]:
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        return [
            text
            for child_shape in shape.shapes
            for text in _extract_shape_text(child_shape)
        ]
    if shape.has_table:
        return [cell.text for row in shape.table.rows for cell in row.cells]
    if shape.has_text_frame:
        return [shape.text]
    return []


@beartype
def extract_pptx_slides(content: bytes) -> tuple[int, list[dict[str, int | str]]]:
    """Extract normalized text from each nonempty slide in a PPTX presentation.

    Args:
        content: The complete PPTX file contents.

    Returns:
        The total slide count and text records for nonempty slides in presentation
        order. Each record contains the original one-based slide number and text.
    """
    presentation = Presentation(io.BytesIO(content))
    slide_count = len(presentation.slides)
    slides = []

    for slide_number, slide in enumerate(presentation.slides, start=1):
        slide_text = clean_block(
            " ".join(
                text for shape in slide.shapes for text in _extract_shape_text(shape)
            )
        )
        if slide_text:
            slides.append({"page": slide_number, "text": slide_text})

    return slide_count, slides
