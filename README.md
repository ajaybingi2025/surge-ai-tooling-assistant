# Surge AI Tooling Assistant

> AI-assisted RFQ, engineering drawing, and CNC cutting-tool analysis for manufacturing workflows.

**Surge AI Tooling Assistant** is a full-stack AI application built for **Surge Engineers** to automate the first-pass analysis of customer RFQs and engineering drawings.

The application can read RFQ email content, process PDF and scanned drawing attachments, extract machining features using OCR, clean noisy engineering text, remove duplicate feature detections, and generate preliminary CNC cutting-tool recommendations with alternatives, risks, and missing-information checks.

The goal is **not to replace an application engineer**, but to reduce repetitive RFQ analysis and give engineers a structured starting point for tooling decisions.

## Live Demo

**Frontend:**  
https://surge-ai-tooling-assistant.vercel.app

**API Backend:**  
https://surge-ai-tooling-assistant-1.onrender.com

**API Health:**  
https://surge-ai-tooling-assistant-1.onrender.com/health

---

## Problem

Cutting-tool RFQs often arrive as a combination of:

- Customer email content
- Engineering drawing PDFs
- Scanned drawings and images
- Multiple machining operations such as OP10 and OP20
- Tool-holder/adaptor requirements such as BT50
- Dimensions, tolerances, threads, holes, bores, and manufacturing notes

An application engineer normally has to manually inspect this information before deciding which cutting tools should be considered.

Surge AI Tooling Assistant creates an AI-assisted first-pass workflow:

```text
RFQ Email
   +
Engineering Drawings / Attachments
        |
        v
RFQ Information Extraction
        |
        v
PDF / Image Processing
        |
        v
Tesseract OCR
        |
        v
Engineering OCR Cleanup
        |
        v
Machining Feature Extraction
        |
        v
Feature Normalization & Deduplication
        |
        v
RFQ Package Analysis
        |
        v
Cutting Tool Recommendations
        |
        v
Engineer Verification
```

---

## Key Features

### RFQ Email Understanding

Paste a customer's RFQ email and automatically extract structured information such as:

- Customer
- Contact person
- Component
- Required operations
- Machine adaptor
- Delivery requirements
- Special instructions
- Required technical outputs
- Missing information

Groq is used for structured LLM extraction with rule-based fallback behavior.

---

### Unified Attachment Processing

Upload technical files through a single interface.

Supported formats include:

- PDF
- DOCX
- TXT
- PNG
- JPG / JPEG
- WEBP
- BMP
- TIFF

The backend automatically determines whether normal text extraction, OCR, or both should be used.

---

### Engineering Drawing OCR

Scanned drawings and image-based PDFs are processed using:

- **Tesseract OCR**
- **PyMuPDF**
- **Pillow**
- Image preprocessing
- Engineering-specific regex cleanup

PDF pages are rendered as high-resolution images before OCR processing.

---

### Engineering OCR Cleanup

Mechanical drawings frequently produce noisy OCR.

For example:

```text
Raw OCR
Wi2 X 1.75-6H THO YF 20.00
6X BIC.30
```

The cleanup pipeline can normalize common OCR errors into candidates such as:

```text
M12 X 1.75-6H THRU DEPTH 20.00
6X Ø10.30
```

Engineering-specific correction rules handle common confusion involving:

- `M / W`
- `1 / I / l`
- `Ø / B / 0`
- Thread callouts
- Diameter callouts
- THRU terminology
- Depth indicators
- Quantity notation

All OCR-derived dimensions still require engineer verification.

---

### Machining Feature Extraction

The application converts cleaned drawing information into structured machining-feature candidates.

Example:

```json
{
  "feature_type": "Internal Thread",
  "size": "M12 X 1.75-6H",
  "quantity": 6,
  "depth": "20.00",
  "tolerance": "6H",
  "hole_type": "Through",
  "confidence": "Medium"
}
```

Another example:

```json
{
  "feature_type": "Hole",
  "size": "Ø10.30",
  "quantity": 6,
  "confidence": "Medium"
}
```

The current system supports first-pass identification of features such as:

- Holes
- Internal threads
- Bores
- Faces
- Chamfers

---

### Intelligent Duplicate Removal

OCR and LLM extraction may identify the same feature multiple times.

For example:

```text
M12
M12 X 1.75-6H
```

The application scores competing candidates using factors such as:

- Completeness of size information
- Thread pitch
- Thread tolerance/class
- Quantity
- Depth
- OCR extraction method
- Confidence
- Source information

The weaker candidate can then be discarded.

Example:

```text
KEPT
M12 X 1.75-6H
Qty: 6
Depth: 20.00

REMOVED
M12
Qty: 1
```

