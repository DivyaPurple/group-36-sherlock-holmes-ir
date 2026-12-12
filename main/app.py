from __future__ import annotations

import csv
import json
import math
import random
import re
import statistics
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from time import perf_counter_ns
from typing import Any, Callable, Literal, Mapping, Protocol

import streamlit as st
import nltk
from docx import Document as WordDocument
from docx.opc.exceptions import PackageNotFoundError
from nltk import pos_tag
from nltk.corpus import wordnet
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

TOKEN_PATTERNS = {
    "split": re.compile(
        r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[A-Za-z0-9]+)(?:['’][A-Za-z0-9]+)*"
    ),
    "keep": re.compile(
        r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[A-Za-z0-9]+)"
        r"(?:(?:[-‐‑]|['’])[A-Za-z0-9]+)*"
    ),
}
QUERY_TOKEN_PATTERNS = {
    "split": re.compile(r"[A-Za-z0-9*?]+(?:['’][A-Za-z0-9*?]+)*"),
    "keep": re.compile(r"[A-Za-z0-9*?]+(?:(?:[-‐‑]|['’])[A-Za-z0-9*?]+)*"),
}
PORTER_STEMMER = PorterStemmer()
WORDNET_LEMMATIZER = WordNetLemmatizer()
PENN_TO_WORDNET_POS = {
    "J": "a",
    "N": "n",
    "R": "r",
    "V": "v",
}


class DocumentLoadError(ValueError):
    pass


class MissingLanguageDataError(RuntimeError):
    pass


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


BiwordIndex = dict[tuple[str, str], tuple[str, ...]]
PositionalIndex = dict[str, dict[str, tuple[int, ...]]]


def remove_source_metadata(text: str) -> str:
    metadata_line = re.compile(r"^(?:Document ID|Collection|Source):\s*", re.I)
    separator_line = re.compile(r"^[-=]{6,}$")
    lines = text.splitlines()
    cleaned = [
        line
        for line_number, line in enumerate(lines)
        if not (
            line_number < 10
            and (
                metadata_line.match(line.strip())
                or separator_line.fullmatch(line.strip())
            )
        )
    ]
    return "\n".join(cleaned).strip()


def extract_text(filename: str, payload: bytes) -> str:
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
            word_document = WordDocument(BytesIO(payload))
        except (PackageNotFoundError, zipfile.BadZipFile) as error:
            raise DocumentLoadError(
                f"{filename}: invalid or unreadable DOCX file."
            ) from error
        parts = [paragraph.text for paragraph in word_document.paragraphs]
        parts.extend(
            cell.text
            for table in word_document.tables
            for row in table.rows
            for cell in row.cells
        )
        text = "\n".join(part for part in parts if part.strip())
    elif suffix == ".pdf":
        try:
            reader = PdfReader(BytesIO(payload))
        except PdfReadError as error:
            raise DocumentLoadError(
                f"{filename}: invalid or unreadable PDF file."
            ) from error
        if reader.is_encrypted:
            raise DocumentLoadError(f"{filename}: encrypted PDFs are not supported.")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    else:
        raise DocumentLoadError(
            f"{filename}: unsupported format. Upload TXT, DOCX, or PDF files."
        )
    if not text.strip():
        raise DocumentLoadError(f"{filename}: no extractable text was found.")
    return remove_source_metadata(text)


