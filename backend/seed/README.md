# Seed data

- `catalog.json` — **the real catalog** of the kitchen (22 products, 4 display categories).
  Load it with `python -m app.seed --catalog seed/catalog.json`. Safe to re-run: products are
  matched by name among *all* products (active or not): nothing is duplicated, a product the kitchen
  deactivated is never re-activated, nothing is deleted.
- One-off cleanup of leftover sample products: add `--deactivate-unlisted`. Products not in the file
  are deactivated (never deleted; history and statistics stay). Do **not** put this flag in the
  automatic container start: it would also switch off products the kitchen added in the UI.
- `catalog.demo.json` — sample products used only by tests and local demos. **Never load it in
  production.**

Products are managed afterwards from the kitchen UI (add / rename / deactivate). Deactivating keeps
all order history and statistics; deleting is not possible by design.