The removed duplicates remain visible in package-analysis results for transparency.

---

### RFQ Package Analysis

The `/analyze-rfq-package` workflow combines the RFQ and drawing analysis into a cleaner final pipeline.

It:

1. Receives extracted drawing features
2. Normalizes feature types
3. Removes invalid candidates
4. Merges duplicate features
5. Preserves the strongest available dimensions
6. Applies machining context
7. Generates tool recommendations
8. Returns warnings and removed duplicates

This prevents raw OCR output from being treated directly as a final tooling decision.

---

### Cutting Tool Recommendation Engine

The recommendation engine considers inputs such as:

- Feature type
- Feature size
- Quantity
- Material
- Depth
- Tolerance
- Blind/through condition
- Surface finish
- Coolant availability
- Machine adaptor
- Attachment context

The application can suggest tooling categories such as:

- Machine taps
- Thread mills
- Solid carbide drills
- Indexable drills
- Rough boring tools
- Finish boring tools
- Face mills
- Chamfering tools

Recommendations include a **primary option** and, when applicable, **alternative tooling strategies**.

---

### Engineer Quick Review

Instead of returning only an AI-generated tool name, each result can contain:

- Recommended tool
- Recommended decision
- When to use it
- Alternative options
- Advantages
- Limitations
- Missing information
- Main machining risks
- Machine adaptor considerations
- Confidence
- Engineer verification requirement

Example:

```text
Feature
M12 X 1.75-6H Internal Thread

Primary Recommendation
M12 x 1.75 Machine Tap

Alternative
M12 x 1.75 Thread Mill

Material
Cast Iron

Considerations
- Pre-drill size
- Coolant availability
- Tapping cycle availability
- Required tool life

Engineer Verification
Required
```

---

## Tech Stack

### AI / LLM

| Technology | Usage |
|---|---|
| Groq API | LLM inference |
| Llama models through Groq | RFQ extraction and reasoning |
| Tesseract OCR | Scanned drawing text recognition |
| Rule-based engineering logic | Known-feature tooling recommendations |
| Regex normalization | Engineering OCR cleanup and feature extraction |

### Backend

| Technology | Usage |
|---|---|
| Python | Backend language |
| FastAPI | REST API |
| Pydantic | Request/response validation |
| Uvicorn | ASGI server |
| PyMuPDF | PDF parsing and page rendering |
| Pillow | Image preprocessing |
| pytesseract | Python OCR integration |
| python-docx | DOCX extraction |
| python-dotenv | Environment configuration |

### Frontend

| Technology | Usage |
|---|---|
| React | User interface |
| Vite | Frontend tooling/build |
| JavaScript | Application logic |
| Axios | API communication |
| Lucide React | UI icons |
| Custom CSS | Responsive Surge Engineers UI |

### Deployment

| Platform | Usage |
|---|---|
| Vercel | React/Vite frontend |
| Render | FastAPI backend |
| Docker | Backend container with Tesseract |
| GitHub | Source control and deployment integration |

---

## Architecture

```text
                         SURGE AI TOOLING ASSISTANT

┌───────────────────────────────────────────────────────────────────┐
│                         React Frontend                            │
│                                                                   │
│  RFQ Input    Attachment Upload    Analysis    Tool Suggestions   │
└──────────────────────────────┬────────────────────────────────────┘
                               │
                               │ REST / JSON
                               ▼
┌───────────────────────────────────────────────────────────────────┐
│                         FastAPI Backend                           │
├───────────────────────────────────────────────────────────────────┤
│                                                                   │
│  RFQ Extraction             Attachment Processing                 │
│       │                              │                            │
│       ▼                              ▼                            │
│  Groq / Rules          PyMuPDF + Pillow + Tesseract               │
│                                      │                            │
│                                      ▼                            │
│                             OCR Normalization                     │
│                                      │                            │
│                                      ▼                            │
│                          Feature Extraction                       │
│                                      │                            │
│                                      ▼                            │
│                         Feature Deduplication                     │
│                                      │                            │
│                                      ▼                            │
│                       RFQ Package Analysis                        │
│                                      │                            │
│                                      ▼                            │
│                     Tool Recommendation Engine                    │
│                                                                   │
└───────────────────────────────────────────────────────────────────┘
```

---

## API Overview

Important endpoints include:

```text
GET  /health
POST /extract-rfq
POST /upload-attachment
POST /upload-drawing-ocr
POST /extract-features-from-ocr
POST /analyze-rfq-package
POST /suggest-tool
POST /detect-common-tools
```

### Health Check

```text
GET /health
```

Example:

```json
{
  "status": "ok",
  "llm_provider": "Groq",
  "llm_available": true,
  "ocr_provider": "Tesseract",
  "ocr_available": true
}
```

