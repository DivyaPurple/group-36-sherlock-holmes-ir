from __future__ import annotations

from pathlib import Path
from typing import Protocol

import streamlit as st

from ir_workflow import (
    Document,
    DocumentLoadError,
    MissingLanguageDataError,
    Normalization,
    QueryMode,
    build_inverted_index,
    extract_text,
    load_manifest_documents,
    search_documents,
)

DATA_DIR = Path(__file__).resolve().parent / "data"
MANIFEST_PATH = DATA_DIR / "manifest.csv"


class UploadedFileProtocol(Protocol):
    name: str

    def getvalue(self) -> bytes: ...


@st.cache_data(show_spinner="Loading and extracting the repository corpus...")
def load_repository_corpus() -> list[Document]:
    return load_manifest_documents(MANIFEST_PATH)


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


def token_preview(tokens: list[str], limit: int = 80) -> str:
    preview = " ".join(tokens[:limit])
    if len(tokens) > limit:
        preview += f"\n... ({len(tokens) - limit} more tokens)"
    return preview or "(no tokens)"


def main() -> None:
    st.set_page_config(
        page_title="Sherlock Holmes Information Retrieval Lab",
        layout="wide",
    )
    st.title("Sherlock Holmes Information Retrieval Lab")
    st.caption(
        "Explore document ingestion, text preprocessing, inverted indexing, and search "
        "across the corpus."
    )

    with st.sidebar:
        st.header("Corpus and methods")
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
            help="For example, split `well-known` into two terms or keep it as one.",
        )
        normalization: Normalization = st.selectbox(
            "Stemming / lemmatization",
            ("None", "Porter stemming", "WordNet lemmatization"),
        )
        query_mode: QueryMode = st.selectbox(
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
            results, query_stages = search_documents(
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

            if results:
                st.caption(
                    f"{len(results)} matching document(s); ranking score is the "
                    "number of distinct query terms found."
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
                    "No documents matched. Try OR retrieval, turn off stop-word "
                    "removal, or check the spelling."
                )

    preprocessing_tab, index_tab, documents_tab = st.tabs(
        ("Preprocessing", "Inverted index", "Documents")
    )

    with preprocessing_tab:
        st.subheader("Inspect preprocessing stages")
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
            f"{selected_document.collection} · {selected_document.format} · "
            f"{len(stages.tokens):,} tokens before preprocessing"
        )
        stage_columns = st.columns(2)
        stage_columns[0].markdown("**Tokenization (original case)**")
        stage_columns[0].code(token_preview(stages.tokens))
        stage_columns[0].markdown("**Lowercasing**")
        stage_columns[0].code(token_preview(stages.lowercased))
        stop_word_label = (
            "After stop-word removal"
            if remove_stop_words
            else "Stop-word stage (disabled)"
        )
        stage_columns[1].markdown(f"**{stop_word_label}**")
        stage_columns[1].code(token_preview(stages.stop_words_removed))
        stage_columns[1].markdown(f"**Final terms ({normalization})**")
        stage_columns[1].code(token_preview(stages.normalized))
        with st.expander("View the selected document's extracted text"):
            st.text_area(
                "Extracted text",
                selected_document.text,
                height=300,
                label_visibility="collapsed",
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
            value=100,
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
        st.subheader("Documents in the selected collection")
        st.dataframe(
            [
                {
                    "ID": document.document_id,
                    "Title": document.title,
                    "Collection": document.collection,
                    "Format": document.format,
                    "Extracted characters": len(document.text),
                }
                for document in documents
            ],
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "The repository dataset is loaded from `data/manifest.csv`. Uploaded "
            "collections remain in the current app session and are not written to disk."
        )


if __name__ == "__main__":
    main()
