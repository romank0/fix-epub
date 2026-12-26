# Test evidence

```bash
python -m unittest -v
```

14 passed, 0 failed, 0 skipped. Synthetic EPUB fixtures verify markup, resources, exact-match edit safeguards, UTF-8, preview, output protection, deterministic corrections and idempotence, invalid rule rejection, and execution of the deterministic CLI without any API key.

Local model smoke tests used the OpenAI SDK against llama.cpp with Qwen2.5 0.5B and 1.5B; API integration worked, but these models lacked reliable OCR-correction quality. No hosted OpenAI call was made.

Full deterministic validation on one real legacy scan: 17,876 character corrections and 889 word joins; 37 XHTML entries changed, 13 unchanged ZIP entries, second pass zero changes. Source and corrected book files and per-book audit data are not included.