---

## Project Structure

```text
surge-ai-tooling-assistant/
│
├── backend/
│   ├── main.py
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── uploads/
│   └── ocr_uploads/
│
├── frontend/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── App.css
│   │   └── main.jsx
│   ├── package.json
│   └── vite.config.js
│
├── .gitignore
└── README.md
```

Generated upload directories and environment files are excluded from source control.

---

## Running Locally

### 1. Clone the repository

```bash
git clone https://github.com/ajaybingi2025/surge-ai-tooling-assistant.git
cd surge-ai-tooling-assistant
```

### 2. Configure the backend

```bash
cd backend
python -m venv venv
```

Windows:

```powershell
.\venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create:

```text
backend/.env
```

Add:

```env
GROQ_API_KEY=your_groq_api_key
```

Tesseract OCR must also be installed on the host system for local OCR processing.

Start FastAPI:

```bash
uvicorn main:app --reload
```

Backend:

```text
http://127.0.0.1:8000
```

Swagger API documentation:

```text
http://127.0.0.1:8000/docs
```

### 3. Start the frontend

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

Frontend:

```text
http://localhost:5173
```

---

## Docker Backend

The deployed backend uses Docker so the Tesseract system dependency can be installed consistently.

The container includes:

```text
Python
FastAPI dependencies
Tesseract OCR
English Tesseract language data
Poppler utilities
```

Build locally with:

```bash
cd backend
docker build -t surge-ai-tooling-backend .
```

Run:

```bash
docker run -p 8000:8000 -e GROQ_API_KEY=your_key surge-ai-tooling-backend
```

---

## Safety & Engineering Validation

This application is a **decision-support prototype**, not an autonomous cutting-tool selection system.

Engineering drawings may contain:

- OCR errors
- Ambiguous dimensions
- Missing tolerances
- Unclear feature relationships
- Machine-specific constraints
- Fixture constraints
- Material conditions not captured in the RFQ

Therefore:

> **All extracted dimensions, machining features, cutting-tool recommendations, cutting parameters, and final tooling decisions must be reviewed and approved by a qualified application/manufacturing engineer before production use.**

---

## Current Limitations

- OCR primarily understands drawing text rather than full CAD geometry.
- Complex dimension-to-feature relationships can be ambiguous.
- Tool recommendations currently operate mainly at tooling-category/application level.
- Exact manufacturer catalogue/SKU selection is not yet fully integrated.
- Drawing interpretation remains dependent on scan quality.
- Operation assignment may require engineer correction when drawings do not clearly identify OP10/OP20.
- Cutting parameters require additional application-specific validation.

---

## Future Improvements

Planned directions include:

- Vision-language model integration for direct engineering drawing understanding
- Hybrid OCR + vision model analysis
- Drawing-region and callout detection using OCR bounding boxes
- Better dimension-to-geometry association
- Manufacturer catalogue retrieval
- Tungaloy product-family integration
- Wohlhaupter boring-tool knowledge
- ZECHA precision-tool knowledge
- RAG-based tooling catalogue search
- Exact tool/SKU recommendations
- Material-specific cutting parameter recommendations
- Tool assembly suggestions
- Improved operation recognition
- Better confidence scoring
- Engineer feedback loop for improving recommendations

A future architecture could combine:

```text
Engineering Drawing
        |
        ├── OCR Engine
        |
        ├── Vision-Language Model
        |
        └── Drawing Feature Parser
                  |
                  ▼
          Normalized Features
                  |
                  ▼
        Tool Catalogue Retrieval
                  |
                  ▼
            LLM Reasoning
                  |
                  ▼
       Engineer-Reviewed Suggestion
```

---

## Why This Project Matters

This project explores how **AI, OCR, document intelligence, full-stack software engineering, and manufacturing domain knowledge** can be combined to assist real industrial workflows.

Rather than treating an LLM as the entire solution, the application combines:

```text
LLM reasoning
+
OCR
+
engineering rules
+
regex normalization
+
feature scoring
+
duplicate removal
+
human verification
```

This hybrid approach provides more structured and explainable first-pass analysis for manufacturing RFQs.

---

## Author

**Ajay Bingi**

M.S. Data Science, Analytics & Engineering  
Arizona State University

GitHub: [ajaybingi2025](https://github.com/ajaybingi2025)

LinkedIn: [Ajay Bingi](https://www.linkedin.com/in/ajaybingi)

---

## Disclaimer

Surge AI Tooling Assistant is currently an engineering-assistance prototype. Recommendations generated by the system should not be used directly for manufacturing, purchasing, machine setup, or production without verification by qualified engineering personnel.
