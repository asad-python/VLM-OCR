# Receipt Review Assistant

An independent portfolio project inspired by production receipt OCR experience. Upload receipt images, search their lines, check printed totals, and identify exact duplicates. Each returned OCR line can open the original image with a box around its location.

## 1. Start the app on your Mac

Open this folder in VS Code. Install Node.js and Tesseract (`brew install node tesseract` with Homebrew). Check that `node --version` and `tesseract --version` work in the terminal.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm install
```

Start the Python API and Vite development server in separate terminals:

```bash
python app.py
npm run dev
```

Open [the Vite app](http://127.0.0.1:5173). Python 3.11 or newer is recommended. Vite proxies API and evidence requests to the Python server on port 8010. The backend binds to loopback and keeps images in memory until you stop it.

For a single-server production-style run, build the frontend before starting Python:

```bash
npm run build
python app.py
```

Then open [the built app](http://127.0.0.1:8010). The Python server serves Vite's `dist/` output when it exists.

## 2. Try the three paths

1. Select all three PNG images in `samples/` and click **Read receipts**. Each upload runs Tesseract on the actual image. The originals are synthetic.
2. Ask **Which receipts include a delivery fee?** Click a result to see the printed 4.99 line highlighted. Both the original and the duplicate appear. The cafe receipt has a zero fee and is excluded for this question.
3. Ask **Which totals are inconsistent?** The cafe receipt should show a calculated 11.00 and a printed 15.00, in the sample's EUR amounts. This calculation uses printed subtotal + tax + delivery.
4. Ask **Find duplicates**. The Harbour Market file and its copy are byte-identical.
5. Click the evidence links in the results. The total check cites the printed fields individually.

## 3. Add local Gemma 4 synthesis

Install and start Ollama, then download Gemma 4:

```bash
ollama pull gemma4
ollama serve # only if the Ollama desktop app is not already running
python app.py
```

Select **Use local Gemma 4 through Ollama to explain results** and ask the delivery question again. The app sends the question, selected OCR lines, and deterministic Python findings to the model. Gemma 4 must return source IDs from that evidence; the app validates them before displaying its answer. The original findings and evidence always remain visible.

The default model is `gemma4`. On a lower-memory machine, use `AI_MODEL=gemma4:e2b python app.py` after pulling that tag. The native Ollama endpoint defaults to `http://127.0.0.1:11434/api/chat`; override the server with `OLLAMA_BASE_URL`. The older `AI_BASE_URL=http://127.0.0.1:11434/v1` setting is still accepted. The citation check verifies that IDs exist in the supplied evidence; it does not establish claim-level grounding.

## 4. Follow the code

| File | Role |
|---|---|
| `app.py` | Serves the browser app, processes uploads, and optionally calls Ollama. |
| `receipts.py` | Runs OCR, records line coordinates, routes questions via LangGraph, and performs deterministic checks. |
| `index.html`, `src/` | Vite frontend, styling, uploads, questions, findings and evidence links. |
| `vite.config.js` | Vite development server and Python API proxy configuration. |
| `make_samples.py` | Recreates the synthetic sample images. |

The initial version accepts English PNG/JPEG images. Search is lexical and route selection uses keywords. The total check assumes one explicitly labelled subtotal, tax, delivery, and total in a common currency and treats missing, repeated, or low-confidence fields as review cases. Discounts, other fees, multi-currency documents, PDF input, and visually similar duplicate detection are outside this first version. Uploads are available to subsequent questions during the current app run.
