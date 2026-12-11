# Group 36 Sherlock Holmes Information Retrieval Assignment

This repository contains the corpus and will hold the Streamlit application, experiments, and report for the assignment.

## Dataset

The story documents are in `data/`. `data/manifest.csv` records each document's ID, title, collection, Project Gutenberg source, format, and filename. The current manifest has 55 documents in TXT, DOCX, and PDF formats.

Add or update corpus metadata in `data/manifest.csv` when changing the dataset. Keep document IDs and filenames unique, and ensure the `format` matches each file's extension. The manifest's `filename` is relative to `data/`.
