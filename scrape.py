import csv
import json
from datetime import date
from io import BytesIO

import pdfplumber
import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (ReVise-RAG research project)"}
MIN_CHARS = 200   # shorter than this usually means a JavaScript-rendered or blocked page


def scrape_page(url):
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    # without a declared charset, requests assumes ISO-8859-1 and garbles UTF-8 pages; let BeautifulSoup read the page's meta tag
    declared = "charset" in resp.headers.get("Content-Type", "").lower()
    soup = BeautifulSoup(resp.text if declared else resp.content, "html.parser")
    for tag in soup(["nav", "footer", "script", "style", "header", "aside", "form"]):
        tag.decompose()
    title = soup.title.string.strip() if soup.title and soup.title.string else url
    text = " ".join(soup.get_text(separator=" ").split())
    return title, text, resp.headers.get("Last-Modified", "")


def extract_pdf(url):
    resp = requests.get(url, headers=HEADERS, timeout=60)
    resp.raise_for_status()
    with pdfplumber.open(BytesIO(resp.content)) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    return url.split("/")[-1], " ".join(text.split()), resp.headers.get("Last-Modified", "")


def main():
    rows = list(csv.DictReader(open("urls.csv")))
    saved = 0
    with open("documents.jsonl", "w") as out:
        for i, row in enumerate(rows, 1):
            url = row["url"].strip()
            try:
                fetch = extract_pdf if row["type"].strip() == "pdf" else scrape_page
                title, text, modified = fetch(url)
            except Exception as e:
                print(f"[{i}/{len(rows)}] FAILED {url}: {e}")
                continue
            if len(text) < MIN_CHARS:
                print(f"[{i}/{len(rows)}] TOO SHORT ({len(text)} chars), skipped: {url}")
                continue
            doc = {
                "doc_id": f"doc-{i:03d}",
                "url": url,
                "title": title,
                "category": row["category"].strip(),
                "date": modified,
                "collected": date.today().isoformat(),
                "synthetic": False,
                "text": text,
            }
            out.write(json.dumps(doc) + "\n")
            saved += 1
            print(f"[{i}/{len(rows)}] ok {url} ({len(text)} chars)")
    print(f"Saved {saved}/{len(rows)} documents to documents.jsonl")


if __name__ == "__main__":
    main()
