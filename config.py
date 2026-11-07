CATEGORIES = ["concepts", "qa_pairs", "web_pages"]
MIN_SCORE = 0.7   # baseline fallback threshold; tuned on the dev split by tune.py (tuning_dev.csv), never on the test set
TOP_K = 3          # passages retrieved per category; tuned the same way
EXPAND_K = max(10, 2 * TOP_K)   # ReVise only: passages it retries in the routed category before saying "I don't know"
