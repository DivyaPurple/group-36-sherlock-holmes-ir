# Group 36 Sherlock Holmes Information Retrieval Assignment

## Rubric compliance confirmation

**The plan includes all rubric requirements apart from the Excel/XLSX format.** The 55-document TXT/DOCX/PDF corpus exceeds the 50-document minimum and meets the multiple-format requirement, but may miss the Excel-specific format mark if the instructor treats it as mandatory. Task 1 is included in scope, but it will only be satisfied after the app is run in the BITS Lab and genuine portal screenshots are captured; this remains dependent on access. This is a confirmation of planned coverage, not a claim that implementation or evidence is complete.

| Rubric area | Planned coverage | Status / caveat |
|---|---|---|
| Task 0: 50+ identifiable documents in multiple formats | 55 unique stories; TXT, DOCX, PDF; manifest with ID, title, collection, source, and format | Meets the count and multiple-format requirements; Excel-specific wording remains a known gap |
| Task 1: BITS Lab execution and evidence | Run the finished app in the portal and capture genuine screenshots | Planned, but depends on BITS Lab access; cannot be claimed until done |
| Task 2: Streamlit end-to-end workflow | Upload, inspect, query, choose methods, view intermediate/final results | Covered for the selected formats |
| Task 3: Text preprocessing | Tokenization, lowercasing, stop words, hyphen handling, stemming/lemmatization, inverted index | Covered |
| Task 4: Stem/lemma comparison | Same queries, relevance labels, retrieval metrics, supported conclusion | Covered; relevance judgments must be prepared and reported |
| Task 5: Phrase processing | Biword and positional indexes, same-query comparison, intentional biword false positive | Covered |
| Task 6: BST/B-tree | Same dictionary and lookup behavior, explicit B-tree order, separate timings, inference | Covered; benchmark procedure and caveats must be reported |
| Task 7: Tolerant retrieval | Edit-distance correction examples and limitations | Covered |
| Task 8: Inference/discussion | Findings for each method, limitations, and improvements in the report/app | Covered |
| Final deliverables | App, dataset, report, evidence, README | Covered in plan; portal evidence is access-dependent |

## Implementation plan

1. **Use the GitHub repository — complete**
   - The private repository `DivyaPurple/group-36-sherlock-holmes-ir` has been created and initialized with a README.
   - Add the app, dataset, report, and evidence instructions in this repository. A Python `.gitignore` and runtime/development dependency files are in place.

2. **Prepare the dataset and provenance — complete**
   - Use the 55 selected stories from the five Project Gutenberg collections; retain source and attribution metadata.
   - Keep 55 unique, non-duplicated story documents distributed across TXT, DOCX, and PDF. This exceeds the rubric's 50-document minimum; no story is copied into another format as a second document.
   - Organize documents by collection and keep the manifest at `data/manifest.csv`.
   - The manifest's 55 IDs and paths are unique, all files exist, formats match extensions, and the extraction test reads all corpus documents.

3. **Build the Streamlit workflow — complete**
   - Add upload/ingestion for TXT, DOCX, and PDF; document list and extracted-text view; query input; and controls for preprocessing/retrieval methods.
   - Show intermediate outputs, indexes, ranked results, comparison tables, and explanations interactively rather than relying on static notebook output.
   - Include validation and user-visible errors for unsupported or unreadable files.
   - `app.py` now supports the repository corpus or uploaded files, document inspection, preprocessing controls, OR/AND retrieval, and an interactive inverted-index view.

4. **Implement and demonstrate preprocessing — complete**
   - Show tokenization, lowercasing, stop-word removal, an explicit hyphen rule, and selectable stemming or lemmatization.
   - Build and display an inverted index from processed corpus terms.
   - Apply consistent preprocessing to documents and queries.
   - The UI exposes each token stage and uses the same configured pipeline for document and query processing.

5. **Evaluate stemming and lemmatization — pending**
   - Define a repeatable query set and manually documented relevant-document judgments.
   - Run identical queries under stemming and lemmatization with other settings held constant.
   - Report a suitable metric (at minimum Precision@k; include MAP if the judgment set supports it) and a corpus-specific, evidence-based conclusion.

6. **Implement phrase retrieval — pending**
   - Build and display biword postings and positional postings.
   - Run the same phrase queries through both indexes, including a deliberately selected multiword query that exhibits the document-level biword false-positive case.
   - Explain how ordered, adjacent positions confirm exact phrases and report the differences.

7. **Implement and benchmark dictionary structures — pending**
   - Build a BST and a B-tree over the same normalized term dictionary, with both returning identical document references.
   - Declare the B-tree order and define whether it means maximum children or another convention.
   - Benchmark multiple present and absent terms using identical queries, warmups, and repeated measurements; record term lookup separately from postings retrieval.
   - Present the setup, timing table, and a cautious inference that acknowledges dataset size and runtime noise.

8. **Add tolerant retrieval — pending**
   - Implement edit-distance spelling suggestions for misspelled terms/queries, with a documented distance threshold and ranked suggestions.
   - Demonstrate successful corrections and a case where suggestions may be ambiguous or wrong; explain the limitation.

9. **Report, document, validate, and capture evidence — in progress**
   - Add a report covering implementation, measured results, required conclusions, limitations, and practical improvements.
   - Complete the README with setup, dependencies, dataset provenance, and `streamlit run app.py`.
   - Corpus extraction and the initial preprocessing, indexing, search, and upload workflows have focused tests. Add tests for the remaining evaluation, phrase, tree, and tolerant-retrieval behaviors as they are implemented.
   - Run the completed app in the BITS virtual lab and capture genuine screenshots of the running workflow; capture separate demo evidence if required. This step depends on portal access.

10. **Perform a final rubric audit — pending**
    - Verify each rubric row against the working app, report, dataset, and screenshots.
    - Explicitly record the no-XLSX decision and unresolved Excel-format risk; do not claim full compliance unless the instructor confirms Excel is optional.

## Notes

- The no-XLSX decision is explicit; confirm with the instructor if the Excel-format wording is mandatory rather than illustrative.
- Keep generated files traceable to their source and avoid duplicate story content across the corpus.
- Base retrieval and performance conclusions on measured outputs, not assumptions about which algorithm should win.
- The repository contains 55 documents and a matching manifest. The interactive workflow and basic preprocessing/indexing are implemented; comparative evaluation, phrase retrieval, tree benchmarks, tolerant retrieval, report content, and BITS Lab evidence remain.

## Continue in VS Code

1. Clone the private repository (sign in with an account that has access), then open the folder:

   ```bash
   git clone https://github.com/DivyaPurple/group-36-sherlock-holmes-ir.git
   cd group-36-sherlock-holmes-ir
   code .
   ```

   If the `code` command is unavailable, use **File → Open Folder** in VS Code and select the cloned folder.
2. Open `PLAN.md` and `README.md`; implement the numbered steps in order. Use the VS Code integrated terminal for setup, running the app, and tests.
3. After each coherent change, inspect **Source Control** or run `git status`; commit and push your work so it is backed up in GitHub:

   ```bash
   git add <files>
   git commit -m "Describe the change"
   git push
   ```