def load_manifest_documents(manifest_path: Path) -> list[Document]:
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
        raise DocumentLoadError(
            f"Unable to read manifest {manifest_path}: {error}"
        ) from error
    except csv.Error as error:
        raise DocumentLoadError(
            f"Invalid CSV manifest {manifest_path}: {error}"
        ) from error
    if not rows:
        raise DocumentLoadError(f"{manifest_path}: manifest contains no documents.")

    documents = []
    seen_ids = set()
    seen_paths = set()
    for row_number, row in enumerate(rows, start=2):
        missing_values = [
            field_name
            for field_name in MANIFEST_FIELDS
            if not (row.get(field_name) or "").strip()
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
        if relative_filename in seen_paths:
            raise DocumentLoadError(
                f"{manifest_path}: duplicate filename {relative_filename!r}."
            )
        seen_ids.add(document_id)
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
    if hyphen_mode == "Keep hyphenated words together":
        pattern = TOKEN_PATTERNS["keep"]
    elif hyphen_mode == "Split hyphenated words":
        pattern = TOKEN_PATTERNS["split"]
    else:
        raise ValueError(f"Unsupported hyphen handling mode: {hyphen_mode!r}.")
    return pattern.findall(text)


NLTK_RESOURCE_PATHS = {
    "wordnet": ("corpora/wordnet.zip", "corpora/wordnet"),
    "averaged_perceptron_tagger_eng": (
        "taggers/averaged_perceptron_tagger_eng.zip",
        "taggers/averaged_perceptron_tagger_eng",
    ),
}
BUNDLED_NLTK_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "nltk_data"
NLTK_DOWNLOAD_DIR = Path.home() / "nltk_data"
if str(BUNDLED_NLTK_DATA_DIR) not in nltk.data.path:
    nltk.data.path.insert(0, str(BUNDLED_NLTK_DATA_DIR))


def _nltk_resource_available(paths: tuple[str, ...]) -> bool:
    for resource_path in paths:
        try:
            nltk.data.find(resource_path)
        except LookupError:
            continue
        return True
    return False


def ensure_nltk_language_data() -> None:
    if all(
        _nltk_resource_available(resource_paths)
        for resource_paths in NLTK_RESOURCE_PATHS.values()
    ):
        return
    try:
        NLTK_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise MissingLanguageDataError(
            f"Cannot prepare the NLTK data directory {NLTK_DOWNLOAD_DIR}: {error}"
        ) from error
    if str(NLTK_DOWNLOAD_DIR) not in nltk.data.path:
        nltk.data.path.insert(0, str(NLTK_DOWNLOAD_DIR))

    for package, resource_paths in NLTK_RESOURCE_PATHS.items():
        if _nltk_resource_available(resource_paths):
            continue
        try:
            downloaded = nltk.download(
                package,
                download_dir=str(NLTK_DOWNLOAD_DIR),
                quiet=True,
            )
        except (OSError, ValueError) as error:
            raise MissingLanguageDataError(
                f"Unable to download NLTK data {package!r}: {error}. "
                "Check network access or run "
                "`python -m nltk.downloader wordnet averaged_perceptron_tagger_eng`."
            ) from error
        if not downloaded or not _nltk_resource_available(resource_paths):
            raise MissingLanguageDataError(
                f"Unable to obtain NLTK data {package!r}. Check network access or run "
                "`python -m nltk.downloader wordnet averaged_perceptron_tagger_eng`."
            )


def _lemmatize_pos_aware(tokens: list[str]) -> list[str]:
    return [
        WORDNET_LEMMATIZER.lemmatize(
            token,
            PENN_TO_WORDNET_POS.get(tag[0], "n"),
        )
        for token, tag in pos_tag(tokens)
    ]


def normalize_tokens(
    tokens: list[str],
    normalization: Normalization,
) -> list[str]:
    if normalization == "None":
        return list(tokens)
    if normalization == "Porter stemming":
        return [PORTER_STEMMER.stem(token) for token in tokens]
    if normalization == "WordNet lemmatization":
        try:
            return _lemmatize_pos_aware(tokens)
        except LookupError:
            ensure_nltk_language_data()
            try:
                return _lemmatize_pos_aware(tokens)
            except LookupError as error:
                raise MissingLanguageDataError(
                    "NLTK data is still unavailable after attempting to download "
                    "the resources required for POS-aware lemmatization."
                ) from error
    raise ValueError(f"Unsupported normalization method: {normalization!r}.")


def preprocess_text(
    text: str,
    *,
    remove_stop_words: bool,
    hyphen_mode: HyphenMode,
    normalization: Normalization,
) -> PreprocessingStages:
    tokens = tokenize(text, hyphen_mode)
    lowercased = [token.lower() for token in tokens]
    stop_words_removed = (
        [token for token in lowercased if token not in STOP_WORDS]
        if remove_stop_words
        else list(lowercased)
    )
    normalized = normalize_tokens(stop_words_removed, normalization)
    return PreprocessingStages(tokens, lowercased, stop_words_removed, normalized)


def tokenize_query(query: str, hyphen_mode: HyphenMode) -> list[str]:
    if hyphen_mode == "Keep hyphenated words together":
        pattern = QUERY_TOKEN_PATTERNS["keep"]
    elif hyphen_mode == "Split hyphenated words":
        pattern = QUERY_TOKEN_PATTERNS["split"]
    else:
        raise ValueError(f"Unsupported hyphen handling mode: {hyphen_mode!r}.")
    return pattern.findall(query)


def normalize_query_term(term: str, normalization: Normalization) -> str:
    if "*" not in term and "?" not in term:
        return normalize_tokens([term], normalization)[0]
    return "".join(
        fragment
        if fragment in {"*", "?"} or not fragment
        else normalize_tokens([fragment], normalization)[0]
        for fragment in re.split(r"([*?])", term)
    )


def preprocess_query(
    query: str,
    *,
    remove_stop_words: bool,
    hyphen_mode: HyphenMode,
    normalization: Normalization,
) -> PreprocessingStages:
    tokens = tokenize_query(query, hyphen_mode)
    lowercased = [token.lower() for token in tokens]
    stop_words_removed = (
        [
            token
            for token in lowercased
            if "*" in token or "?" in token or token not in STOP_WORDS
        ]
        if remove_stop_words
        else list(lowercased)
    )
    normalized = [
        normalize_query_term(token, normalization)
        for token in stop_words_removed
    ]
    return PreprocessingStages(tokens, lowercased, stop_words_removed, normalized)


def build_inverted_index(
    documents: list[Document],
    *,
    remove_stop_words: bool,
    hyphen_mode: HyphenMode,
    normalization: Normalization,
) -> tuple[dict[str, tuple[str, ...]], dict[str, PreprocessingStages]]:
    postings: dict[str, set[str]] = {}
    stages_by_id = {}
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
    return (
        {
            term: tuple(sorted(document_ids))
            for term, document_ids in sorted(postings.items())
        },
        stages_by_id,
    )


def search_documents(
    query: str,
    documents: list[Document],
    index: dict[str, tuple[str, ...]],
    *,
    remove_stop_words: bool,
    hyphen_mode: HyphenMode,
    normalization: Normalization,
    query_mode: QueryMode,
) -> tuple[
    list[SearchResult],
    PreprocessingStages,
    dict[str, tuple[str, ...]],
]:
    if query_mode not in ("OR (any query term)", "AND (all query terms)"):
        raise ValueError(f"Unsupported query mode: {query_mode!r}.")
    query_stages = preprocess_query(
        query,
        remove_stop_words=remove_stop_words,
        hyphen_mode=hyphen_mode,
        normalization=normalization,
    )
    query_terms = list(dict.fromkeys(query_stages.normalized))
    if not query_terms:
        return [], query_stages, {}
    vocabulary = tuple(sorted(index))
    gram_index = (
        load_kgram_index(vocabulary)
        if any("*" in term or "?" in term for term in query_terms)
        else {}
    )
    query_term_groups = [
        (
            wildcard_matches(term, gram_index, vocabulary)
            if "*" in term or "?" in term
            else (term,)
        )
        for term in query_terms
    ]
    wildcard_expansions = {
        term: group
        for term, group in zip(query_terms, query_term_groups)
        if "*" in term or "?" in term
    }
    matching_terms: dict[str, set[str]] = {}
    matched_query_groups: dict[str, set[int]] = {}
    for group_index, terms in enumerate(query_term_groups):
        for term in terms:
            for document_id in index.get(term, ()):
                matching_terms.setdefault(document_id, set()).add(term)
                matched_query_groups.setdefault(document_id, set()).add(group_index)
    if query_mode == "AND (all query terms)":
        matching_terms = {
            document_id: terms
            for document_id, terms in matching_terms.items()
            if len(matched_query_groups[document_id]) == len(query_terms)
        }
    documents_by_id = {document.document_id: document for document in documents}
    results = [
        SearchResult(
            document_id=document_id,
            title=documents_by_id[document_id].title,
            collection=documents_by_id[document_id].collection,
            score=len(terms),
            matched_terms=tuple(sorted(terms)),
        )
        for document_id, terms in matching_terms.items()
    ]
    results.sort(
        key=lambda result: (
            -result.score,
            result.title.casefold(),
            result.document_id,
        )
    )
    return results, query_stages, wildcard_expansions


def build_phrase_indexes(
    documents: list[Document],
    *,
    hyphen_mode: HyphenMode,
) -> tuple[BiwordIndex, PositionalIndex]:
    biword_postings: dict[tuple[str, str], set[str]] = {}
    positional_postings: dict[str, dict[str, list[int]]] = {}
    for document in documents:
        terms = [term.lower() for term in tokenize(document.text, hyphen_mode)]
        for position, term in enumerate(terms):
            positional_postings.setdefault(term, {}).setdefault(
                document.document_id, []
            ).append(position)
        for position in range(len(terms) - 1):
            pair = (terms[position], terms[position + 1])
            biword_postings.setdefault(pair, set()).add(document.document_id)
    sorted_biwords = {
        pair: tuple(sorted(document_ids))
        for pair, document_ids in sorted(biword_postings.items())
    }
    sorted_positions = {
        term: {
            document_id: tuple(positions)
            for document_id, positions in sorted(document_positions.items())
        }
        for term, document_positions in sorted(positional_postings.items())
    }
    return sorted_biwords, sorted_positions


def _phrase_terms(phrase: str, hyphen_mode: HyphenMode) -> list[str]:
    terms = [term.lower() for term in tokenize(phrase, hyphen_mode)]
    if len(terms) < 2:
        raise ValueError("Phrase queries must contain at least two terms.")
    return terms


def search_biword_phrase(
    phrase: str,
    index: BiwordIndex,
    *,
    hyphen_mode: HyphenMode,
) -> tuple[str, ...]:
    terms = _phrase_terms(phrase, hyphen_mode)
    pair_postings = [
        set(index.get((left, right), ()))
        for left, right in zip(terms, terms[1:])
    ]
    if any(not postings for postings in pair_postings):
        return ()
    return tuple(sorted(set.intersection(*pair_postings)))


def search_positional_phrase(
    phrase: str,
    index: PositionalIndex,
    *,
    hyphen_mode: HyphenMode,
) -> tuple[str, ...]:
    terms = _phrase_terms(phrase, hyphen_mode)
    candidate_ids = set(index.get(terms[0], {}))
    for term in terms[1:]:
        candidate_ids.intersection_update(index.get(term, {}))
    matches = []
    for document_id in candidate_ids:
        starts = set(index[terms[0]][document_id])
        for offset, term in enumerate(terms[1:], start=1):
            starts.intersection_update(
                position - offset
                for position in index[term][document_id]
            )
        if starts:
            matches.append(document_id)
    return tuple(sorted(matches))


def find_biword_false_positive(
    documents: list[Document],
    biword_index: BiwordIndex,
    positional_index: PositionalIndex,
    *,
    hyphen_mode: HyphenMode,
) -> tuple[str, str] | None:
    checked_phrases: set[tuple[str, str, str]] = set()
    for document in documents:
        terms = [term.lower() for term in tokenize(document.text, hyphen_mode)]
        for position in range(len(terms) - 2):
            phrase_terms = tuple(terms[position : position + 3])
            if phrase_terms in checked_phrases:
                continue
            checked_phrases.add(phrase_terms)
            candidates = set(
                biword_index.get((phrase_terms[0], phrase_terms[1]), ())
            )
            candidates.intersection_update(
                biword_index.get((phrase_terms[1], phrase_terms[2]), ())
            )
            for document_id in sorted(candidates):
                starts = set(
                    positional_index.get(phrase_terms[0], {}).get(document_id, ())
                )
                starts.intersection_update(
                    position - 1
                    for position in positional_index.get(phrase_terms[1], {}).get(
                        document_id, ()
                    )
                )
                starts.intersection_update(
                    position - 2
                    for position in positional_index.get(phrase_terms[2], {}).get(
                        document_id, ()
                    )
                )
                if not starts:
                    return " ".join(phrase_terms), document_id
    return None


@dataclass(slots=True)
class BSTNode:
    key: str
    value: tuple[str, ...]
    left: BSTNode | None = None
    right: BSTNode | None = None


class BinarySearchTree:
    def __init__(self) -> None:
        self.root: BSTNode | None = None
        self.size = 0

    def insert(self, key: str, value: tuple[str, ...]) -> None:
        if self.root is None:
            self.root = BSTNode(key, value)
            self.size = 1
            return
        node = self.root
        while True:
            if key == node.key:
                node.value = value
                return
            if key < node.key:
                if node.left is None:
                    node.left = BSTNode(key, value)
                    self.size += 1
                    return
                node = node.left
            else:
                if node.right is None:
                    node.right = BSTNode(key, value)
                    self.size += 1
                    return
                node = node.right

    def locate(self, key: str) -> BSTNode | None:
        node = self.root
        while node is not None:
            if key == node.key:
                return node
            node = node.left if key < node.key else node.right
        return None


@dataclass(slots=True)
class BTreeNode:
    leaf: bool = True
    keys: list[str] = field(default_factory=list)
    values: list[tuple[str, ...]] = field(default_factory=list)
    children: list[BTreeNode] = field(default_factory=list)


class BTree:
    """B-tree order is the maximum number of children per node."""

    def __init__(self, order: int = 8) -> None:
        if order < 4 or order % 2:
            raise ValueError("B-tree order must be an even integer of at least 4.")
        self.order = order
        self.minimum_degree = order // 2
        self.root = BTreeNode()
        self.size = 0

    def locate(self, key: str) -> tuple[BTreeNode, int] | None:
        node = self.root
        while True:
            position = 0
            while position < len(node.keys) and key > node.keys[position]:
                position += 1
            if position < len(node.keys) and key == node.keys[position]:
                return node, position
            if node.leaf:
                return None
            node = node.children[position]

    def insert(self, key: str, value: tuple[str, ...]) -> None:
        existing = self.locate(key)
        if existing is not None:
            node, position = existing
            node.values[position] = value
            return
        if len(self.root.keys) == self.order - 1:
            new_root = BTreeNode(leaf=False, children=[self.root])
            self._split_child(new_root, 0)
            self.root = new_root
        self._insert_nonfull(self.root, key, value)
        self.size += 1

    def _split_child(self, parent: BTreeNode, child_position: int) -> None:
        degree = self.minimum_degree
        full_child = parent.children[child_position]
        middle = degree - 1
        right_child = BTreeNode(leaf=full_child.leaf)
        median_key = full_child.keys[middle]
        median_value = full_child.values[middle]
        right_child.keys = full_child.keys[degree:]
        right_child.values = full_child.values[degree:]
        full_child.keys = full_child.keys[:middle]
        full_child.values = full_child.values[:middle]
        if not full_child.leaf:
            right_child.children = full_child.children[degree:]
            full_child.children = full_child.children[:degree]
        parent.keys.insert(child_position, median_key)
        parent.values.insert(child_position, median_value)
        parent.children.insert(child_position + 1, right_child)

    def _insert_nonfull(
        self,
        node: BTreeNode,
        key: str,
        value: tuple[str, ...],
    ) -> None:
        position = 0
        while position < len(node.keys) and key > node.keys[position]:
            position += 1
        if node.leaf:
            node.keys.insert(position, key)
            node.values.insert(position, value)
            return
        if len(node.children[position].keys) == self.order - 1:
            self._split_child(node, position)
            if key > node.keys[position]:
                position += 1
        self._insert_nonfull(node.children[position], key, value)


def build_dictionary_structures(
    index: Mapping[str, tuple[str, ...]],
    *,
    btree_order: int = 8,
    seed: int = 36,
) -> tuple[BinarySearchTree, BTree]:
    bst = BinarySearchTree()
    btree = BTree(order=btree_order)
    terms = list(index)
    random.Random(seed).shuffle(terms)
    for term in terms:
        bst.insert(term, index[term])
        btree.insert(term, index[term])
    return bst, btree


def _timing_samples_us(
    operation: Callable[[str], object],
    queries: list[str],
    *,
    repetitions: int,
    warmups: int,
    timed_runs: int,
) -> list[float]:
    for _ in range(warmups):
        for query in queries:
            operation(query)
    samples = []
    for _ in range(timed_runs):
        started = perf_counter_ns()
        for _ in range(repetitions):
            for query in queries:
                operation(query)
        elapsed_ns = perf_counter_ns() - started
        samples.append(elapsed_ns / (repetitions * len(queries)) / 1_000)
    return samples


def benchmark_dictionary_search(
    bst: BinarySearchTree,
    btree: BTree,
    present_queries: list[str],
    absent_queries: list[str],
    documents_by_id: Mapping[str, Document],
    *,
    repetitions: int = 100,
    warmups: int = 3,
    timed_runs: int = 7,
    bst_insertion_order: str = "sorted vocabulary shuffled with seed 36",
) -> list[dict[str, str | int | float | None]]:
    if not present_queries or not absent_queries:
        raise ValueError("Present and absent query sets must both be nonempty.")
    if repetitions < 1 or warmups < 0 or timed_runs < 2:
        raise ValueError(
            "Repetitions must be positive, warmups nonnegative, "
            "and timed runs at least two."
        )
    if set(present_queries) & set(absent_queries):
        raise ValueError("Present and absent query sets must be disjoint.")
    if any(
        bst.locate(query) is None or btree.locate(query) is None
        for query in present_queries
    ):
        raise ValueError("Every present query must exist in both dictionaries.")
    if any(
        bst.locate(query) is not None or btree.locate(query) is not None
        for query in absent_queries
    ):
        raise ValueError("Every absent query must be missing from both dictionaries.")

    def retrieve_bst(query: str) -> list[Document]:
        node = bst.locate(query)
        return (
            [documents_by_id[document_id] for document_id in node.value]
            if node is not None
            else []
        )

    def retrieve_btree(query: str) -> list[Document]:
        handle = btree.locate(query)
        if handle is None:
            return []
        node, position = handle
        return [
            documents_by_id[document_id]
            for document_id in node.values[position]
        ]

    rows = []
    for name, lookup, retrieve in (
        ("BST", bst.locate, retrieve_bst),
        (f"B-tree (order {btree.order})", btree.locate, retrieve_btree),
    ):
        for query_set, queries in (
            ("Present", present_queries),
            ("Absent", absent_queries),
        ):
            lookup_samples = _timing_samples_us(
                lookup,
                queries,
                repetitions=repetitions,
                warmups=warmups,
                timed_runs=timed_runs,
            )
            retrieval_samples = (
                _timing_samples_us(
                    retrieve,
                    queries,
                    repetitions=repetitions,
                    warmups=warmups,
                    timed_runs=timed_runs,
                )
                if query_set == "Present"
                else []
            )
            rows.append(
                {
                    "Structure": name,
                    "Query set": query_set,
                    "Queries": len(queries),
                    "Timed runs": timed_runs,
                    "BST insertion order": bst_insertion_order,
                    "B-tree order": btree.order,
                    "Lookup median (µs/query)": round(
                        statistics.median(lookup_samples), 3
                    ),
                    "Lookup min (µs/query)": round(min(lookup_samples), 3),
                    "Lookup max (µs/query)": round(max(lookup_samples), 3),
                    "Retrieval median (µs/query)": (
                        round(statistics.median(retrieval_samples), 3)
                        if retrieval_samples
                        else None
                    ),
                    "Retrieval min (µs/query)": (
                        round(min(retrieval_samples), 3)
                        if retrieval_samples
                        else None
                    ),
                    "Retrieval max (µs/query)": (
                        round(max(retrieval_samples), 3)
                        if retrieval_samples
                        else None
                    ),
                }
            )
    return rows


_runtime_file = globals().get("__file__")
_candidate_roots = (
    [Path(_runtime_file).resolve().parent.parent] if _runtime_file else []
)
_candidate_roots.extend((Path.cwd(), *Path.cwd().parents))
REPOSITORY_ROOT = next(
    (root for root in _candidate_roots if (root / "data" / "manifest.csv").is_file()),
    None,
)
if REPOSITORY_ROOT is None:
    raise FileNotFoundError(
        "Could not locate data/manifest.csv from the app or repository root."
    )
DATA_DIR = REPOSITORY_ROOT / "data"
MANIFEST_PATH = DATA_DIR / "manifest.csv"
EXPERIMENT_CONFIG_PATH = DATA_DIR / "experiment_config.json"


def load_experiment_config() -> dict[str, Any]:
    try:
        with EXPERIMENT_CONFIG_PATH.open(encoding="utf-8") as stream:
            config = json.load(stream)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"Unable to read experiment configuration {EXPERIMENT_CONFIG_PATH}: {error}"
        ) from error
    if not isinstance(config, dict):
        raise ValueError("Experiment configuration must be a JSON object.")
    return config


