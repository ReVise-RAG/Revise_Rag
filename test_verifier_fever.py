import random
from collections import Counter

from datasets import load_dataset

from verifier import verify

CLAIM_COL, EVIDENCE_COL, LABEL_COL = "hypothesis", "premise", "label"   # check against the printed row
SPLIT = "dev"                                                             # check against the printed splits
EXPECTED = {0: "RETAIN", 2: "REVISE"}   # 0 = SUPPORTS, 2 = REFUTES; NOT ENOUGH INFO is skipped

dataset = load_dataset("pietrolesci/nli_fever")
print(dataset)
data = dataset[SPLIT]
print(data[0])

rows = [r for r in data if r[LABEL_COL] in EXPECTED]
random.seed(0)
sample = random.sample(rows, 50)

results = []
for r in sample:
    passages = [{"doc_id": "fever", "url": "", "date": "", "text": r[EVIDENCE_COL]}]
    try:
        out = verify("Is the following claim correct?", r[CLAIM_COL], passages, "fever")
        decision = out["decision"]
    except Exception:
        decision = "PARSE_FAIL"
    results.append((EXPECTED[r[LABEL_COL]], decision))

sup = [d for e, d in results if e == "RETAIN"]
ref = [d for e, d in results if e == "REVISE"]
print(Counter(results))
print(f"SUPPORTS kept:            {sup.count('RETAIN')}/{len(sup)}")
print(f"SUPPORTS wrongly revised: {sup.count('REVISE')}")
print(f"REFUTES caught:           {ref.count('REVISE')}/{len(ref)}")
print(f"REFUTES missed:           {ref.count('RETAIN')}")
print(f"Unparseable outputs:      {sum(d == 'PARSE_FAIL' for _, d in results)}")
