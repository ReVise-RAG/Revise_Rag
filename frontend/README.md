# ReVise-RAG Compare

A React page where judges compare the baseline hierarchical RAG and ReVise-RAG side by side.

## Run it

From the project folder:

    python -m uvicorn api:app --port 8000

Then open http://localhost:8000. The page is already built (`frontend/dist`). The server needs about 10 seconds to load the models before it answers.

## Useful links

- `http://localhost:8000/?example=Q192` opens one example directly.
- Add `&blind=1` to start in blind mode: the systems show as System A and B until the judge reveals them.
- `http://localhost:8000/classic` is the original demo page.

## Judges' verdicts

After both answers appear, judges rate each one (correct, partly correct, wrong), say which they would rather get, and can add their name and a comment. In blind mode they rate before seeing which system is which, and saving reveals it.

Each verdict is appended to `judge_ratings.csv` in the project folder, together with the exact answers the judge saw. `python make_tables.py` then writes Table 6 (`table6_judges.csv`), and `python make_pdf.py` adds it to the PDF.

## Changing the page

    cd frontend
    npm install      # first time only
    npm run dev      # live-reloading page at http://localhost:5173; keep the Python server running on port 8000
    npm run build    # rebuild dist/ so the Python server shows your changes

The example questions are chosen in `api.py` (`EVERYDAY`, `UNANSWERABLE`, plus every conflict question). Constructed test documents are added only for the constructed conflict examples, and the page always labels them.
