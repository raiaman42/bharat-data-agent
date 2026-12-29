# Evaluation on 800 questions

- `corpus.db`: the 13 datasets of the app plus 62 more from `data/library.db` (75 in all).
- `questions800.json`: 800 questions. `gold` is the result of `sql` on `corpus.db`. It is null where the data has no answer.
- `runner.py`: asks each question four ways (`fast`, `sql`, `rag`, `closed`).
- `score800.py`: the scoring rules.
- `gen.py`, `build.py`, `added.py`: how the questions and the corpus were made. Their paths point to the machine they were written on.
- `results800.jsonl`: raw replies with tool calls. `answers-and-labels.csv`: replies with both labels. `summary.txt`: all totals, made by `final.py`.

A second AI agent recomputed all 800 references. It disagreed on two (R142, A042), which had counted a national total as a state. They are corrected here. A human check of 40 questions is pending.
