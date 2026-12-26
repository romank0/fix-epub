# EPUB OCR Fixer

Python 3.10+ CLI that repairs obvious OCR errors in EPUB text. It reads the
package manifest/spine, batches text fragments in reading order, and asks the
OpenAI Chat Completions API for small exact-match replacement patches.
It does not resubmit images, HTML tags, or metadata. It modifies only visible
XHTML text nodes, keeping inline elements, links, CSS, images, and unchanged
archive entries. The original book is never overwritten.

## Install / run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export OPENAI_API_KEY='your-api-key'
python epub_ocr_fix.py book.epub fixed.epub --model gpt-4o-mini --report changes.json
```

OpenAI API billing is separate from ChatGPT subscriptions. The actual book text
will be sent to the configured endpoint: only use it for material you are
allowed to send. The script sets `store=False`; it does not promise zero
retention by a provider. The JSON report includes original and corrected
snippets and therefore should be kept private if the book is private.

For a quick, inexpensive preview (one batch, not one whole chapter):

```bash
python epub_ocr_fix.py book.epub preview.epub --max-batches 1 --report preview.json
```

The preview is still a complete book: all remaining text is copied unchanged.
Use a distinct output and report path for each run. Report entries identify
the EPUB member and fragment ID (within that document) and show accepted/rejected
edits. The run reports model usage tokens and edit counts.

Optional: `--language Ukrainian`, `--batch-chars 4000`, `--max-batches 4`,
`--overwrite` (output only). A longer book may require many separate requests.

## How edits are protected

The model returns structured JSON containing fragment IDs and an exact old/new
literal. The program validates the edit location, uniqueness, length, whitespace,
overlap, XML character validity, case-only changes and change magnitude. Invalid edits are skipped
and reported; incomplete responses or API failures abort before an output
is published. The output ZIP is CRC-checked. The program does not prove that
accepted edits are linguistically correct: review the report, especially names,
numbers, non-English text, quotations and technical content.

There are intentional limitations: edits spanning separate HTML text nodes or
chunk boundaries are not attempted; code, math, scripts, SVG, navigation
documents and page-number markers are skipped. Navigation titles are not
regenerated. The program handles unencrypted standards-conforming EPUB2/3 XHTML
(including supplementary manifested XHTML); DRM, signed EPUB, malformed HTML,
multiple renditions, and image-only content are unsupported. Edited XHTML may
be reserialized with equivalent markup spelling rather than byte-identical XML.
It does not perform OCR on page images. A scan must already be converted to
text-based EPUB.

## Alternative endpoints

The program uses the official OpenAI Python SDK; `OPENAI_BASE_URL` is honored.
An OpenAI-compatible provider must support strict JSON schema output on its
chat completions endpoint. For example, OpenRouter has free models (account /
API key required, daily limits and suitability vary):
https://openrouter.ai/collections/free-models
Use a specifically chosen compatible model and verify its data policy before
sending book text. Not all compatible endpoints accept every OpenAI option.
Do not assume another provider returns equivalent quality.

Example local server, with an already-running compatible llama.cpp instance:

```bash
OPENAI_BASE_URL=http://127.0.0.1:8080/v1 OPENAI_API_KEY=local \
python epub_ocr_fix.py book.epub preview.epub --model LOCAL_MODEL --max-batches 1
```

## Tests

```bash
python -m unittest -v
```

Tests use synthetic data and a deterministic replacement function: ZIP
structure, markup preservation, non-text resources, UTF-8, edit guardrails,
chunking, preview limits, and error/overwrite protection.

To target a specific chapter for a preview, add
`--document index_split_001.html` (use the actual resource name listed in
your EPUB's ZIP). This copies the entire book but only changes the selected
XHTML document(s).

## Deterministic mode (offline, no API key)

Run an explicit JSON character/word-repair profile:

```bash
pip install lxml
python epub_ocr_fix.py book.epub fixed.epub \
    --mode deterministic --rules profiles/polish-legacy-scan.json --report changes.json
python verify_epub.py book.epub fixed.epub --rules profiles/polish-legacy-scan.json
```

The example profile was derived from a legacy Polish book scan. It is intentionally **source-specific**. It restores
12 identified misdecoded CP1250/ISO-8859-2 characters and applies a reviewed
allowlist of 662 exact dehyphenation rules. Do not apply it to unrelated Czech,
Slovak or multilingual books: a real š or Ľ can be legitimate. Custom profiles
are JSON objects with an optional `name`, `character_replacements` (single
Unicode character to single different character), and `word_replacements`
(exact hyphenated word to its joined spelling). Word rules have word/compound
boundaries and do not rewrite punctuation, documents' attributes or arbitrary
phrases. The deterministic pass processes complete text nodes, not AI-size
pieces. It makes no network requests and does not import the OpenAI SDK.

The JSON change report records exact old/new replacements, type, EPUB document,
fragment ID, counts by rule/document and zero API tokens. Run the supplied tests and verifier for reproducible checks. 
