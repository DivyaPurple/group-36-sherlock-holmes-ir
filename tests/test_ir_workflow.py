from pathlib import Path

import pytest

from ir_workflow import (
    Document,
    DocumentLoadError,
    build_inverted_index,
    extract_text,
    load_manifest_documents,
    preprocess_text,
    search_documents,
    tokenize,
)


def make_document(document_id: str, title: str, text: str) -> Document:
    return Document(
        document_id=document_id,
        title=title,
        collection="Test collection",
        source_url="",
        format="TXT",
        filename=f"{document_id}.txt",
        text=text,
    )


def test_extract_text_reads_utf8_and_rejects_empty_documents() -> None:
    assert extract_text("story.txt", b"\xef\xbb\xbfHello Holmes") == "Hello Holmes"

    with pytest.raises(DocumentLoadError, match="no extractable text"):
        extract_text("empty.txt", b" \n")


def test_tokenizer_demonstrates_both_hyphen_policies() -> None:
    text = "A well-known detective"

    assert tokenize(text, "Split hyphenated words") == [
        "A",
        "well",
        "known",
        "detective",
    ]
    assert tokenize(text, "Keep hyphenated words together") == [
        "A",
        "well-known",
        "detective",
    ]
    with pytest.raises(ValueError, match="Unsupported hyphen handling mode"):
        tokenize(text, "unknown")  # type: ignore[arg-type]


def test_preprocessing_exposes_lowercase_stopword_and_stemming_stages() -> None:
    stages = preprocess_text(
        "The Running Foxes",
        remove_stop_words=True,
        hyphen_mode="Split hyphenated words",
        normalization="Porter stemming",
    )

    assert stages.tokens == ["The", "Running", "Foxes"]
    assert stages.lowercased == ["the", "running", "foxes"]
    assert stages.stop_words_removed == ["running", "foxes"]
    assert stages.normalized == ["run", "fox"]


def test_inverted_index_supports_or_and_retrieval() -> None:
    documents = [
        make_document("D1", "A", "Holmes investigates London"),
        make_document("D2", "B", "Holmes visits Sussex"),
        make_document("D3", "C", "London streets"),
    ]
    settings = {
        "remove_stop_words": True,
        "hyphen_mode": "Split hyphenated words",
        "normalization": "None",
    }
    index, _ = build_inverted_index(documents, **settings)

    or_results, _ = search_documents(
        "Holmes London",
        documents,
        index,
        **settings,
        query_mode="OR (any query term)",
    )
    and_results, _ = search_documents(
        "Holmes London",
        documents,
        index,
        **settings,
        query_mode="AND (all query terms)",
    )
    with pytest.raises(ValueError, match="Unsupported query mode"):
        search_documents(
            "Holmes",
            documents,
            index,
            **settings,
            query_mode="unknown",  # type: ignore[arg-type]
        )

    assert [result.document_id for result in or_results] == ["D1", "D2", "D3"]
    assert [(result.document_id, result.score) for result in and_results] == [("D1", 2)]


def test_repository_manifest_loads_all_documents() -> None:
    repository_root = Path(__file__).resolve().parents[1]
    documents = load_manifest_documents(repository_root / "data" / "manifest.csv")

    assert len(documents) == 55
    assert len({document.document_id for document in documents}) == 55
    assert {document.format for document in documents} == {"TXT", "DOCX", "PDF"}
    assert all(document.text.strip() for document in documents)
