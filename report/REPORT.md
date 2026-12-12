# Information Retrieval Assignment Report

## Application and dataset

The Streamlit app loads 55 unique Sherlock Holmes stories from the manifest and
supports TXT, DOCX, and PDF. Its presentation and interaction code is in
`main/app.py`; that file loads the shared document, preprocessing, indexing,
retrieval, benchmark, and tolerant-search methods from the `streamlit-runtime`
cell in `main/IrAssignment1.ipynb`. The notebook also records the Task B–F
experiments. Both use the fixed queries, relevance judgments, and spelling
cases in `data/experiment_config.json`.

The corpus contains 19 TXT, 18 DOCX, and 18 PDF documents. Extraction removes
the initial `Document ID`, `Collection`, `Source`, and separator header lines
before indexing. Numeric story content is retained: e.g. `30,000` and `2,000`
remain single tokens, while the metadata eBook IDs no longer enter the index.
The standalone token `000` is absent after this change; remaining numeric terms
occur in story dates, prices, measurements, and numbered lists. Numeric terms
are excluded from the representative dictionary timing query sample.

## Retrieval evaluation

Twelve fixed queries cover inflected forms such as *running*, *children*,
*bought*, *written*, *feet*, *mice*, and *stolen*, as well as function-word
queries. Relevant document IDs are authored separately from the indexed story
text in the experiment configuration. The same OR retrieval mode, query set,
and judgments are used throughout; Precision@5 divides by five, and MAP is
averaged across the 12 queries.

| Normalization | Precision@5 | MAP |
|---|---:|---:|
| None | 0.100 | 0.241 |
| Porter stemming | 0.100 | 0.235 |
| POS-aware WordNet lemmatization | 0.067 | 0.119 |

No normalization had the highest MAP for this query set. Stemming was close to
the baseline, while POS-aware lemmatization scored lower. POS tagging maps Penn
Treebank tags to WordNet noun, verb, adjective, or adverb categories, with noun
as the fallback. This result is specific to the corpus, the selected judgments,
and the OR ranking; it does not show that lemmatization is generally worse.

| Stop-word removal | Precision@5 | MAP |
|---|---:|---:|
| Disabled | 0.117 | 0.285 |
| Enabled | 0.100 | 0.241 |

Removal lowered MAP by 0.044 and Precision@5 by 0.017 on this fixed set.
Removing common words can reduce noisy matches, but the query `to be` becomes
empty when stop-word removal is enabled. This demonstrates that stop-word
removal can harm function-word-sensitive searches.

## Spelling correction

The typo benchmark contains 12 single-character substitutions, insertions,
deletions, and transpositions. The k-gram filter requires at least 40% trigram
overlap and a plausible length; for very short queries with too few candidates,
it falls back to terms one character longer or shorter. Both methods return the
same top-eight expected-term recall on this test:

| Method | Expected term in top 8 | Mean candidates checked per typo |
|---|---:|---:|
| K-gram filter + Levenshtein | 12/12 | 18.4 |
| Vocabulary-wide Levenshtein | 12/12 | 16,123 |

The k-gram method checked about 99.89% fewer candidates on average for this
test set. This is a limited benchmark, not a guarantee of perfect recall for
arbitrary misspellings. The fixed `crtainly` example suggests `certainly` at
edit distance 1 and retrieves its postings.

## BST and B-tree timing

Both structures use the same 32 present and 32 absent alphabetic queries.
Queries are at least three characters long; numeric terms and extraction
artifacts are not used in this benchmark. The BST insertion sequence is the
sorted vocabulary shuffled with `random.Random(36)`. B-tree order 8 means a
maximum of eight children (seven keys) per node. Each result is the median of
seven timed runs, each with 100 repetitions after three warmups; ranges show
the observed minimum and maximum in microseconds per query.

| Structure | Set | Lookup median (range) | Present retrieval median (range) |
|---|---|---:|---:|
| BST | Present | 0.570 (0.544–0.587) | 0.749 (0.728–0.800) |
| B-tree, order 8 | Present | 0.966 (0.949–1.067) | 1.232 (1.169–1.303) |
| BST | Absent | 0.342 (0.337–0.378) | N/A |
| B-tree, order 8 | Absent | 0.722 (0.701–0.828) | N/A |

The BST was faster in these measured runs, and the present-query lookup and
retrieval ranges did not overlap. The result remains machine- and
implementation-specific; it is not a general performance claim. The Streamlit
app reruns this benchmark live, so its precise microsecond values can differ
from the saved notebook run even though the query selection and procedure match.

## Phrase retrieval and tolerant-search observations

For the corpus-derived phrase `a scandal in`, the biword index returned
`SH001`, `SH010`, and `SH033`; positional matching returned `SH001` and
`SH010`. The biword-only `SH033` result demonstrates that pair membership does
not prove the whole phrase is consecutive and ordered.

The notebook also demonstrates wildcard matching and Soundex. In its saved
run, the `beck` Soundex query returned eight suggestions and included `back`,
but also returned unrelated sound-alike terms. Phonetic similarity is therefore
a candidate-generation aid, not a semantic relevance test.

## Virtual Lab explanation and evidence

In the Streamlit workflow, select the repository dataset in the sidebar. The
Task B tab shows tokenization, lowercasing, stop-word removal, normalization,
and the fixed-query evaluation. The inverted-index tab exposes postings; the
phrase tab compares biword and positional results; the dictionary tab reports
tree setup and repeated timings; and the tolerant-retrieval tab shows the typo
benchmark, wildcard search, and spelling suggestions. These are the same
sections to demonstrate in the BITS Virtual Lab.

The screenshots below are local-browser captures of the app, not BITS Virtual
Lab evidence. I could not access the BITS portal in this environment, so genuine
portal screenshots or a recording still need to be captured there if required
by the instructor.

| Screenshot | Section |
|---|---|
| `evidence/local-home.png` | Local app and document collection |
| `evidence/local-preprocessing.png` | Task B preprocessing and evaluation |
| `evidence/local-phrase.png` | Task C phrase retrieval |
| `evidence/local-dictionary.png` | Task D tree benchmark |
| `evidence/local-tolerant.png` | Task E spelling and wildcard retrieval |

## Limitations and submission note

The evaluation uses 12 manually judged queries over a 55-document collection;
judgment choices and ranking behavior limit generalization. Timing results
cover one vocabulary, one seeded insertion order, one B-tree order, and one
machine. The collection currently contains TXT, DOCX, and PDF only and does
not include or read XLSX files. Add a spreadsheet document and parser if the
assignment's Excel wording is mandatory; otherwise, the submitted dataset is
explicitly a three-format collection.

## Reproducibility

From the repository root, install `requirements.txt` and `requirements-dev.txt`,
then run:

```bash
python -m nltk.downloader wordnet omw-1.4 averaged_perceptron_tagger_eng
streamlit run main/app.py
```

The app also attempts to download missing NLTK data when POS-aware
lemmatization is evaluated. This automatic setup requires outbound access to
the NLTK data server; the command above is the manual setup option for
restricted environments.

Run `main/IrAssignment1.ipynb` from a clean kernel to regenerate the saved
experiment outputs. Its inputs and manually assigned judgments are versioned
in `data/experiment_config.json`.
