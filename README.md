<div align="center">

# 🔎 Sherlock Holmes Information Retrieval Lab

</div>

# 🎯 Problem Statement

This project builds an end-to-end Information Retrieval (IR) system over a
collection of Sherlock Holmes stories. The Streamlit application lets users
load or upload documents, search the collection with normal or wildcard terms,
inspect preprocessing and the inverted index, compare biword and positional
phrase retrieval, review BST and B-tree benchmarks, and try spelling
correction with k-grams and edit distance.
Wildcard matches use indexed terms, so the hyphen-handling setting determines
whether compounds such as `bald-headed` are indexed as one term. The companion
Jupyter notebook contains both the shared search implementation and the
comparative experiments for assignment Tasks B onward.

The `streamlit-runtime` code cell in [main/IrAssignment1.ipynb](main/IrAssignment1.ipynb)
owns document loading, preprocessing, indexing, retrieval, and experiment
methods. [main/app.py](main/app.py) loads those methods and contains the
Streamlit presentation and interaction code.

## Assignment Report and Demo Evidence

See [`report/REPORT.md`](report/REPORT.md) for the implementation summary,
experimental results, inferences, and limitations. The screenshots in
[`report/evidence/`](report/evidence/) show the app running locally; they are
not BITS Virtual Lab captures. Capture portal screenshots or a short recording
in the Virtual Lab if the instructor requires them.

---

# 📂 Dataset Description

| **Attribute** | **Details** |
|:--------------|:------------|
| **Dataset** | Sherlock Holmes stories |
| **Source** | Project Gutenberg; source links are recorded in `data/manifest.csv` |
| **Dataset Type** | A document collection for information retrieval |
| **Documents** | 55 unique stories |
| **Formats** | TXT, DOCX, PDF |
| **Collections** | Five Sherlock Holmes collections |
| **Manifest** | `data/manifest.csv` |

## 📑 Document and Metadata Fields

Each manifest row identifies a document and its source. Its columns are:

| **Field** | **Description** |
|:----------|:----------------|
| `document_id` | Unique corpus identifier |
| `title` | Story title |
| `collection` | Sherlock Holmes collection |
| `source_url` | Project Gutenberg source |
| `format` | File format (`TXT`, `DOCX`, or `PDF`) |
| `filename` | Path relative to `data/` |

The corpus exceeds the assignment's 50-document minimum and includes multiple
document formats. It does not currently include an Excel workbook; add one if
the assignment's Excel-format wording is mandatory.

# ⚙️ Setup and Run

### Install Dependencies

The project requires Python 3.10 or newer. From the repository root, create
and activate a virtual environment:

```bash
python -m venv .venv
```

Activate it with `source .venv/bin/activate` on macOS/Linux or
`.venv\Scripts\activate` on Windows. Install the application and notebook
dependencies, then download the NLTK data required for lemmatization:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
python -m nltk.downloader wordnet omw-1.4 averaged_perceptron_tagger_eng
```

POS-aware WordNet lemmatization requires the WordNet corpus and NLTK's English
perceptron tagger (`averaged_perceptron_tagger_eng`). The command also downloads
OMW data for broader WordNet lookups. The fixed retrieval judgments and typo
cases shared by the app and notebook are in `data/experiment_config.json`.
The app also attempts to download missing NLTK data when lemmatization is first
evaluated; the deployed environment needs outbound access to the NLTK data
server. Use the downloader command above if automatic download is unavailable.

### Run the Application

From the repository root, start the Streamlit application with:

```bash
streamlit run main/app.py
```

---

# 🔗 GitHub Repository

**👉 [View the GitHub Repository](https://github.com/DivyaPurple/group-36-sherlock-holmes-ir)**

---

# 🧰 IR Methods Used

| ✔ | Method |
|:--:|:-------|
| ✅ | Tokenization, lowercasing, stop-word removal, and hyphen handling |
| ✅ | Porter stemming and POS-aware WordNet lemmatization |
| ✅ | Inverted index with OR/AND retrieval |
| ✅ | Biword and positional phrase indexes |
| ✅ | Binary Search Tree and B-tree term dictionaries |
| ✅ | Wildcard queries with k-gram candidate filtering |
| ✅ | K-gram spelling and edit-distance correction |
| ✅ | Soundex phonetic suggestions |
| ✅ | Streamlit document upload and corpus search |

---

# 🌐 Streamlit Application

**Deployed app:** [https://group-36-ir.streamlit.app/](https://group-36-ir.streamlit.app/)

The application is started locally from the repository root:

```bash
streamlit run main/app.py
```

By default, Streamlit serves the application at **http://localhost:8501**.

---

# 🗂️ Project Structure

```text
.
├── main/
│   ├── app.py
│   └── IrAssignment1.ipynb
├── data/
│   ├── manifest.csv
│   ├── experiment_config.json
│   └── collections/
├── report/
│   ├── REPORT.md
│   └── evidence/
├── requirements.txt
├── requirements-dev.txt
└── README.md
```
