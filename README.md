# Group 36 Sherlock Holmes Information Retrieval Assignment

This repository contains the Sherlock Holmes corpus and an interactive Streamlit app for document ingestion, preprocessing, inverted indexing, and search. Comparative evaluation, phrase retrieval, tree benchmarks, tolerant retrieval, and the final report are planned next steps.

## Development setup

The project targets Python 3.10 or newer. From the repository root, create and activate a virtual environment:

```bash
python -m venv .venv
```

Activate it with `source .venv/bin/activate` on macOS/Linux or `.venv\Scripts\activate` on Windows, then install the application dependencies:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m nltk.downloader wordnet omw-1.4
```

Install test dependencies as well when working on tests:

```bash
python -m pip install -r requirements-dev.txt
```

Run the workflow tests with:

```bash
python -m pytest
```

Start the application from the repository root with:

```bash
streamlit run app.py
```

## Dataset

The dataset is organized by collection under `data/collections/`, with the manifest kept at the top level of `data/` for easy access:

```text
data/
├── manifest.csv
└── collections/
    ├── his_last_bow/
    ├── the_adventures_of_sherlock_holmes/
    ├── the_case_book_of_sherlock_holmes/
    ├── the_memoirs_of_sherlock_holmes/
    └── the_return_of_sherlock_holmes/
```

`data/manifest.csv` records each document's ID, title, collection, Project Gutenberg source, format, and filename. The current manifest has 55 documents in TXT, DOCX, and PDF formats. Its `filename` paths are relative to `data/` (for example, `collections/his_last_bow/SH038_the_adventure_of_wisteria_lodge.pdf`).

When adding or moving documents, update the manifest. Keep document IDs and filenames unique, and ensure each `format` matches the file extension.