EXPERIMENT_CONFIG = load_experiment_config()


class UploadedFileProtocol(Protocol):
    name: str

    def getvalue(self) -> bytes: ...


@st.cache_data(show_spinner="Loading and extracting the repository corpus...")
def load_repository_corpus() -> list[Document]:
    return load_manifest_documents(MANIFEST_PATH)


@st.cache_data(show_spinner="Building phrase indexes...")
def load_phrase_analysis(
    documents: list[Document],
    hyphen_mode: HyphenMode,
) -> tuple[BiwordIndex, PositionalIndex, tuple[str, str] | None]:
    biword_index, positional_index = build_phrase_indexes(
        documents,
        hyphen_mode=hyphen_mode,
    )
    false_positive = find_biword_false_positive(
        documents,
        biword_index,
        positional_index,
        hyphen_mode=hyphen_mode,
    )
    return biword_index, positional_index, false_positive


@st.cache_data(show_spinner="Building and benchmarking BST and B-tree...")
def load_dictionary_benchmark(
    index: dict[str, tuple[str, ...]],
    documents: list[Document],
) -> tuple[list[dict[str, str | int | float | None]], list[str], list[str]]:
    if len(index) < 2:
        raise ValueError("At least two indexed terms are needed for the benchmark.")
    bst, btree = build_dictionary_structures(index, btree_order=8, seed=36)
    terms = sorted(
        term
        for term in index
        if len(term) >= 3 and term.isalpha()
    )
    if len(terms) < 2:
        raise ValueError("At least two meaningful alphabetic terms are needed.")
    query_count = min(32, len(terms))
    present_queries = [
        terms[round(position * (len(terms) - 1) / (query_count - 1))]
        for position in range(query_count)
    ]
    absent_queries = [
        f"__absent_dictionary_term_{number}__" for number in range(query_count)
    ]
    rows = benchmark_dictionary_search(
        bst,
        btree,
        present_queries,
        absent_queries,
        {document.document_id: document for document in documents},
    )
    return rows, present_queries, absent_queries


