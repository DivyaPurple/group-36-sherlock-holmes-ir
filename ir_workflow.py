"""Document loading, preprocessing, indexing, and retrieval helpers."""

from __future__ import annotations

import csv
import re
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Literal

from docx import Document as WordDocument
from docx.opc.exceptions import PackageNotFoundError
from nltk.stem import PorterStemmer, WordNetLemmatizer
from pypdf import PdfReader
from pypdf.errors import PdfReadError

HyphenMode = Literal["Split hyphenated words", "Keep hyphenated words together"]
Normalization = Literal["None", "Porter stemming", "WordNet lemmatization"]
QueryMode = Literal["OR (any query term)", "AND (all query terms)"]

MANIFEST_FIELDS = {
    "document_id",
    "title",
    "collection",
    "source_url",
    "format",
    "filename",
}

STOP_WORDS = frozenset(
    """
    a about above after again against all am an and any are as at be because been
    before being below between both but by can did do does doing down during each
    few for from further had has have having he her here hers herself him himself
    his how i if in into is it its itself just me more most my myself no nor not
    of off on once only or other our ours ourselves out over own same she should
    so some such than that the their theirs them themselves then there these they
    this those through to too under until up very was we were what when where which
    while who whom why will with you your yours yourself yourselves
    """.split()
)

_TOKEN_PATTERNS = {
    "split": re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*"),
    "keep": re.compile(r"[A-Za-z0-9]+(?:(?:[-‐‑]|['’])[A-Za-z0-9]+)*"),
}
_PORTER_STEMMER = PorterStemmer()
_WORDNET_LEMMATIZER = WordNetLemmatizer()


class DocumentLoadError(ValueError):
    """Raised when a document cannot be read or extracted."""


class MissingLanguageDataError(RuntimeError):
    """Raised when an optional NLTK language resource is unavailable."""


@dataclass(frozen=True)
class Document:
    document_id: str
    title: str
    collection: str
    source_url: str
    format: str
    filename: str
    text: str


@dataclass(frozen=True)
class PreprocessingStages:
    tokens: list[str]
    lowercased: list[str]
    stop_words_removed: list[str]
    normalized: list[str]


@dataclass(frozen=True)
class SearchResult:
    document_id: str
    title: str
    collection: str
    score: int
    matched_terms: tuple[str, ...]


