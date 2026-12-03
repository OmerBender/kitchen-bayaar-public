# Sample documents (phase 5)

All data in these files is synthetic test data (fictional names, a computer-drawn test signature,
the early sample product names). No real customer data or real signatures.

Generated through the real API against an embedded PostgreSQL, Chromium renderer, Heebo font embedded.

- `01-work-list.pdf` – דף עבודה להכנה (kitchen only, from submission)
- `02-delivery-note.pdf` – תעודת משלוח (after finalization; shortages/over-supply with reasons)
- `03-signed-receipt.pdf` – אישור קבלה חתום (after branch confirmation; receiver name + signature)

`*-1.png` are first-page renders for quick viewing. Regenerate with the script in the project history
(`backend/tests` fixtures produce the same documents).
