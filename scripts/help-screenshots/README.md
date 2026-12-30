# Help guide screenshots

Retakes every picture in the in-app guide (`frontend/public/help/`), in light and dark, using the
demo workspace in a throwaway in-memory database. Nothing touches real data or outside services.

Run this after changing a screen that appears in the guide. It needs Google Chrome, `cwebp`
(`brew install webp`), Node 22+ and the Python packages in `requirements-dev.txt`.

```bash
.venv/bin/python scripts/help-screenshots/server.py        # terminal 1: demo backend on port 8012
```

```bash
cd frontend && export API_URL=http://localhost:8012/api/v1 NEXT_PUBLIC_API_BASE_URL=http://localhost:8012/api/v1 && npm run build && npx next start -p 3012   # terminal 2
```

```bash
node scripts/help-screenshots/capture.mjs                  # terminal 3 (add names to retake only some: dues members)
```

What to photograph and where the numbered markers go is listed in `capture.mjs`. The words beside the
numbers are the `points` in `frontend/lib/help.ts`; keep the two in the same order.
