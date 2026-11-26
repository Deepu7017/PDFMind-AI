import os
import re
import json
import uuid
import sqlite3
import logging
from pathlib import Path
from datetime import datetime, timezone

import pymupdf as fitz
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, session
from werkzeug.utils import secure_filename
from groq import Groq
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

DB_PATH = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "studymind.db")))
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "20"))

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip()

ALLOWED_EXTENSIONS = {"pdf"}

app = Flask(__name__)

app.secret_key = os.getenv(
    "FLASK_SECRET_KEY",
    "dev-only-change-this-secret-key"
)

app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("COOKIE_SECURE", "false").lower() == "true"
)

logging.basicConfig(level=logging.INFO)

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["200 per day", "30 per hour"],
    storage_uri="memory://"
)


# --------------------------------------------------
# DATABASE
# --------------------------------------------------

def now_iso():
    return datetime.now(timezone.utc).isoformat()


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                page_count INTEGER NOT NULL,
                char_count INTEGER NOT NULL,
                extracted_text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)


init_db()


def get_document(doc_id):

    if not doc_id:
        return None

    with db() as conn:
        return conn.execute(
            "SELECT * FROM documents WHERE id=?",
            (doc_id,)
        ).fetchone()


# --------------------------------------------------
# GROQ AI CONFIGURATION
# --------------------------------------------------

def get_groq_client():

    key = os.getenv("GROQ_API_KEY", "").strip()

    if not key:
        raise RuntimeError(
            "Groq API key missing. Add GROQ_API_KEY to your .env file."
        )

    return Groq(
        api_key=key,
        timeout=60,
        max_retries=2
    )


def generate_ai(
    system_prompt,
    user_prompt,
    max_tokens=1800,
    temperature=0.2
):

    client = get_groq_client()

    response = client.chat.completions.create(

        model=MODEL,

        messages=[
            {
                "role": "system",
                "content": system_prompt
            },
            {
                "role": "user",
                "content": user_prompt
            }
        ],

        temperature=temperature,

        max_completion_tokens=max_tokens
    )

    content = response.choices[0].message.content or ""

    if not content.strip():
        raise RuntimeError("AI returned an empty response.")

    return content.strip()


# --------------------------------------------------
# PDF PROCESSING
# --------------------------------------------------

def page_chunks(extracted_text, chunk_size=1200, overlap=180):

    chunks = []

    pattern = r"\[Page (\d+)\]\s*(.*?)(?=\n\[Page \d+\]|\Z)"

    for match in re.finditer(pattern, extracted_text, re.S):

        page_no = int(match.group(1))

        page_text = re.sub(
            r"\s+",
            " ",
            match.group(2)
        ).strip()

        start = 0

        while start < len(page_text):

            part = page_text[start:start + chunk_size].strip()

            if len(part) > 35:

                chunks.append({
                    "page": page_no,
                    "text": part
                })

            if start + chunk_size >= len(page_text):
                break

            start += chunk_size - overlap

    return chunks


def retrieve(extracted_text, query, limit=5):

    chunks = page_chunks(extracted_text)

    if not chunks:
        return []

    stop_words = {
        "the", "and", "for", "with", "what",
        "this", "that", "from", "about",
        "explain", "please"
    }

    terms = [
        term.lower()
        for term in re.findall(r"[\w'-]{3,}", query)
        if term.lower() not in stop_words
    ]

    if not terms:
        return chunks[:limit]

    scored = []

    for index, chunk in enumerate(chunks):

        text = chunk["text"].lower()

        score = sum(
            text.count(term) * (1.0 + min(len(term), 10) / 20)
            for term in terms
        )

        if score:

            scored.append((
                score,
                -index,
                chunk
            ))

    scored.sort(
        key=lambda item: (item[0], item[1]),
        reverse=True
    )

    chosen = [
        item[2]
        for item in scored[:limit]
    ]

    return chosen or chunks[:min(2, limit)]


# --------------------------------------------------
# CHAT HISTORY
# --------------------------------------------------

