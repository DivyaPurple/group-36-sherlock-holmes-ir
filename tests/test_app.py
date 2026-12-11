from app import uploaded_documents


class UploadedFile:
    def __init__(self, name: str, content: bytes):
        self.name = name
        self._content = content

    def getvalue(self) -> bytes:
        return self._content


def test_upload_ingestion_loads_supported_files_and_surfaces_errors() -> None:
    documents, errors = uploaded_documents(
        [
            UploadedFile("blue_carbuncle.txt", b"Holmes finds the blue carbuncle."),
            UploadedFile("broken.pdf", b"not a PDF"),
        ]
    )

    assert len(documents) == 1
    assert documents[0].document_id == "UPLOAD-001"
    assert documents[0].title == "blue carbuncle"
    assert documents[0].text == "Holmes finds the blue carbuncle."
    assert len(errors) == 1
    assert "invalid or unreadable PDF" in errors[0]
