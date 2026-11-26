# StudyMind AI — Groq Edition

A polished AI PDF study assistant built with Flask, PyMuPDF, Flask-Limiter and Groq Cloud. Upload a text-based PDF, ask questions grounded in its pages, generate revision notes, and create MCQ quizzes.

## Features

- Premium responsive dashboard (chat, notes, quiz)
- Drag-and-drop PDF upload (20 MB default limit)
- PDF text extraction with page labels
- Lightweight retrieval-augmented generation (RAG): selects relevant PDF chunks before sending a prompt to Groq
- AI chat with page references
- AI-generated revision notes and MCQ quizzes
- Chat history for the active document
- Basic per-IP request limits to help protect your free API quota
- SQLite database for local development
- Configurable model and API key via `.env`
- Deployable as a Flask web service

## Requirements

- Python 3.10 or newer (3.11 recommended)
- VS Code
- Internet connection for installing Python packages and calling Groq API
- Groq API key: https://console.groq.com/keys

No local LLM/model download is required. PDF extraction runs on your machine/server; text excerpts are sent to Groq to generate AI responses.

## Windows setup (VS Code terminal)

1. Extract the ZIP and open the `StudyMind_AI_Groq` folder in VS Code.
2. Open Terminal → New Terminal.
3. Create a virtual environment:

   ```powershell
   py -m venv venv
   ```

4. Activate it:

   ```powershell
   .\venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, run this once in that terminal and activate again:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\venv\Scripts\Activate.ps1
   ```

5. Install dependencies:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

6. Create your `.env` file:

   ```powershell
   Copy-Item .env.example .env
   ```

7. Open `.env` and replace `gsk_your_key_here` with your real Groq API key. Never share this key or commit `.env` to GitHub.
8. Start the app:

   ```powershell
   python app.py
   ```

9. Open http://127.0.0.1:5000 in your browser.

## macOS / Linux setup

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

Add your Groq key to `.env`, then run:

```bash
python app.py
```

Open http://127.0.0.1:5000.

## Groq model

Default: `openai/gpt-oss-20b`. Groq currently lists this model with free-plan base limits of 30 requests/minute, 1,000 requests/day, 8,000 tokens/minute and 200,000 tokens/day; actual limits can vary by account and may change. Check your Groq Console limits. Groq's model catalogue changes over time. If this model is unavailable to your account, choose an active text model in https://console.groq.com/docs/models and update `GROQ_MODEL` in `.env`.

## Deploy online

This is a standard Flask app and can be deployed to a Python web host such as Render.

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`
- Add environment variables in the hosting dashboard: `GROQ_API_KEY`, `GROQ_MODEL`, `FLASK_SECRET_KEY`, `FLASK_DEBUG=false`, `COOKIE_SECURE=true`, `MAX_UPLOAD_MB=20`.
- Set `PORT` only if your host requires it; Gunicorn hosts generally inject the port.

**Important hosting note:** This starter uses SQLite and a local `uploads/` folder. On free cloud hosting, the filesystem may be temporary and data can disappear after a restart/redeploy. This is fine for a college demo, but before inviting real users, move documents to object storage and the database to managed PostgreSQL (for example, Supabase). Do not store confidential PDFs on a public demo deployment.

## Notes and limitations

- Scanned/image-only PDFs need OCR; this starter supports PDFs with selectable text.
- PDF excerpts are sent to Groq's cloud API. Do not upload confidential/private documents unless you are comfortable with the provider's data handling terms.
- Free API usage is rate-limited and may change. A free key is not unlimited; check your Groq Console limits.
- AI responses can be wrong. Verify important academic facts against the original PDF.
- API keys stay on the Python server in `.env`; never paste them into HTML or JavaScript.

## Project structure

```text
StudyMind_AI_Groq/
├── app.py
├── requirements.txt
├── .env.example
├── README.md
├── templates/
│   └── index.html
├── static/
│   ├── app.js
│   └── style.css
├── uploads/
│   └── .gitkeep
└── .gitignore
```
