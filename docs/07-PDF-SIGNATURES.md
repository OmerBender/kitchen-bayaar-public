# PDF documents and signature capture

## Document types
1. WORK_LIST (kitchen): order number, branch, submission date, notes, products, requested quantities, blank prep checklist; clearly label as preparation document, not final delivery note.
2. DELIVERY_NOTE: order/branch, finalized timestamp, requested and supplied columns, differences and kitchen notes, unique document revision. Available once READY.
3. SIGNED_RECEIPT: delivery-note details plus receiver name, timestamp and embedded captured signature. Available once RECEIVED.

## Generation
- Render Hebrew with correct RTL and mixed Hebrew/numbers; verify actual PDFs visually and with automated smoke tests.
- Generate on server from DB source of truth, not arbitrary editable client PDF data.
- On finalized/signed documents, store immutable revision and SHA-256; do not overwrite previously issued versions.
- Authorize each download; use `Content-Disposition: attachment`, safe filenames and proper PDF MIME type.
- PDF editing requirement means editing order data in the application and regenerating the document, not directly modifying arbitrary PDFs.

## Signature capture
- Frontend HTML canvas supports mouse/touch, clear and preview. Send PNG bytes or controlled encoded payload.
- Backend validates MIME/type, pixel dimensions, byte-size limit, and rejects empty/blank signature.
- Store outside public web root with randomized object key; DB stores path, checksum, signed_at, receiver name, account ID.
- Protect private signatures and PDFs with auth, retention/backups and no exposure in logs.
- Do not claim the drawn signature alone proves signer's identity; it is operational acknowledgment.

## Acceptance tests
- Hebrew PDFs display correctly; differences in quantities are visible; signature and receiver name appear on signed receipt; branch isolation on downloads; document versions immutable.

## Hebrew PDF acceptance gates
- Every document heading, field name, column label, note, footer and signature caption must be in Hebrew; document layout must be RTL.
- Explicitly test Hebrew glyph shaping, bidi punctuation, mixed Hebrew and numbers, and readable table alignment.
- Use a renderer/font combination verified to support Hebrew; never ship PDFs with reversed characters or missing glyphs.