def uploaded_documents(
    uploaded_files: list[UploadedFileProtocol],
) -> tuple[list[Document], list[str]]:
    documents: list[Document] = []
    errors: list[str] = []
    for number, uploaded_file in enumerate(uploaded_files, start=1):
        try:
            text = extract_text(uploaded_file.name, uploaded_file.getvalue())
        except DocumentLoadError as error:
            errors.append(str(error))
            continue
        documents.append(
            Document(
                document_id=f"UPLOAD-{number:03}",
                title=Path(uploaded_file.name).stem.replace("_", " "),
                collection="Uploaded",
                source_url="",
                format=Path(uploaded_file.name).suffix[1:].upper(),
                filename=uploaded_file.name,
                text=text,
            )
        )
    return documents, errors


@st.cache_data(show_spinner="Comparing stemming and lemmatization...")
def evaluate_preprocessing_methods(
    documents: list[Document],
) -> tuple[list[dict[str, str | float | int]], list[dict[str, str | float | int]], str]:
    queries = EXPERIMENT_CONFIG.get("evaluation_queries", [])
    document_ids = {document.document_id for document in documents}
    if not queries or any(
        not set(query["relevant_document_ids"]).issubset(document_ids)
        for query in queries
    ):
        raise ValueError(
            "The fixed relevance judgments apply only to the complete repository corpus."
        )

    def metric_row(
        method_label: str,
        normalization_method: Normalization,
        *,
        remove_stop_words: bool,
    ) -> dict[str, str | float | int]:
        index, _ = build_inverted_index(
            documents,
            remove_stop_words=remove_stop_words,
            hyphen_mode="Split hyphenated words",
            normalization=normalization_method,
        )
        precision_at_5 = []
        average_precisions = []
        for judgment in queries:
            query = str(judgment["query"])
            relevant_ids = set(judgment["relevant_document_ids"])
            results, _, _ = search_documents(
                query,
                documents,
                index,
                remove_stop_words=remove_stop_words,
                hyphen_mode="Split hyphenated words",
                normalization=normalization_method,
                query_mode="OR (any query term)",
            )
            ranked_ids = [result.document_id for result in results]
            precision_at_5.append(
                sum(document_id in relevant_ids for document_id in ranked_ids[:5])
                / 5
            )
            relevant_ranks = [
                rank
                for rank, document_id in enumerate(ranked_ids, start=1)
                if document_id in relevant_ids
            ]
            average_precisions.append(
                sum(
                    sum(document_id in relevant_ids for document_id in ranked_ids[:rank])
                    / rank
                    for rank in relevant_ranks
                )
                / len(relevant_ids)
            )
        return {
            "Method": method_label,
            "Queries": len(queries),
            "Precision@5": round(sum(precision_at_5) / len(precision_at_5), 3),
            "MAP": round(sum(average_precisions) / len(average_precisions), 3),
        }

    normalization_rows = [
        metric_row(method, method, remove_stop_words=True)
        for method in (
            "None",
            "Porter stemming",
            "WordNet lemmatization",
        )
    ]
    stop_word_rows = [
        metric_row("Disabled", "None", remove_stop_words=False),
        metric_row("Enabled", "None", remove_stop_words=True),
    ]
    best_method = max(normalization_rows, key=lambda row: float(row["MAP"]))
    inference = (
        f"{best_method['Method']} had the highest MAP on this fixed "
        f"{len(queries)}-query judgment set. This corpus-specific result does not "
        "establish a universal winner."
    )
    return normalization_rows, stop_word_rows, inference


def term_kgrams(term: str, k: int = 3) -> tuple[str, ...]:
    if k < 1:
        raise ValueError("K-gram size must be a positive integer.")
    normalized = term.casefold()
    if not normalized:
        raise ValueError("A term is required to generate k-grams.")
    padded = "^" * (k - 1) + normalized + "$" * (k - 1)
    return tuple(
        padded[position : position + k]
        for position in range(len(padded) - k + 1)
    )


def build_kgram_index(terms: tuple[str, ...], k: int = 3) -> dict[str, tuple[str, ...]]:
    postings: dict[str, set[str]] = {}
    for term in sorted({term.casefold() for term in terms}):
        for gram in set(term_kgrams(term, k=k)):
            postings.setdefault(gram, set()).add(term)
    return {
        gram: tuple(sorted(indexed_terms))
        for gram, indexed_terms in sorted(postings.items())
    }


