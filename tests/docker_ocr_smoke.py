import pymupdf

from src.services.document_parser import parse_document

OCR_LANGUAGES = ("eng", "fra", "deu", "spa", "ita", "por")


def _image_only_pdf() -> bytes:
    """Create a PDF containing text only as an embedded raster image."""
    with pymupdf.open() as source_document:
        source_page = source_document.new_page(width=600, height=130)
        source_page.insert_text((36, 76), "OCR smoke test 4827", fontsize=24)
        image_bytes = source_page.get_pixmap(
            matrix=pymupdf.Matrix(2, 2), alpha=False
        ).tobytes("png")

    with pymupdf.open() as image_document:
        image_page = image_document.new_page(width=600, height=130)
        image_page.insert_image(image_page.rect, stream=image_bytes)
        return image_document.tobytes()


def main() -> None:
    """Verify each bundled Tesseract language recognizes a scanned PDF page."""
    pdf_content = _image_only_pdf()
    for language in OCR_LANGUAGES:
        result = parse_document(
            content=pdf_content,
            filename="ocr-smoke.pdf",
            output_format="text",
            ocr="always",
            ocr_language=language,
            extract_tables=False,
            extract_links=False,
        )

        assert "4827" in result["content"]
        assert result["ocr_pages"] == [1]
        assert not result["warnings"]
        print(f"Tesseract OCR smoke test passed for {language}.")


if __name__ == "__main__":
    main()