def save_chat(doc_id, role, content):

    with db() as conn:

        conn.execute(
            """
            INSERT INTO chats
            (document_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (doc_id, role, content, now_iso())
        )


# --------------------------------------------------
# QUIZ JSON VALIDATION
# --------------------------------------------------

def clean_json_array(raw):

    raw = raw.strip()

    raw = re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        raw,
        flags=re.I
    )

    start = raw.find("[")
    end = raw.rfind("]")

    if start < 0 or end < start:
        raise ValueError("AI did not return valid quiz JSON.")

    parsed = json.loads(raw[start:end + 1])

    if not isinstance(parsed, list):
        raise ValueError("Invalid quiz format.")

    valid = []

    for item in parsed:

        if not isinstance(item, dict):
            continue

        options = item.get("options")
        answer = item.get("answer")

        if (
            isinstance(item.get("question"), str)
            and isinstance(options, list)
            and len(options) == 4
            and isinstance(answer, int)
            and 0 <= answer < 4
        ):

            valid.append({
                "question": item["question"],
                "options": [str(x) for x in options],
                "answer": answer,
                "explanation": str(item.get("explanation", ""))
            })

    if not valid:
        raise ValueError("No usable quiz questions were generated.")

    return valid


# --------------------------------------------------
# HOME PAGE
# --------------------------------------------------

@app.route("/")
def home():

    return render_template("index.html")


# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.route("/api/health")
def health():

    key_ready = bool(
        os.getenv("GROQ_API_KEY", "").strip()
    )

    return jsonify({
        "ok": True,
        "ai_enabled": key_ready,
        "provider": "Groq",
        "model": MODEL,
        "message": (
            "Groq configuration ready"
            if key_ready
            else "Add GROQ_API_KEY to .env"
        )
    })


# --------------------------------------------------
# PDF UPLOAD
# --------------------------------------------------

@app.route("/api/upload", methods=["POST"])
def upload_pdf():

    file = request.files.get("file")

    if not file or not file.filename:

        return jsonify({
            "error": "Please select a PDF first."
        }), 400

    filename = secure_filename(file.filename)

    if (
        not filename
        or "." not in filename
        or filename.rsplit(".", 1)[1].lower() not in ALLOWED_EXTENSIONS
    ):

        return jsonify({
            "error": "Only PDF files are supported."
        }), 400

    doc_id = uuid.uuid4().hex

    stored_name = f"{doc_id}.pdf"

    path = UPLOAD_DIR / stored_name

    file.save(path)

    try:

        if (
            path.stat().st_size < 5
            or path.read_bytes()[:5] != b"%PDF-"
        ):

            raise ValueError("Uploaded file is not a valid PDF.")

        with fitz.open(path) as pdf:

            if pdf.is_encrypted:

                raise ValueError(
                    "Password-protected PDFs are not supported."
                )

            page_text = [
                page.get_text("text")
                for page in pdf
            ]

            page_count = len(pdf)

        extracted = "\n\n".join(
            f"[Page {i + 1}]\n{txt}"
            for i, txt in enumerate(page_text)
        )

        if not extracted.strip():

            raise ValueError(
                "No selectable text found. Scanned PDFs require OCR."
            )

        with db() as conn:

            conn.execute(
                """
                INSERT INTO documents
                (
                    id, filename, stored_name,
                    page_count, char_count,
                    extracted_text, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    filename,
                    stored_name,
                    page_count,
                    len(extracted),
                    extracted,
                    now_iso()
                )
            )

        session["document_id"] = doc_id

        return jsonify({
            "ok": True,
            "document": {
                "id": doc_id,
                "filename": filename,
                "pages": page_count,
                "characters": len(extracted),
                "preview": extracted[:650]
            }
        })

    except Exception as exc:

        path.unlink(missing_ok=True)

        app.logger.warning(
            "PDF upload failed: %s",
            exc
        )

        return jsonify({
            "error": str(exc)
        }), 400


# --------------------------------------------------
# CURRENT DOCUMENT
# --------------------------------------------------

@app.route("/api/document")
def current_document():

    doc = get_document(
        session.get("document_id")
    )

    if not doc:

        return jsonify({
            "document": None
        })

    return jsonify({
        "document": {
            "id": doc["id"],
            "filename": doc["filename"],
            "pages": doc["page_count"],
            "characters": doc["char_count"]
        }
    })


# --------------------------------------------------
# AI CHAT - ENGLISH ONLY
# --------------------------------------------------

