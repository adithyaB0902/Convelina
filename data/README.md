# CONVELINA datasets

| File | Rows | What it is | Who wrote the text |
|---|---|---|---|
| corpus.jsonl | 517 | Sections of 10 Acts | The legislature; copied from third-party copies (below) |
| raw/ | 15 files | The downloads corpus.jsonl is built from | Same |
| law_questions_train.tsv | 1033 | Practice questions, about 2 per section | **An AI**, from the section text |
| law_questions_dev.tsv | 40 | Used to choose settings | **An AI** |
| law_questions_test.tsv | 80 | Used only to report results | **An AI** |
| sources.csv | 5 | Official UIDAI pages, listed for reference | Text not included |

## Source of the Acts
Hugging Face datasets `GSMS-B/indian-law-*` (CC BY 4.0). Their cards say the text was extracted from the Gazette of
India and India Code. Each row of corpus.jsonl carries the address of the dataset it came from.
**Not checked line by line against India Code.** Rebuild with `python3 data/build_corpus.py data/raw`.

Changes made while building: a "[Context: ...]" header added by one dataset is removed; in the Special Marriage Act
copy, the bodies of sections 45-50 sat inside section 44 and are moved back under their own numbers. No wording is changed.

Acts: Aadhaar, Registration, Motor Vehicles, Special Marriage, Hindu Marriage, Hindu Succession, Right to Information,
Digital Personal Data Protection, Bharatiya Sakshya Adhiniyam (part), Information Technology (part).
Motor Vehicles is also only the first part of the Act.

## Not included
Passports, births and deaths registration, EPF, ration card, voter, PAN, community certificate, land records, bank KYC,
and official forms, procedures and do/don't lists. Add an official PDF with `scripts/add_document.py`.

## Model and results
`ml/train_retriever.py` trains app/models/law_encoder.npz (hashed words and letter groups, 256 numbers per text,
started from the corpus word statistics, then trained to match a question to its section) and writes law_metrics.json.

Results on the 80 test questions are in law_metrics.json. The test questions were written by the same kind of AI as the
practice questions, so real users' questions will very likely score lower.