def extract_text(filename: str, payload: bytes) -> str:
    """Extract text from a UTF-8 text file, Word document, or text PDF."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".txt":
        try:
            text = payload.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise DocumentLoadError(
                f"{filename}: text files must use UTF-8 encoding."
            ) from error
    elif suffix == ".docx":
        try:
            document = WordDocument(BytesIO(payload))
        except (PackageNotFoundError, zipfile.BadZipFile) as error:
            raise DocumentLoadError(f"{filename}: invalid or unreadable DOCX file.") from error
        parts = [paragraph.text for paragraph in document.paragraphs]
        for table in document.tables:
            parts.extend(
                cell.text
                for row in table.rows
                for cell in row.cells
            )
        text = "\n".join(part for part in parts if part.strip())
    elif suffix == ".pdf":
        try:
            reader = PdfReader(BytesIO(payload))
        except PdfReadError as error:
            raise DocumentLoadError(f"{filename}: invalid or unreadable PDF file.") from error
        if reader.is_encrypted:
            raise DocumentLoadError(f"{filename}: encrypted PDFs are not supported.")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    else:
        raise DocumentLoadError(
            f"{filename}: unsupported format. Upload TXT, DOCX, or PDF files."
        )

    if not text.strip():
        raise DocumentLoadError(f"{filename}: no extractable text was found.")
    return text


def load_manifest_documents(manifest_path: Path) -> list[Document]:
    """Load and validate every document referenced by a CSV manifest."""
    manifest_path = Path(manifest_path).resolve()
    data_root = manifest_path.parent.resolve()
    try:
        with manifest_path.open(newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames is None or not MANIFEST_FIELDS.issubset(reader.fieldnames):
                raise DocumentLoadError(
                    f"{manifest_path}: manifest must include "
                    f"{', '.join(sorted(MANIFEST_FIELDS))}."
                )
            rows = list(reader)
    except OSError as error:
        raise DocumentLoadError(f"Unable to read manifest {manifest_path}: {error}") from error
    except csv.Error as error:
        raise DocumentLoadError(f"Invalid CSV manifest {manifest_path}: {error}") from error

    if not rows:
        raise DocumentLoadError(f"{manifest_path}: manifest contains no documents.")

    documents: list[Document] = []
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    for row_number, row in enumerate(rows, start=2):
        missing_values = [
            field for field in MANIFEST_FIELDS if not (row.get(field) or "").strip()
        ]
        if missing_values:
            raise DocumentLoadError(
                f"{manifest_path}: row {row_number} has empty fields: "
                f"{', '.join(sorted(missing_values))}."
            )

        document_id = row["document_id"].strip()
        relative_filename = row["filename"].strip()
        if document_id in seen_ids:
            raise DocumentLoadError(
                f"{manifest_path}: duplicate document ID {document_id!r}."
            )
        seen_ids.add(document_id)
        if relative_filename in seen_paths:
            raise DocumentLoadError(
                f"{manifest_path}: duplicate filename {relative_filename!r}."
            )
        seen_paths.add(relative_filename)

        file_path = (data_root / relative_filename).resolve()
        try:
            file_path.relative_to(data_root)
        except ValueError as error:
            raise DocumentLoadError(
                f"{manifest_path}: filename escapes the dataset directory: "
                f"{relative_filename!r}."
            ) from error
        if not file_path.is_file():
            raise DocumentLoadError(
                f"{manifest_path}: document file does not exist: {relative_filename!r}."
            )

        file_format = row["format"].strip().upper()
        if file_path.suffix[1:].upper() != file_format:
            raise DocumentLoadError(
                f"{manifest_path}: format {file_format!r} does not match "
                f"{relative_filename!r}."
            )
        try:
            text = extract_text(file_path.name, file_path.read_bytes())
        except (OSError, DocumentLoadError) as error:
            raise DocumentLoadError(
                f"{manifest_path}: could not load {document_id} "
                f"({relative_filename}): {error}"
            ) from error

        documents.append(
            Document(
                document_id=document_id,
                title=row["title"].strip(),
                collection=row["collection"].strip(),
                source_url=row["source_url"].strip(),
                format=file_format,
                filename=relative_filename,
                text=text,
            )
        )
    return documents


def tokenize(text: str, hyphen_mode: HyphenMode) -> list[str]:
    """Tokenize text while preserving the original token casing."""
    if hyphen_mode == "Keep hyphenated words together":
        pattern = _TOKEN_PATTERNS["keep"]
    elif hyphen_mode == "Split hyphenated words":
        pattern = _TOKEN_PATTERNS["split"]
    else:
        raise ValueError(f"Unsupported hyphen handling mode: {hyphen_mode!r}.")
    return pattern.findall(text)


def preprocess_text(
    text: str,
    *,
    remove_stop_words: bool,
    hyphen_mode: HyphenMode,
    normalization: Normalization,
) -> PreprocessingStages:
    """Return inspectable token stages using one consistent text pipeline."""
    tokens = tokenize(text, hyphen_mode)
    lowercased = [token.lower() for token in tokens]
    stop_words_removed = (
        [token for token in lowercased if token not in STOP_WORDS]
        if remove_stop_words
        else list(lowercased)
    )
    normalized = normalize_tokens(stop_words_removed, normalization)
    return PreprocessingStages(
        tokens=tokens,
        lowercased=lowercased,
        stop_words_removed=stop_words_removed,
        normalized=normalized,
    )


def normalize_tokens(tokens: list[str], normalization: Normalization) -> list[str]:
    """Apply the selected stemming or lemmatization method."""
    if normalization == "None":
        return list(tokens)
    if normalization == "Porter stemming":
        return [_PORTER_STEMMER.stem(token) for token in tokens]
    if normalization == "WordNet lemmatization":
        try:
            return [_WORDNET_LEMMATIZER.lemmatize(token) for token in tokens]
        except LookupError as error:
            raise MissingLanguageDataError(
                "WordNet data is missing. Run "
                "`python -m nltk.downloader wordnet omw-1.4` and restart the app."
            ) from error
    raise ValueError(f"Unsupported normalization method: {normalization!r}.")


def build_inverted_index(
    documents: list[Document],
    *,
    remove_stop_words: bool,
    hyphen_mode: HyphenMode,
    normalization: Normalization,
) -> tuple[dict[str, tuple[str, ...]], dict[str, PreprocessingStages]]:
    """Build term-to-document postings and retain processed document stages."""
    postings: dict[str, set[str]] = {}
    stages_by_id: dict[str, PreprocessingStages] = {}
    for document in documents:
        stages = preprocess_text(
            document.text,
            remove_stop_words=remove_stop_words,
            hyphen_mode=hyphen_mode,
            normalization=normalization,
        )
        stages_by_id[document.document_id] = stages
        for term in set(stages.normalized):
            postings.setdefault(term, set()).add(document.document_id)
    sorted_postings = {
        term: tuple(sorted(document_ids))
        for term, document_ids in sorted(postings.items())
    }
    return sorted_postings, stages_by_id


def search_documents(
    query: str,
    documents: list[Document],
    index: dict[str, tuple[str, ...]],
    *,
    remove_stop_words: bool,
    hyphen_mode: HyphenMode,
    normalization: Normalization,
    query_mode: QueryMode,
) -> tuple[list[SearchResult], PreprocessingStages]:
    """Search the inverted index using OR or AND term matching."""
    if query_mode not in ("OR (any query term)", "AND (all query terms)"):
        raise ValueError(f"Unsupported query mode: {query_mode!r}.")
    query_stages = preprocess_text(
        query,
        remove_stop_words=remove_stop_words,
        hyphen_mode=hyphen_mode,
        normalization=normalization,
    )
    query_terms = list(dict.fromkeys(query_stages.normalized))
    if not query_terms:
        return [], query_stages

    matching_terms: dict[str, list[str]] = {}
    for term in query_terms:
        for document_id in index.get(term, ()):
            matching_terms.setdefault(document_id, []).append(term)

    if query_mode == "AND (all query terms)":
        matching_terms = {
            document_id: terms
            for document_id, terms in matching_terms.items()
            if len(terms) == len(query_terms)
        }

    documents_by_id = {document.document_id: document for document in documents}
    results = [
        SearchResult(
            document_id=document_id,
            title=documents_by_id[document_id].title,
            collection=documents_by_id[document_id].collection,
            score=len(terms),
            matched_terms=tuple(terms),
        )
        for document_id, terms in matching_terms.items()
    ]
    results.sort(key=lambda result: (-result.score, result.title.casefold(), result.document_id))
    return results, query_stages