@app.route("/api/ask", methods=["POST"])
@limiter.limit("20 per hour")
def ask():

    data = request.get_json(silent=True) or {}

    question = (
        data.get("question") or ""
    ).strip()[:1500]

    doc_id = session.get("document_id")

    doc = get_document(doc_id)

    if not doc:

        return jsonify({
            "error": "Please upload a PDF first."
        }), 400

    if not question:

        return jsonify({
            "error": "Question cannot be empty."
        }), 400

    context = retrieve(
        doc["extracted_text"],
        question,
        limit=6
    )

    if not context:

        return jsonify({
            "error": "Could not retrieve readable PDF text."
        }), 400

    context_text = "\n\n".join(
        f"[PDF page {c['page']}] {c['text']}"
        for c in context
    )

    system = """
You are StudyMind AI, an expert college-level study tutor.

MANDATORY LANGUAGE RULES:
1. Always respond in English only.
2. Never use Hindi, Hinglish, or Devanagari.
3. Even if the student asks in Hindi, answer in clear English.
4. Do not translate your answer into Hindi.

ANSWER QUALITY:
- Answer the exact question directly.
- Explain concepts step by step.
- Use clear headings and bullet points.
- Define important technical terms.
- Give examples wherever supported by the PDF.
- Use simple but academically correct English.
- Base factual claims only on the supplied PDF excerpts.
- Never invent facts or page references.
- If the PDF does not contain the answer, clearly say so.
- Mention relevant PDF page numbers.
- Avoid unnecessary repetition.

Your goal is to provide accurate, detailed,
well-organized university-level explanations.
"""

    user_prompt = f"""
PDF EXCERPTS:

{context_text}

STUDENT QUESTION:

{question}

Remember: Your complete answer must be in English only.
"""

    try:

        answer = generate_ai(
            system,
            user_prompt,
            max_tokens=1800
        )

        save_chat(doc_id, "user", question)

        save_chat(doc_id, "assistant", answer)

        return jsonify({
            "answer": answer,
            "ai": True,
            "sources": [
                {
                    "page": c["page"],
                    "text": c["text"][:220]
                }
                for c in context
            ]
        })

    except Exception as exc:

        app.logger.exception("Groq ask failed")

        return jsonify({
            "error": f"Groq API error: {str(exc)[:260]}"
        }), 502


# --------------------------------------------------
# AI NOTES / SUMMARY - ENGLISH ONLY
# --------------------------------------------------

@app.route("/api/summary", methods=["POST"])
@limiter.limit("5 per hour")
def summary():

    doc = get_document(
        session.get("document_id")
    )

    if not doc:

        return jsonify({
            "error": "Please upload a PDF first."
        }), 400

    chunks = page_chunks(
        doc["extracted_text"]
    )

    selected = chunks[:18]

    source = "\n\n".join(
        f"[Page {c['page']}] {c['text']}"
        for c in selected
    )[:18000]

    system = """
You are StudyMind AI, an expert academic note-maker.

MANDATORY LANGUAGE RULES:
- Write all notes in English only.
- Never use Hindi, Hinglish, or Devanagari.
- Use professional and clear academic English.

NOTES REQUIREMENTS:
- Start with a short document overview.
- Organize notes topic-wise.
- Use clear headings and subheadings.
- Explain every important concept.
- Include important definitions.
- Include principles, processes and formulas
  when present in the PDF.
- Include examples when available in the source.
- Highlight key points.
- Include important exam topics.
- Preserve technical terminology from the PDF.
- End with a quick revision section.
- Do not add unsupported facts.
- Do not skip important information.
- Use clean Markdown formatting.
- Avoid vague or overly short summaries.

Create detailed, useful, exam-oriented notes.
"""

    prompt = f"""
Create comprehensive and well-organized study notes.

Use headings, subheadings, bullet points,
definitions and numbered steps wherever useful.

Write everything in English only.

PDF TEXT:

{source}
"""

    try:

        result = generate_ai(
            system,
            prompt,
            max_tokens=2600,
            temperature=0.25
        )

        return jsonify({
            "summary": result,
            "ai": True
        })

    except Exception as exc:

        app.logger.exception("Groq summary failed")

        return jsonify({
            "error": f"Groq API error: {str(exc)[:260]}"
        }), 502


# --------------------------------------------------
# AI QUIZ - ENGLISH ONLY
# --------------------------------------------------

