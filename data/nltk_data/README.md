# Bundled NLTK data

These archives are bundled so the application can perform POS-aware WordNet
lemmatization on Streamlit Community Cloud without downloading language data at
runtime:

- `corpora/wordnet.zip`: WordNet 3.0.
- `taggers/averaged_perceptron_tagger_eng.zip`: NLTK English averaged
  perceptron tagger.

The app loads these zip archives directly. Package sources and license notices
are recorded in [LICENSES.md](LICENSES.md).
