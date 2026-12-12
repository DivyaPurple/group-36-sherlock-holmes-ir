from __future__ import annotations

import json
import sys
import types
from pathlib import Path
from typing import Any

import streamlit as st

NOTEBOOK_PATH = Path(__file__).with_name("IrAssignment1.ipynb")
BACKEND_CELL_TAG = "streamlit-runtime"


def _load_notebook_backend() -> Any:
    try:
        notebook = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Unable to load notebook backend {NOTEBOOK_PATH}: {error}") from error
    runtime_cells = [
        cell
        for cell in notebook.get("cells", [])
        if cell.get("cell_type") == "code"
        and BACKEND_CELL_TAG in cell.get("metadata", {}).get("tags", [])
    ]
    if len(runtime_cells) != 1:
        raise RuntimeError(
            f"Expected one notebook cell tagged {BACKEND_CELL_TAG!r}; "
            f"found {len(runtime_cells)}."
        )

    module_name = "_sherlock_holmes_notebook_backend"
    backend_module = types.ModuleType(module_name)
    backend_module.__file__ = str(Path(__file__).resolve())
    sys.modules[module_name] = backend_module
    cell_source = runtime_cells[0].get("source", "")
    source = "".join(cell_source) if isinstance(cell_source, list) else cell_source
    exec(
        compile(source, f"{NOTEBOOK_PATH}#backend", "exec"),
        backend_module.__dict__,
    )
    return backend_module


backend: Any = _load_notebook_backend()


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
            documents = backend.load_repository_corpus()
        except backend.DocumentLoadError as error:
            st.error(f"Could not load the repository corpus: {error}")
            st.stop()
        load_errors: list[str] = []
    else:
        if not uploaded_files:
            st.info("Upload one or more TXT, DOCX, or PDF files to begin.")
            st.stop()
        documents, load_errors = backend.uploaded_documents(uploaded_files)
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
        inverted_index, stages_by_id = backend.build_inverted_index(
            documents,
            remove_stop_words=remove_stop_words,
            hyphen_mode=hyphen_mode,
            normalization=normalization,
        )
    except backend.MissingLanguageDataError as error:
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
            results, query_stages, wildcard_expansions = backend.search_documents(
                submitted_query,
                documents,
                inverted_index,
                remove_stop_words=remove_stop_words,
                hyphen_mode=hyphen_mode,
                normalization=normalization,
                query_mode=query_mode,
            )
        except backend.MissingLanguageDataError as error:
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
                gram_index = backend.load_kgram_index(tuple(sorted(inverted_index)))
                correction_rows = []
                for term in unmatched_terms:
                    correction_rows.extend(
                        {
                            "Query term": term,
                            "Suggested term": suggestion["Suggested term"],
                            "Edit distance": suggestion["Edit distance"],
                            "Documents": suggestion["Document frequency"],
                        }
                        for suggestion in backend.spelling_suggestions(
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
            hyphen_example = backend.first_hyphenated_example(documents)
            if hyphen_example is None:
                st.info("No hyphenated terms were found in this collection.")
            else:
                st.table(
                    [
                        {
                            "Setting": "Split hyphenated words",
                            "Output": " · ".join(
                                backend.tokenize(hyphen_example, "Split hyphenated words")
                            ),
                        },
                        {
                            "Setting": "Keep hyphenated words together",
                            "Output": " · ".join(
                                backend.tokenize(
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
                    backend.evaluate_preprocessing_methods(documents)
                )
            except backend.MissingLanguageDataError as error:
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
                            for judgment in backend.EXPERIMENT_CONFIG["evaluation_queries"]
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
        biword_index, positional_index, corpus_false_positive = backend.load_phrase_analysis(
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
                biword_matches = backend.search_biword_phrase(
                    submitted_phrase,
                    biword_index,
                    hyphen_mode=hyphen_mode,
                )
                positional_matches = backend.search_positional_phrase(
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
            benchmark_rows, present_queries, absent_queries = backend.load_dictionary_benchmark(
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
        lookup_inference = backend.timing_conclusion(
            "present-term lookup",
            bst_present,
            btree_present,
            "Lookup median (µs/query)",
            "Lookup min (µs/query)",
            "Lookup max (µs/query)",
        )
        retrieval_inference = backend.timing_conclusion(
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
        spelling_test_rows = backend.evaluate_spelling_corrections(
            inverted_index,
            backend.load_kgram_index(tuple(sorted(inverted_index))),
        )
        kgram_recall = sum(
            row["K-gram rank (top 8)"] is not None
            for row in spelling_test_rows
        )
        baseline_recall = sum(
            row["Vocabulary rank (top 8)"] is not None
            for row in spelling_test_rows
        )
        mean_kgram_candidates = backend.mean_candidate_count(spelling_test_rows)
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
                query_stages = backend.preprocess_text(
                    submitted_spelling_query,
                    remove_stop_words=remove_stop_words,
                    hyphen_mode=hyphen_mode,
                    normalization=normalization,
                )
            except backend.MissingLanguageDataError as error:
                st.error(str(error))
            else:
                if len(query_stages.normalized) != 1:
                    st.warning("Enter exactly one non-stop-word term.")
                else:
                    normalized_query = query_stages.normalized[0]
                    kgram_index = backend.load_kgram_index(tuple(sorted(inverted_index)))
                    candidates = backend.kgram_candidates(
                        normalized_query,
                        kgram_index,
                        tuple(inverted_index),
                    )
                    suggestions = backend.spelling_suggestions(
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
            wildcard_index = backend.load_kgram_index(tuple(sorted(inverted_index)))
            try:
                matched_terms = backend.wildcard_matches(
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