@app.route("/api/quiz", methods=["POST"])
@limiter.limit("10 per hour")
def quiz():

    doc = get_document(
        session.get("document_id")
    )

    if not doc:

        return jsonify({
            "error": "Please upload a PDF first."
        }), 400

    data = request.get_json(silent=True) or {}

    try:

        count = max(
            3,
            min(10, int(data.get("count", 5)))
        )

    except (TypeError, ValueError):

        count = 5

    chunks = page_chunks(
        doc["extracted_text"]
    )

    source = "\n\n".join(
        f"[Page {c['page']}] {c['text']}"
        for c in chunks[:22]
    )[:19000]

    system = """
You are StudyMind AI, an expert university-level MCQ creator.

MANDATORY LANGUAGE RULES:
- All questions must be in English.
- All four options must be in English.
- All explanations must be in English.
- Never use Hindi, Hinglish, or Devanagari.

QUIZ REQUIREMENTS:
- Create academically accurate questions.
- Base every question strictly on the supplied PDF.
- Test understanding as well as memorization.
- Include easy, medium and difficult questions.
- Provide exactly four options.
- Only one option must be correct.
- Make incorrect options realistic and meaningful.
- Give a clear explanation for every correct answer.
- Avoid duplicate questions.
- Never invent facts.
- Return valid JSON only.
- Do not include Markdown code fences.
"""

    prompt = f"""
Create exactly {count} multiple-choice questions.

Write every question, option and explanation in English only.

Return ONLY a valid JSON array.

Each item must follow this exact structure:

{{
    "question": "Question text",
    "options": [
        "Option A",
        "Option B",
        "Option C",
        "Option D"
    ],
    "answer": 0,
    "explanation": "Explanation of the correct answer"
}}

The answer value must be the zero-based index
of the correct option.

PDF TEXT:

{source}
"""

    try:

        raw = generate_ai(
            system,
            prompt,
            max_tokens=2600,
            temperature=0.2
        )

        questions = clean_json_array(raw)[:count]

        if len(questions) < 3:

            raise ValueError(
                "AI generated too few questions. Try again."
            )

        return jsonify({
            "questions": questions,
            "ai": True
        })

    except Exception as exc:

        app.logger.exception("Groq quiz failed")

        return jsonify({
            "error": f"Quiz generation failed: {str(exc)[:260]}"
        }), 502


# --------------------------------------------------
# CHAT HISTORY
# --------------------------------------------------

@app.route("/api/history")
def history():

    doc_id = session.get("document_id")

    if not doc_id:

        return jsonify({
            "messages": []
        })

    with db() as conn:

        rows = conn.execute(
            """
            SELECT role, content, created_at
            FROM chats
            WHERE document_id=?
            ORDER BY id DESC
            LIMIT 40
            """,
            (doc_id,)
        ).fetchall()

    return jsonify({
        "messages": [
            dict(row)
            for row in reversed(rows)
        ]
    })


# --------------------------------------------------
# DELETE DOCUMENT
# --------------------------------------------------

@app.route("/api/delete", methods=["POST"])
def delete_document():

    doc_id = session.get("document_id")

    doc = get_document(doc_id)

    if doc:

        (UPLOAD_DIR / doc["stored_name"]).unlink(
            missing_ok=True
        )

        with db() as conn:

            conn.execute(
                "DELETE FROM chats WHERE document_id=?",
                (doc_id,)
            )

            conn.execute(
                "DELETE FROM documents WHERE id=?",
                (doc_id,)
            )

    session.pop("document_id", None)

    return jsonify({
        "ok": True
    })


# --------------------------------------------------
# ERROR HANDLERS
# --------------------------------------------------

@app.errorhandler(413)
def too_large(_error):

    return jsonify({
        "error": f"File too large. Maximum {MAX_UPLOAD_MB} MB allowed."
    }), 413


@app.errorhandler(500)
def server_error(_error):

    return jsonify({
        "error": "Unexpected server error. Check terminal logs."
    }), 500


# --------------------------------------------------
# RUN APPLICATION
# --------------------------------------------------

if __name__ == "__main__":

    port = int(os.getenv("PORT", "5000"))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=os.getenv("FLASK_DEBUG", "true").lower() == "true"
    )
