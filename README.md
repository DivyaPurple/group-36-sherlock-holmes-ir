# Group 36 Sherlock Holmes Information Retrieval Assignment

This repository contains the corpus and will hold the Streamlit application, experiments, and report for the assignment.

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