@st.cache_data(show_spinner="Building the k-gram index...")
def load_kgram_index(terms: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    return build_kgram_index(terms)


def kgram_candidates(
    query: str,
    gram_index: Mapping[str, tuple[str, ...]],
    vocabulary: tuple[str, ...] | None = None,
    *,
    max_distance: int = 2,
) -> tuple[str, ...]:
    query_grams = set(term_kgrams(query))
    overlap_counts: Counter[str] = Counter()
    for gram in query_grams:
        overlap_counts.update(gram_index.get(gram, ()))
    minimum_overlap = max(1, math.ceil(len(query_grams) * 0.4))
    candidates = {
        term for term, overlap in overlap_counts.items()
        if overlap >= minimum_overlap and abs(len(query) - len(term)) <= max_distance
    }
    if vocabulary is not None and len(candidates) < 8 and len(query_grams) < 4:
        candidates.update(
            term for term in vocabulary if abs(len(query) - len(term)) == 1
        )
    return tuple(sorted(candidates))


def levenshtein_distance(left: str, right: str) -> int:
    left = left.casefold()
    right = right.casefold()
    if len(left) < len(right):
        left, right = right, left
    previous_row = list(range(len(right) + 1))
    for left_position, left_character in enumerate(left, start=1):
        current_row = [left_position]
        for right_position, right_character in enumerate(right, start=1):
            current_row.append(
                min(
                    current_row[right_position - 1] + 1,
                    previous_row[right_position] + 1,
                    previous_row[right_position - 1]
                    + (left_character != right_character),
                )
            )
        previous_row = current_row
    return previous_row[-1]


def spelling_suggestions(
    query: str,
    gram_index: Mapping[str, tuple[str, ...]],
    postings: Mapping[str, tuple[str, ...]],
    *,
    max_distance: int = 2,
    limit: int = 8,
) -> list[dict[str, str | int]]:
    normalized_query = query.casefold()
    candidate_terms = kgram_candidates(
        normalized_query,
        gram_index,
        tuple(postings),
        max_distance=max_distance,
    )
    return rank_spelling_candidates(
        normalized_query,
        candidate_terms,
        postings,
        max_distance=max_distance,
        limit=limit,
    )


def rank_spelling_candidates(
    query: str,
    candidates: tuple[str, ...],
    postings: Mapping[str, tuple[str, ...]],
    *,
    max_distance: int = 2,
    limit: int = 8,
) -> list[dict[str, str | int]]:
    suggestions = []
    for candidate in candidates:
        if candidate not in postings or abs(len(query) - len(candidate)) > max_distance:
            continue
        distance = levenshtein_distance(query, candidate)
        if distance <= max_distance:
            suggestions.append(
                {
                    "Suggested term": candidate,
                    "Edit distance": distance,
                    "Document frequency": len(postings[candidate]),
                }
            )
    suggestions.sort(
        key=lambda row: (
            int(row["Edit distance"]),
            -int(row["Document frequency"]),
            str(row["Suggested term"]),
        )
    )
    return suggestions[:limit]


def evaluate_spelling_corrections(
    postings: Mapping[str, tuple[str, ...]],
    gram_index: Mapping[str, tuple[str, ...]],
    *,
    normalization: Normalization = "None",
) -> list[dict[str, str | int | None]]:
    vocabulary = tuple(sorted(postings))
    result_rows = []
    for case in EXPERIMENT_CONFIG.get("spelling_typos", []):
        typo = str(case["typo"])
        expected = str(case["correct_term"])
        edit_type = str(case["edit_type"])
        if edit_type == "transposition":
            is_single_edit = (
                len(typo) == len(expected)
                and sum(left != right for left, right in zip(typo, expected)) == 2
                and any(
                    typo[position] == expected[position + 1]
                    and typo[position + 1] == expected[position]
                    for position in range(len(typo) - 1)
                )
            )
        else:
            is_single_edit = levenshtein_distance(typo, expected) == 1
        normalized_typo = normalize_tokens([typo], normalization)[0]
        normalized_expected = normalize_tokens([expected], normalization)[0]
        if normalized_expected not in postings or not is_single_edit:
            raise ValueError(f"Invalid spelling test case: {typo!r} -> {expected!r}.")
        filtered_candidates = kgram_candidates(
            normalized_typo,
            gram_index,
            vocabulary,
        )
        filtered_suggestions = rank_spelling_candidates(
            normalized_typo,
            filtered_candidates,
            postings,
        )
        baseline_suggestions = rank_spelling_candidates(
            normalized_typo,
            vocabulary,
            postings,
        )

        def rank_of_expected(
            suggestions: list[dict[str, str | int]],
        ) -> int | None:
            return next(
                (
                    rank
                    for rank, suggestion in enumerate(suggestions, start=1)
                    if suggestion["Suggested term"] == normalized_expected
                ),
                None,
            )

        result_rows.append(
            {
                "Typo": typo,
                "Edit type": edit_type,
                "Expected term": normalized_expected,
                "K-gram rank (top 8)": rank_of_expected(filtered_suggestions),
                "Vocabulary rank (top 8)": rank_of_expected(baseline_suggestions),
                "K-gram candidates checked": len(filtered_candidates),
                "Vocabulary candidates checked": len(vocabulary),
            }
        )
    return result_rows


def wildcard_matches(
    pattern: str,
    gram_index: Mapping[str, tuple[str, ...]],
    vocabulary: tuple[str, ...],
    *,
    k: int = 3,
) -> tuple[str, ...]:
    if not pattern:
        raise ValueError("A wildcard pattern is required.")
    if k < 1:
        raise ValueError("K-gram size must be a positive integer.")
    normalized_pattern = pattern.casefold()
    literals = re.split(r"[*?]", normalized_pattern)
    longest_literal = max(literals, key=len, default="")
    if len(longest_literal) >= k:
        grams = {
            longest_literal[position : position + k]
            for position in range(len(longest_literal) - k + 1)
        }
        gram_postings = [
            set(gram_index.get(gram, ()))
            for gram in sorted(grams)
        ]
        candidates = (
            gram_postings[0].intersection(*gram_postings[1:])
            if gram_postings
            else set()
        )
    else:
        candidates = {term.casefold() for term in vocabulary}
    wildcard_replacements = {"*": ".*", "?": "."}
    regex = "".join(
        wildcard_replacements.get(character, re.escape(character))
        for character in normalized_pattern
    )
    return tuple(
        sorted(
            term
            for term in candidates
            if re.fullmatch(regex, term) is not None
        )
    )

def first_hyphenated_example(documents: list[Document]) -> str | None:
    pattern = re.compile(r"[A-Za-z0-9]+[-‐‑][A-Za-z0-9]+")
    return next(
        (
            match.group(0)
            for document in documents
            for match in pattern.finditer(document.text)
        ),
        None,
    )


def mean_candidate_count(
    rows: list[dict[str, str | int | None]],
) -> float:
    if not rows:
        raise ValueError("At least one spelling evaluation row is required.")
    return statistics.mean(int(row["K-gram candidates checked"]) for row in rows)


def timing_conclusion(
    label: str,
    left: Mapping[str, str | int | float | None],
    right: Mapping[str, str | int | float | None],
    median_key: str,
    minimum_key: str,
    maximum_key: str,
) -> str:
    left_median = float(left[median_key])
    right_median = float(right[median_key])
    winner = "BST" if left_median < right_median else "B-tree"
    ranges_overlap = max(
        float(left[minimum_key]), float(right[minimum_key])
    ) <= min(float(left[maximum_key]), float(right[maximum_key]))
    if left_median == right_median:
        return f"{label} medians tied at the displayed precision."
    if ranges_overlap:
        return (
            f"{winner} had the lower median {label}, but observed run "
            "ranges overlap, so the difference is inconclusive."
        )
    return f"{winner} had lower median {label}; the observed ranges did not overlap."


def token_preview(tokens: list[str], limit: int = 80) -> str:
    preview = " ".join(tokens[:limit])
    if len(tokens) > limit:
        preview += f"\n... ({len(tokens) - limit} more tokens)"
    return preview or "(no tokens)"


def main() -> None:
    st.set_page_config(
        page_title="Sherlock Holmes Information Retrieval Lab",
        page_icon="🔎",
        layout="wide",
    )
    st.markdown(
        """
        <style>
        [data-testid="stAppViewContainer"] {
            background: linear-gradient(145deg, #f7f9ff 0%, #fff8f1 100%);
        }
        [data-testid="stHeader"] { background: transparent; }
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #14213d 0%, #215c78 58%, #4b3b78 100%);
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] h1,
        [data-testid="stSidebar"] h2,
        [data-testid="stSidebar"] h3 {
            color: #f7f9ff;
        }
        .ir-hero {
            padding: 1.5rem 1.8rem;
            border-radius: 22px;
            margin: 0 0 1.2rem;
            color: #ffffff;
            background: linear-gradient(115deg, #14213d 0%, #176b87 54%, #7353a6 100%);
            box-shadow: 0 12px 30px rgba(20, 33, 61, .16);
        }
        .ir-hero .eyebrow {
            color: #ffd166;
            font-size: .78rem;
            font-weight: 800;
            letter-spacing: .12em;
            text-transform: uppercase;
        }
        .ir-hero h1 {
            color: #ffffff;
            margin: .25rem 0 .35rem;
            font-size: clamp(1.7rem, 3vw, 2.45rem);
        }
        .ir-hero p { color: #edf5ff; margin: 0; }
        [data-testid="stMetric"] {
            background: #ffffff;
            border: 1px solid #e3eaf5;
            border-radius: 16px;
            padding: .8rem 1rem;
            box-shadow: 0 5px 16px rgba(20, 33, 61, .06);
        }
        [data-testid="stTabs"] [role="tab"] {
            border-radius: 12px 12px 0 0;
            margin-right: .25rem;
            font-weight: 700;
        }
        [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
            color: #ffffff !important;
            background: #e85d75 !important;
        }
        [data-testid="stForm"] {
            background: #ffffff;
            border: 1px solid #e3eaf5;
            border-radius: 16px;
            padding: 1rem 1.15rem;
        }
        [data-testid="stFormSubmitButton"] button {
            background: linear-gradient(100deg, #e85d75, #f08a5d);
            color: #ffffff;
            border: 0;
            border-radius: 10px;
            font-weight: 700;
        }
        .stage-path {
            display: flex;
            flex-wrap: wrap;
            gap: .45rem;
            align-items: center;
            margin: .3rem 0 1rem;
        }
        .stage-chip {
            border-radius: 999px;
            padding: .35rem .7rem;
            background: #e8f1ff;
            color: #17365e;
            font-size: .82rem;
            font-weight: 700;
        }
        .stage-arrow { color: #e85d75; font-weight: 900; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <div class="ir-hero">
            <div class="eyebrow">Information Retrieval · Assignment 1</div>
            <h1>Sherlock Holmes Search Lab</h1>
            <p>Explore preprocessing, phrase search, dictionary benchmarks, wildcard queries, and spelling correction.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.header("Assignment controls")
        corpus_source = st.radio(
            "Choose a document collection",
            ("Repository dataset", "Upload documents"),
        )
        uploaded_files = []
        if corpus_source == "Upload documents":
            uploaded_files = st.file_uploader(
                "Upload TXT, DOCX, or PDF documents",
                type=["txt", "docx", "pdf"],
                accept_multiple_files=True,
                help="Each uploaded file is treated as one document.",
            ) or []

        remove_stop_words = st.checkbox("Remove stop words", value=True)
        hyphen_mode = st.selectbox(
            "Hyphen handling",
            ("Split hyphenated words", "Keep hyphenated words together"),
            help=(
                "Split `bald-headed` into `bald` and `headed`, or keep it as "
                "one term. Wildcard queries follow this setting."
            ),
        )
        normalization: str = st.selectbox(
            "Stemming / lemmatization",
            ("None", "Porter stemming", "WordNet lemmatization"),
        )
        query_mode: str = st.selectbox(
            "Retrieval mode",
            ("OR (any query term)", "AND (all query terms)"),
        )

    if corpus_source == "Repository dataset":
        try:
            documents = load_repository_corpus()
        except DocumentLoadError as error:
            st.error(f"Could not load the repository corpus: {error}")
            st.stop()
        load_errors: list[str] = []
    else:
        if not uploaded_files:
            st.info("Upload one or more TXT, DOCX, or PDF files to begin.")
            st.stop()
        documents, load_errors = uploaded_documents(uploaded_files)
        for error in load_errors:
            st.warning(error)
        if not documents:
            st.error("No readable documents were uploaded.")
            st.stop()

    if load_errors:
        st.warning(
            f"{len(load_errors)} uploaded file(s) could not be read and were excluded."
        )

    try:
        inverted_index, stages_by_id = build_inverted_index(
            documents,
            remove_stop_words=remove_stop_words,
            hyphen_mode=hyphen_mode,
            normalization=normalization,
        )
    except MissingLanguageDataError as error:
        st.error(str(error))
        st.stop()

    total_tokens = sum(len(stages.normalized) for stages in stages_by_id.values())
    metric_columns = st.columns(3)
    metric_columns[0].metric("Documents", len(documents))
    metric_columns[1].metric("Processed tokens", f"{total_tokens:,}")
    metric_columns[2].metric("Indexed terms", f"{len(inverted_index):,}")

    st.subheader("Search the collection")
    st.caption(
        "Use `*` for any number of characters and `?` for one character; "
        "wildcard matches expand to indexed terms and follow the sidebar's "
        "hyphen handling setting."
    )
    with st.form("search_form"):
        query = st.text_input(
            "Enter a search query",
            placeholder="e.g. Sherlock Holmes London",
        )
        submitted = st.form_submit_button("Search")

    if submitted:
        st.session_state["submitted_query"] = query.strip()
        if not st.session_state["submitted_query"]:
            st.warning("Enter at least one search term.")
    submitted_query = st.session_state.get("submitted_query", "")
    if submitted_query:
        try:
            results, query_stages, wildcard_expansions = search_documents(
                submitted_query,
                documents,
                inverted_index,
                remove_stop_words=remove_stop_words,
                hyphen_mode=hyphen_mode,
                normalization=normalization,
                query_mode=query_mode,
            )
        except MissingLanguageDataError as error:
            st.error(str(error))
            results = []
            query_stages = None
            wildcard_expansions = {}

        if query_stages is not None:
            with st.expander("Query preprocessing"):
                st.write("**Tokens:**", token_preview(query_stages.tokens))
                st.write("**Lowercased:**", token_preview(query_stages.lowercased))
                st.write(
                    "**After stop-word removal:**",
                    token_preview(query_stages.stop_words_removed),
                )
                st.write(
                    f"**Final query terms ({normalization}):**",
                    token_preview(query_stages.normalized),
                )
                for pattern, terms in wildcard_expansions.items():
                    st.write(
                        f"**Wildcard expansion for `{pattern}` "
                        f"({len(terms):,} indexed terms):**",
                        token_preview(list(terms), limit=50),
                    )

            if results:
                score_description = (
                    "distinct expanded terms found"
                    if wildcard_expansions
                    else "distinct query terms found"
                )
                st.caption(
                    f"{len(results)} matching document(s); ranking score is the "
                    f"number of {score_description}."
                )
                st.dataframe(
                    [
                        {
                            "ID": result.document_id,
                            "Title": result.title,
                            "Collection": result.collection,
                            "Score": result.score,
                            "Matched terms": ", ".join(result.matched_terms),
                        }
                        for result in results
                    ],
                    hide_index=True,
                    width="stretch",
                )
                document_by_id = {
                    document.document_id: document for document in documents
                }
                selected_result_id = st.selectbox(
                    "Inspect a result",
                    [result.document_id for result in results],
                    format_func=lambda document_id: (
                        f"{document_by_id[document_id].title} ({document_id})"
                    ),
                    key="selected_search_result",
                )
                with st.expander("Extracted text for selected result"):
                    st.text_area(
                        "Document text",
                        document_by_id[selected_result_id].text,
                        height=300,
                        label_visibility="collapsed",
                    )
            else:
                st.info(
                    "No documents matched. Check retrieval settings or use Task E "
                    "for spelling suggestions."
                )
            unmatched_terms = tuple(
                dict.fromkeys(
                    term
                    for term in query_stages.normalized
                    if "*" not in term
                    and "?" not in term
                    and term not in inverted_index
                )
            )
            if unmatched_terms:
                gram_index = load_kgram_index(tuple(sorted(inverted_index)))
                correction_rows = []
                for term in unmatched_terms:
                    correction_rows.extend(
                        {
                            "Query term": term,
                            "Suggested term": suggestion["Suggested term"],
                            "Edit distance": suggestion["Edit distance"],
                            "Documents": suggestion["Document frequency"],
                        }
                        for suggestion in spelling_suggestions(
                            term,
                            gram_index,
                            inverted_index,
                            limit=3,
                        )
                    )
                if correction_rows:
                    st.markdown("**Possible spelling corrections**")
                    st.table(correction_rows)
                    st.caption(
                        "These are suggestions, not automatic replacements. "
                        "Use Task E to retrieve documents for a correction."
                    )

    (
        documents_tab,
        preprocessing_tab,
        index_tab,
        phrase_tab,
        dictionary_tab,
        tolerant_tab,
    ) = st.tabs(
        (
            "A · Documents",
            "B · Preprocessing",
            "B · Inverted index",
            "C · Phrase queries",
            "D · BST vs B-tree",
            "E · Tolerant retrieval",
        )
    )

    with preprocessing_tab:
        st.subheader("Task B · Preprocessing stages")
        st.caption(
            "Choose a step to compare its input and output. The same document and "
            "settings are used throughout."
        )
        document_by_id = {document.document_id: document for document in documents}
        selected_document_id = st.selectbox(
            "Choose a document",
            list(document_by_id),
            format_func=lambda document_id: (
                f"{document_by_id[document_id].title} ({document_id})"
            ),
        )
        selected_document = document_by_id[selected_document_id]
        stages = stages_by_id[selected_document_id]
        st.caption(
            f"{selected_document.title} · {selected_document.collection} · "
            f"{selected_document.format}"
        )
        st.markdown(
            """
            <div class="stage-path">
                <span class="stage-chip">1 · Tokenize</span>
                <span class="stage-arrow">›</span>
                <span class="stage-chip">2 · Lowercase</span>
                <span class="stage-arrow">›</span>
                <span class="stage-chip">3 · Remove stop words</span>
                <span class="stage-arrow">›</span>
                <span class="stage-chip">4 · Normalize</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        removed_count = max(0, len(stages.lowercased) - len(stages.stop_words_removed))
        normalized_changes = sum(
            before != after
            for before, after in zip(stages.stop_words_removed, stages.normalized)
        )
        stage_cards = (
            (
                "1 · Tokenization",
                f"{len(stages.tokens):,} tokens · {hyphen_mode.lower()}",
                stages.tokens,
            ),
            (
                "2 · Lowercasing",
                f"{len(stages.lowercased):,} tokens · converted to lowercase",
                stages.lowercased,
            ),
            (
                "3 · Stop-word removal",
                (
                    f"{removed_count:,} stop-word occurrences removed · "
                    f"{len(stages.stop_words_removed):,} remain"
                    if remove_stop_words
                    else f"Disabled · {len(stages.stop_words_removed):,} tokens remain"
                ),
                stages.stop_words_removed,
            ),
            (
                f"4 · Normalization ({normalization})",
                (
                    f"{normalized_changes:,} terms changed · "
                    f"{len(stages.normalized):,} final tokens"
                ),
                stages.normalized,
            ),
        )
        stage_columns = st.columns(2)
        for stage_number, (heading, summary, tokens) in enumerate(stage_cards):
            with stage_columns[stage_number % 2].container(border=True):
                st.markdown(f"**{heading}**")
                st.caption(summary)
                st.code(token_preview(tokens, limit=22))
                with st.expander(f"Show all {len(tokens):,} tokens"):
                    st.text_area(
                        f"{heading} token sequence",
                        " ".join(tokens),
                        height=160,
                        disabled=True,
                        label_visibility="collapsed",
                        key=f"stage-output-{stage_number}-{selected_document_id}",
                    )

        with st.expander("See how hyphen handling changes tokenization"):
            hyphen_example = first_hyphenated_example(documents)
            if hyphen_example is None:
                st.info("No hyphenated terms were found in this collection.")
            else:
                st.table(
                    [
                        {
                            "Setting": "Split hyphenated words",
                            "Output": " · ".join(
                                tokenize(hyphen_example, "Split hyphenated words")
                            ),
                        },
                        {
                            "Setting": "Keep hyphenated words together",
                            "Output": " · ".join(
                                tokenize(
                                    hyphen_example,
                                    "Keep hyphenated words together",
                                )
                            ),
                        },
                    ]
                )
                st.caption(f"Current setting: {hyphen_mode}")

        with st.expander("Compare stemming and lemmatization"):
            try:
                evaluation_rows, stop_word_rows, inference = (
                    evaluate_preprocessing_methods(documents)
                )
            except MissingLanguageDataError as error:
                st.error(str(error))
            except ValueError as error:
                st.warning(str(error))
            else:
                st.markdown("**Normalization comparison**")
                st.dataframe(
                    evaluation_rows,
                    hide_index=True,
                    width="stretch",
                )
                st.info(inference)
                st.caption(
                    "Twelve fixed, independent queries use manually specified "
                    "relevant document IDs. The same judgments are used for each "
                    "method; titles are not used as queries."
                )
                st.markdown("**Stop-word removal comparison (no normalization)**")
                st.dataframe(stop_word_rows, hide_index=True, width="stretch")
                st.caption(
                    "The same query set and relevance judgments are run with stop "
                    "words enabled and disabled. Function-word-only queries become "
                    "empty when removal is enabled."
                )
                with st.expander("Queries and relevance judgments"):
                    st.dataframe(
                        [
                            {
                                "Query": judgment["query"],
                                "Relevant document IDs": ", ".join(
                                    judgment["relevant_document_ids"]
                                ),
                            }
                            for judgment in EXPERIMENT_CONFIG["evaluation_queries"]
                        ],
                        hide_index=True,
                        width="stretch",
                    )

    with index_tab:
        st.subheader("Inverted index")
        st.caption(
            "Each term maps to the document IDs containing it after the selected "
            "preprocessing steps."
        )
        filter_column, limit_column = st.columns([2, 1])
        term_filter = filter_column.text_input(
            "Filter terms", placeholder="Type a term or part of a term"
        ).casefold()
        max_rows = limit_column.slider(
            "Maximum terms to display",
            min_value=10,
            max_value=500,
            value=20,
            step=10,
        )
        index_rows = [
            {
                "Term": term,
                "Document frequency": len(document_ids),
                "Document IDs": ", ".join(document_ids),
            }
            for term, document_ids in inverted_index.items()
            if term_filter in term
        ]
        index_rows = index_rows[:max_rows]
        st.dataframe(index_rows, hide_index=True, width="stretch")
        st.caption(
            f"Showing {len(index_rows):,} term(s). "
            f"The complete index contains {len(inverted_index):,} terms."
        )

    with documents_tab:
        st.subheader("Task A · Document collection")
        st.caption(
            f"{len(documents)} documents loaded. A short preview is shown here; "
            "open the collection or a document when needed."
        )
        document_rows = [
            {
                "ID": document.document_id,
                "Title": document.title,
                "Collection": document.collection,
                "Format": document.format,
            }
            for document in documents
        ]
        st.table(document_rows[:5])
        with st.expander("Browse all document metadata"):
            st.dataframe(
                document_rows,
                hide_index=True,
                height=320,
                width="stretch",
            )
        with st.expander("Read a document"):
            document_by_id = {
                document.document_id: document for document in documents
            }
            selected_document_id = st.selectbox(
                "Choose a document",
                list(document_by_id),
                format_func=lambda document_id: (
                    f"{document_by_id[document_id].title} ({document_id})"
                ),
                key="document_viewer_id",
            )
            st.text_area(
                "Document text",
                document_by_id[selected_document_id].text,
                height=240,
                disabled=True,
                label_visibility="collapsed",
            )
        st.caption(
            "Repository documents come from `data/manifest.csv`; uploads remain "
            "in the current app session."
        )

    with phrase_tab:
        st.subheader("Biword and positional phrase retrieval")
        st.caption(
            "Phrase indexes preserve stop words and word order. The selected hyphen "
            "setting is used, but stemming and lemmatization are not applied."
        )
        biword_index, positional_index, corpus_false_positive = load_phrase_analysis(
            documents,
            hyphen_mode,
        )

        with st.expander("Biword index representation", expanded=True):
            st.caption("Each adjacent term pair maps to the document IDs containing it.")
            biword_rows = [
                {
                    "Biword": f"{left} {right}",
                    "Document frequency": len(document_ids),
                    "Document IDs": ", ".join(document_ids[:8])
                    + (", ..." if len(document_ids) > 8 else ""),
                }
                for (left, right), document_ids in sorted(
                    biword_index.items(),
                    key=lambda item: (-len(item[1]), item[0]),
                )[:6]
            ]
            st.dataframe(biword_rows, hide_index=True, width="stretch")

        with st.expander("Positional index representation", expanded=True):
            st.caption("Each term maps to document IDs and its token positions.")
            positional_rows = [
                {
                    "Term": term,
                    "Postings (document ID: positions)": "; ".join(
                        f"{document_id}: {list(positions[:8])}"
                        for document_id, positions in list(postings.items())[:4]
                    ),
                    "Document frequency": len(postings),
                }
                for term, postings in sorted(
                    positional_index.items(),
                    key=lambda item: (-len(item[1]), item[0]),
                )[:6]
            ]
            st.dataframe(positional_rows, hide_index=True, width="stretch")

        with st.form("phrase_query_form"):
            phrase_query = st.text_input(
                "Enter a phrase query",
                placeholder="Type two or more consecutive words",
            )
            phrase_submitted = st.form_submit_button("Compare phrase indexes")
        if phrase_submitted:
            st.session_state["submitted_phrase_query"] = phrase_query.strip()

        submitted_phrase = st.session_state.get("submitted_phrase_query", "")
        if submitted_phrase:
            try:
                biword_matches = search_biword_phrase(
                    submitted_phrase,
                    biword_index,
                    hyphen_mode=hyphen_mode,
                )
                positional_matches = search_positional_phrase(
                    submitted_phrase,
                    positional_index,
                    hyphen_mode=hyphen_mode,
                )
            except ValueError as error:
                st.warning(str(error))
            else:
                document_by_id = {
                    document.document_id: document for document in documents
                }
                result_columns = st.columns(2)
                for column, heading, document_ids in (
                    (result_columns[0], "Biword results", biword_matches),
                    (result_columns[1], "Positional results", positional_matches),
                ):
                    column.markdown(f"**{heading} ({len(document_ids)})**")
                    column.dataframe(
                        [
                            {
                                "ID": document_id,
                                "Title": document_by_id[document_id].title,
                                "Collection": document_by_id[document_id].collection,
                            }
                            for document_id in document_ids
                        ],
                        hide_index=True,
                        width="stretch",
                    )

                false_positive_ids = sorted(
                    set(biword_matches) - set(positional_matches)
                )
                if false_positive_ids:
                    st.warning(
                        "Biword false positive(s) for this query: "
                        + ", ".join(false_positive_ids)
                        + ". The adjacent pairs occur in these documents, but not "
                        "as one ordered, consecutive phrase."
                    )
                else:
                    st.info(
                        "This query produced no biword false positives. For phrases "
                        "of three or more terms, separate pair occurrences can still "
                        "create false positives."
                    )

        if corpus_false_positive is not None:
            example_phrase, example_document_id = corpus_false_positive
            st.warning(
                f"Corpus-derived false-positive example: `{example_phrase}` admits "
                f"{example_document_id} in the biword index, but positional matching "
                "rejects it."
            )
        st.info(
            "Inference: positional retrieval is more accurate for exact phrases "
            "because it verifies that every term occurs at the required consecutive "
            "position. A biword index stores pair membership, not each pair's location."
        )

    with dictionary_tab:
        st.subheader("BST and B-tree dictionary benchmark")
        st.caption(
            "Both structures use the same term-to-document postings from the "
            "selected preprocessing settings. B-tree order 8 means at most eight "
            "children (seven keys) per node."
        )
        try:
            benchmark_rows, present_queries, absent_queries = load_dictionary_benchmark(
                inverted_index,
                documents,
            )
        except ValueError as error:
            st.error(str(error))
            st.stop()

        st.dataframe(benchmark_rows, hide_index=True, width="stretch")
        st.caption(
            "Each value is the median across seven timed runs; min/max columns show "
            "the observed variation. Each run repeats every query 100 times after "
            "three warmups. Lookup times dictionary search only; retrieval also "
            "resolves postings. Absent queries have no postings retrieval."
        )
        present_rows = [
            row for row in benchmark_rows if row["Query set"] == "Present"
        ]
        bst_present = next(row for row in present_rows if row["Structure"] == "BST")
        btree_present = next(
            row for row in present_rows if row["Structure"].startswith("B-tree")
        )
        bst_retrieval_value = bst_present["Retrieval median (µs/query)"]
        btree_retrieval_value = btree_present["Retrieval median (µs/query)"]
        if not isinstance(bst_retrieval_value, (int, float)) or not isinstance(
            btree_retrieval_value, (int, float)
        ):
            raise RuntimeError("Present-term rows must include retrieval timings.")
        lookup_inference = timing_conclusion(
            "present-term lookup",
            bst_present,
            btree_present,
            "Lookup median (µs/query)",
            "Lookup min (µs/query)",
            "Lookup max (µs/query)",
        )
        retrieval_inference = timing_conclusion(
            "present-term retrieval",
            bst_present,
            btree_present,
            "Retrieval median (µs/query)",
            "Retrieval min (µs/query)",
            "Retrieval max (µs/query)",
        )
        st.info(
            f"Inference: {lookup_inference} {retrieval_inference} "
            "Timings remain machine- and corpus-specific."
        )
        st.caption(
            "BST insertion order: sorted vocabulary shuffled with "
            "random.Random(36). B-tree order: 8 (maximum children)."
        )
        with st.expander("Queries used in the benchmark"):
            st.write("**Present terms:**", present_queries)
            st.write("**Absent terms:**", absent_queries)

    with tolerant_tab:
        st.subheader("Task E · Tolerant retrieval")
        st.markdown("#### Spelling correction")
        st.caption(
            "Candidates need at least 40% trigram overlap and a plausible length. "
            "Very short queries use a one-character length fallback; edit distance "
            "ranks the remaining suggestions."
        )
        spelling_test_rows = evaluate_spelling_corrections(
            inverted_index,
            load_kgram_index(tuple(sorted(inverted_index))),
            normalization=normalization,
        )
        kgram_recall = sum(
            row["K-gram rank (top 8)"] is not None
            for row in spelling_test_rows
        )
        baseline_recall = sum(
            row["Vocabulary rank (top 8)"] is not None
            for row in spelling_test_rows
        )
        mean_kgram_candidates = mean_candidate_count(spelling_test_rows)
        spelling_metrics = st.columns(3)
        spelling_metrics[0].metric(
            "K-gram correct in top 8",
            f"{kgram_recall}/{len(spelling_test_rows)}",
        )
        spelling_metrics[1].metric(
            "Vocabulary baseline",
            f"{baseline_recall}/{len(spelling_test_rows)}",
        )
        spelling_metrics[2].metric(
            "Mean candidates checked",
            f"{mean_kgram_candidates:,.1f}",
            help=f"Vocabulary baseline checks all {len(inverted_index):,} terms per typo.",
        )
        with st.expander("Fixed typo-set evaluation"):
            st.dataframe(spelling_test_rows, hide_index=True, width="stretch")
            st.caption(
                "The selected normalization is applied to typo and expected terms. "
                "The set contains single-character substitutions, insertions, "
                "deletions, and transpositions. The vocabulary-wide baseline checks "
                "every indexed term; both methods rank the same top-eight suggestions."
            )
        st.caption("Try the corpus-derived typo `crtainly` to find `certainly`.")
        with st.form("spelling_tolerance_form"):
            spelling_query = st.text_input(
                "Enter one imperfect term",
                value="crtainly",
                help="Enter one word. The current preprocessing settings are applied.",
            )
            spelling_submitted = st.form_submit_button("Suggest and retrieve")
        if spelling_submitted:
            st.session_state["submitted_spelling_query"] = spelling_query.strip()

        submitted_spelling_query = st.session_state.get(
            "submitted_spelling_query", ""
        )
        if submitted_spelling_query:
            try:
                query_stages = preprocess_text(
                    submitted_spelling_query,
                    remove_stop_words=remove_stop_words,
                    hyphen_mode=hyphen_mode,
                    normalization=normalization,
                )
            except MissingLanguageDataError as error:
                st.error(str(error))
            else:
                if len(query_stages.normalized) != 1:
                    st.warning("Enter exactly one non-stop-word term.")
                else:
                    normalized_query = query_stages.normalized[0]
                    kgram_index = load_kgram_index(tuple(sorted(inverted_index)))
                    candidates = kgram_candidates(
                        normalized_query,
                        kgram_index,
                        tuple(inverted_index),
                    )
                    suggestions = spelling_suggestions(
                        normalized_query,
                        kgram_index,
                        inverted_index,
                    )
                    count_columns = st.columns(3)
                    count_columns[0].metric(
                        "Exact match",
                        "Yes" if normalized_query in inverted_index else "No",
                    )
                    count_columns[1].metric(
                        "K-gram candidates",
                        f"{len(candidates):,} / {len(inverted_index):,}",
                    )
                    count_columns[2].metric("Suggestions", len(suggestions))

                    selected_term = normalized_query
                    if normalized_query in inverted_index:
                        st.success(
                            f"`{submitted_spelling_query}` already matches "
                            f"`{normalized_query}` in the index."
                        )
                    elif suggestions:
                        suggestion_rows = [
                            {
                                "Suggested term": suggestion["Suggested term"],
                                "Edit distance": suggestion["Edit distance"],
                                "Documents retrieved": int(
                                    suggestion["Document frequency"]
                                ),
                            }
                            for suggestion in suggestions
                        ]
                        st.table(suggestion_rows)
                        selected_term = str(suggestions[0]["Suggested term"])
                        st.info(
                            f"Best suggestion: `{selected_term}` "
                            f"(edit distance {suggestions[0]['Edit distance']})."
                        )
                    else:
                        st.warning(
                            "No indexed spelling candidates were found within "
                            "two edits."
                        )
                        selected_term = ""

                    if selected_term:
                        document_by_id = {
                            document.document_id: document
                            for document in documents
                        }
                        matched_documents = inverted_index[selected_term]
                        st.markdown(
                            f"**Documents retrieved for `{selected_term}` "
                            f"({len(matched_documents):,})**"
                        )
                        st.table(
                            [
                                {
                                    "ID": document_id,
                                    "Title": document_by_id[document_id].title,
                                    "Collection": document_by_id[
                                        document_id
                                    ].collection,
                                }
                                for document_id in matched_documents[:10]
                            ]
                        )
                        if len(matched_documents) > 10:
                            st.caption(
                                f"Showing 10 of {len(matched_documents):,} "
                                "matching documents."
                            )
                    st.info(
                        "Inference: k-gram filtering reduces the candidate "
                        "vocabulary before edit-distance ranking. A close spelling "
                        "can still be ambiguous, so check the suggested term."
                    )

        st.divider()
        st.markdown("#### Wildcard queries")
        st.caption(
            "`*` matches any number of characters and `?` matches one character. "
            "A literal segment of at least three characters filters candidates "
            "through the k-gram index."
        )
        with st.form("wildcard_query_form"):
            wildcard_query = st.text_input(
                "Enter a wildcard pattern",
                value="yea*s",
                help="Example: yea*s matches terms such as years and year's.",
            )
            wildcard_submitted = st.form_submit_button("Run wildcard search")
        if wildcard_submitted:
            st.session_state["submitted_wildcard_query"] = wildcard_query.strip()

        submitted_wildcard_query = st.session_state.get(
            "submitted_wildcard_query", ""
        )
        if submitted_wildcard_query:
            wildcard_index = load_kgram_index(tuple(sorted(inverted_index)))
            try:
                matched_terms = wildcard_matches(
                    submitted_wildcard_query,
                    wildcard_index,
                    tuple(sorted(inverted_index)),
                )
            except ValueError as error:
                st.warning(str(error))
            else:
                if not matched_terms:
                    st.info("No indexed terms matched this wildcard pattern.")
                else:
                    matched_document_ids = sorted(
                        {
                            document_id
                            for term in matched_terms
                            for document_id in inverted_index[term]
                        }
                    )
                    match_columns = st.columns(2)
                    match_columns[0].metric("Matched terms", len(matched_terms))
                    match_columns[1].metric(
                        "Retrieved documents",
                        len(matched_document_ids),
                    )
                    st.markdown("**Matching vocabulary terms**")
                    term_rows = [
                        {
                            "Term": term,
                            "Documents": len(inverted_index[term]),
                        }
                        for term in matched_terms
                    ]
                    if len(term_rows) <= 50:
                        st.table(term_rows)
                    else:
                        st.table(term_rows[:10])
                        with st.expander(
                            f"View all {len(term_rows):,} matching terms"
                        ):
                            st.dataframe(
                                term_rows,
                                hide_index=True,
                                width="stretch",
                            )
                        st.caption(
                            f"Showing 10 of {len(term_rows):,} matching "
                            "vocabulary terms."
                        )
                    st.caption(
                        "Retrieved documents are the union (OR) of postings "
                        "for all matching terms."
                    )
                    document_by_id = {
                        document.document_id: document
                        for document in documents
                    }
                    st.markdown("**Retrieved documents**")
                    st.table(
                        [
                            {
                                "ID": document_id,
                                "Title": document_by_id[document_id].title,
                                "Collection": document_by_id[
                                    document_id
                                ].collection,
                            }
                            for document_id in matched_document_ids[:10]
                        ]
                    )
                    if len(matched_document_ids) > 10:
                        st.caption(
                            f"Showing 10 of {len(matched_document_ids):,} "
                            "matching documents."
                        )

if __name__ == "__main__":
    main()
