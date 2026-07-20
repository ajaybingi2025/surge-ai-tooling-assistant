from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
from groq import Groq
from PIL import Image, ImageEnhance, ImageFilter
import pytesseract
import os
import re
import json
import shutil
import fitz
import docx
import io

load_dotenv()

app = FastAPI(title="Surge AI Tooling Assistant")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "https://surge-ai-tooling-assistant.vercel.app",
    ],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

groq_api_key = os.getenv("GROQ_API_KEY")
groq_client = Groq(api_key=groq_api_key) if groq_api_key else None

UPLOAD_FOLDER = "uploads"
OCR_UPLOAD_FOLDER = "ocr_uploads"

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OCR_UPLOAD_FOLDER, exist_ok=True)

TESSERACT_PATHS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]

for possible_path in TESSERACT_PATHS:
    if os.path.exists(possible_path):
        pytesseract.pytesseract.tesseract_cmd = possible_path
        break


class RFQRequest(BaseModel):
    rfq_text: str


class FeatureRequest(BaseModel):
    feature_type: str
    size: str
    quantity: int
    operation: str
    material: str = ""
    depth: str = ""
    tolerance: str = ""
    hole_type: str = "Not sure"
    surface_finish: str = ""
    coolant: str = "Not sure"
    machine_adaptor: str = ""
    attachment_context: str = ""


class CommonToolRequest(BaseModel):
    tool_suggestions: list


class QuotationDraftRequest(BaseModel):
    extracted_data: dict | None = None
    tool_suggestions: list
    common_tool_result: dict | None = None


@app.get("/")
def home():
    return {"message": "Surge AI Tooling Assistant backend is running"}


@app.get("/health")
def health():
    tesseract_available = False
    tesseract_message = "Not checked"

    try:
        version = pytesseract.get_tesseract_version()
        tesseract_available = True
        tesseract_message = str(version)
    except Exception as error:
        tesseract_available = False
        tesseract_message = str(error)

    return {
        "status": "ok",
        "llm_provider": "Groq",
        "llm_available": groq_client is not None,
        "ocr_provider": "Tesseract",
        "ocr_available": tesseract_available,
        "ocr_message": tesseract_message,
    }


def clean_json_response(content: str):
    cleaned = content.strip()

    if cleaned.startswith("```json"):
        cleaned = cleaned.replace("```json", "", 1).strip()

    if cleaned.startswith("```"):
        cleaned = cleaned.replace("```", "", 1).strip()

    if cleaned.endswith("```"):
        cleaned = cleaned[:-3].strip()

    return cleaned


def extract_text_from_pdf(file_path: str):
    text_parts = []

    try:
        pdf_document = fitz.open(file_path)

        for page_index in range(len(pdf_document)):
            page = pdf_document[page_index]
            page_text = page.get_text()
            if page_text:
                text_parts.append(page_text)

        pdf_document.close()
    except Exception as error:
        print("PDF text extraction failed:")
        print(error)

    return "\n".join(text_parts).strip()


def extract_text_from_docx(file_path: str):
    text_parts = []

    try:
        document = docx.Document(file_path)

        for paragraph in document.paragraphs:
            if paragraph.text.strip():
                text_parts.append(paragraph.text.strip())
    except Exception as error:
        print("DOCX text extraction failed:")
        print(error)

    return "\n".join(text_parts).strip()


def extract_text_from_txt(file_path: str):
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as file:
            return file.read().strip()
    except Exception as error:
        print("TXT text extraction failed:")
        print(error)
        return ""


def extract_text_from_file(file_path: str, filename: str):
    lower_name = filename.lower()

    if lower_name.endswith(".pdf"):
        return extract_text_from_pdf(file_path)

    if lower_name.endswith(".docx"):
        return extract_text_from_docx(file_path)

    if lower_name.endswith(".txt"):
        return extract_text_from_txt(file_path)

    return ""


@app.post("/upload-attachment")
async def upload_attachment(file: UploadFile = File(...)):
    safe_filename = file.filename.replace(" ", "_")
    file_path = os.path.join(UPLOAD_FOLDER, safe_filename)

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    extracted_text = extract_text_from_file(file_path, safe_filename)

    preview_text = extracted_text[:3000]

    if not extracted_text:
        preview_text = (
            "No text could be extracted from this file. "
            "If this is a scanned drawing/image PDF, OCR or drawing-specific processing is needed later."
        )

    return {
        "filename": safe_filename,
        "file_path": file_path,
        "content_type": file.content_type,
        "text_extracted": bool(extracted_text),
        "character_count": len(extracted_text),
        "preview_text": preview_text,
        "full_text": extracted_text[:12000],
    }


def preprocess_image_for_ocr(image: Image.Image):
    image = image.convert("RGB")

    max_width = 3500
    if image.width > max_width:
        ratio = max_width / image.width
        new_height = int(image.height * ratio)
        image = image.resize((max_width, new_height))

    image = image.convert("L")

    contrast = ImageEnhance.Contrast(image)
    image = contrast.enhance(2.0)

    sharpness = ImageEnhance.Sharpness(image)
    image = sharpness.enhance(2.0)

    image = image.filter(ImageFilter.MedianFilter(size=3))

    return image


def run_ocr_on_image(image: Image.Image):
    processed_image = preprocess_image_for_ocr(image)

    config = "--oem 3 --psm 6"

    try:
        text = pytesseract.image_to_string(processed_image, config=config)
        return text.strip()
    except Exception as error:
        print("OCR failed:")
        print(error)
        return ""


def render_pdf_page_to_image(page):
    zoom = 3.0
    matrix = fitz.Matrix(zoom, zoom)
    pixmap = page.get_pixmap(matrix=matrix, alpha=False)
    image_bytes = pixmap.tobytes("png")
    image = Image.open(io.BytesIO(image_bytes))
    return image


def run_ocr_on_pdf(file_path: str):
    page_results = []
    full_text_parts = []

    try:
        pdf_document = fitz.open(file_path)

        for page_index in range(len(pdf_document)):
            page = pdf_document[page_index]
            image = render_pdf_page_to_image(page)
            page_text = run_ocr_on_image(image)

            page_result = {
                "page": page_index + 1,
                "character_count": len(page_text),
                "text": page_text,
            }

            page_results.append(page_result)

            if page_text:
                full_text_parts.append(f"--- Page {page_index + 1} ---\n{page_text}")

        pdf_document.close()
    except Exception as error:
        print("PDF OCR failed:")
        print(error)

    return {
        "page_results": page_results,
        "full_text": "\n\n".join(full_text_parts).strip(),
    }


def run_ocr_on_image_file(file_path: str):
    try:
        image = Image.open(file_path)
        text = run_ocr_on_image(image)

        return {
            "page_results": [
                {
                    "page": 1,
                    "character_count": len(text),
                    "text": text,
                }
            ],
            "full_text": text,
        }
    except Exception as error:
        print("Image OCR failed:")
        print(error)
        return {
            "page_results": [],
            "full_text": "",
        }


def clean_ocr_text(text: str):
    text = text.replace("\x0c", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def find_possible_drawing_features(ocr_text: str):
    text = clean_ocr_text(ocr_text)

    possible_features = []

    thread_patterns = [
        r"\bM\s*\d+\s*[xX]\s*\d+(?:\.\d+)?\b",
        r"\bM\s*\d+\b",
    ]

    hole_patterns = [
        r"(?:Ø|⌀|DIA|Dia|dia|DIAMETER|Diameter)\s*\d+(?:\.\d+)?",
        r"\b\d+\s*[xX]\s*(?:Ø|⌀)\s*\d+(?:\.\d+)?",
        r"\b\d+\s*(?:HOLES|Holes|holes)\b",
    ]

    quantity_patterns = [
        r"\b\d+\s*[xX]\b",
        r"\b\d+\s*nos\b",
        r"\b\d+\s*NOS\b",
    ]

    surface_patterns = [
        r"\bRa\s*\d+(?:\.\d+)?\b",
        r"\bRz\s*\d+(?:\.\d+)?\b",
    ]

    tolerance_patterns = [
        r"[±]\s*\d+(?:\.\d+)?",
        r"\+/-\s*\d+(?:\.\d+)?",
        r"\bH7\b",
        r"\bH6\b",
        r"\bh7\b",
        r"\bh6\b",
    ]

    adaptor_patterns = [
        r"\bBT\s*50\b",
        r"\bBT50\b",
        r"\bHSK\b",
    ]

    operation_patterns = [
        r"\bOP\s*10\b",
        r"\bOP\s*20\b",
        r"\bOP\s*30\b",
        r"\bOP10\b",
        r"\bOP20\b",
        r"\bOP30\b",
    ]

    def add_matches(patterns, feature_type):
        for pattern in patterns:
            matches = re.findall(pattern, text)
            for match in matches:
                value = match if isinstance(match, str) else " ".join(match)
                value = value.strip()
                if value:
                    possible_features.append(
                        {
                            "type": feature_type,
                            "value": value,
                            "confidence": "OCR candidate - engineer verification required",
                        }
                    )

    add_matches(thread_patterns, "Thread / tapping candidate")
    add_matches(hole_patterns, "Hole / drilling candidate")
    add_matches(quantity_patterns, "Quantity candidate")
    add_matches(surface_patterns, "Surface finish candidate")
    add_matches(tolerance_patterns, "Tolerance candidate")
    add_matches(adaptor_patterns, "Machine adaptor candidate")
    add_matches(operation_patterns, "Operation candidate")

    unique_features = []
    seen = set()

    for item in possible_features:
        key = f"{item['type']}_{item['value']}".lower()
        if key not in seen:
            unique_features.append(item)
            seen.add(key)

    return unique_features[:80]


@app.post("/upload-drawing-ocr")
async def upload_drawing_ocr(file: UploadFile = File(...)):
    safe_filename = file.filename.replace(" ", "_")
    file_path = os.path.join(OCR_UPLOAD_FOLDER, safe_filename)

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    lower_name = safe_filename.lower()

    supported_pdf = lower_name.endswith(".pdf")
    supported_image = lower_name.endswith(
        (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
    )

    if not supported_pdf and not supported_image:
        return {
            "filename": safe_filename,
            "file_path": file_path,
            "ocr_success": False,
            "character_count": 0,
            "full_text": "",
            "preview_text": "Unsupported file type. Please upload PDF, PNG, JPG, JPEG, WEBP, BMP, or TIFF.",
            "page_results": [],
            "possible_features": [],
            "warnings": ["Unsupported file type for OCR."],
        }

    if supported_pdf:
        ocr_result = run_ocr_on_pdf(file_path)
    else:
        ocr_result = run_ocr_on_image_file(file_path)

    full_text = clean_ocr_text(ocr_result.get("full_text", ""))
    page_results = ocr_result.get("page_results", [])

    possible_features = find_possible_drawing_features(full_text)

    warnings = [
        "OCR output may contain mistakes. Engineer must verify all extracted dimensions.",
        "Engineering drawings may require manual feature confirmation before tool suggestion.",
    ]

    if not full_text:
        warnings.append(
            "No OCR text was extracted. Try a clearer PDF/image or higher resolution scan."
        )

    preview_text = full_text[:5000]

    if not preview_text:
        preview_text = "No OCR text extracted."

    return {
        "filename": safe_filename,
        "file_path": file_path,
        "content_type": file.content_type,
        "ocr_success": bool(full_text),
        "character_count": len(full_text),
        "preview_text": preview_text,
        "full_text": full_text[:20000],
        "page_results": page_results,
        "possible_features": possible_features,
        "warnings": warnings,
    }


def rule_based_extract_rfq(text: str):
    lower_text = text.lower()

    customer = "Not found"
    contact_person = "Not found"
    component = "Not found"
    adaptor = "Not found"
    operations = []
    special_notes = []
    required_outputs = []

    if "pitti" in lower_text:
        customer = "PITTI"

    if "shankar" in lower_text:
        contact_person = "Shankar Naidu"

    if "prl acc drive housing" in lower_text:
        component = "PRL ACC Drive Housing"

    adaptor_match = re.search(r"\bBT\s*50\b|\bBT50\b", text, re.IGNORECASE)
    if adaptor_match:
        adaptor = "BT50"

    op_patterns = {
        "OP10": [r"\bOP\s*10\b"],
        "OP20": [r"\bOP\s*20\b", r"\bOP\s*10\s*&\s*20\b", r"\bOP10\s*&\s*20\b"],
        "OP30": [r"\bOP\s*30\b"],
    }

    for op_name, patterns in op_patterns.items():
        for pattern in patterns:
            if re.search(pattern, text, re.IGNORECASE):
                if op_name not in operations:
                    operations.append(op_name)

    if "do not repeat" in lower_text or "common tools" in lower_text:
        special_notes.append("Avoid repeating common tool costs between OP10 and OP20")

    if "end of feb" in lower_text or "feb-2026" in lower_text:
        special_notes.append("Tools required by end of February 2026")

    if "prove out" in lower_text:
        special_notes.append("Tool supplier must prove out tools at PITTI plant")

    if "replace or take back" in lower_text:
        special_notes.append("If tools do not perform, supplier must replace or take back the tools")

    if "operation wise tool list" in lower_text or "operation-wise tool list" in lower_text:
        required_outputs.append("Operation-wise tool list")

    if "tool location" in lower_text or "part drawing" in lower_text:
        required_outputs.append("Tool location shown on part drawing")

    if "cut time" in lower_text:
        required_outputs.append("Cut time for each tool")

    if "tool assembly" in lower_text:
        required_outputs.append("Tool assembly details")

    if "delivery time" in lower_text:
        required_outputs.append("Delivery time for standard and non-standard tools")

    return {
        "customer": customer,
        "contact_person": contact_person,
        "component": component,
        "adaptor": adaptor,
        "operations": operations,
        "special_notes": special_notes,
        "required_outputs": required_outputs,
        "delivery_requirement": "Not found",
        "risk_notes": [],
        "missing_information": [
            "Material",
            "Machine details",
            "Exact operation split",
            "Cutting depth for each feature",
            "Tolerance and surface finish requirements",
        ],
        "raw_text_length": len(text),
        "extraction_method": "Rule-based fallback",
    }


def groq_extract_rfq(text: str):
    if groq_client is None:
        return None

    system_prompt = """
You are an RFQ extraction assistant for a cutting tools and CNC machining quotation application.

Extract structured information from the customer's RFQ email.

Return ONLY valid JSON.
Do not add markdown.
Do not add explanation.

JSON format:
{
  "customer": "string",
  "contact_person": "string",
  "component": "string",
  "adaptor": "string",
  "operations": ["OP10", "OP20"],
  "special_notes": ["string"],
  "required_outputs": ["string"],
  "delivery_requirement": "string",
  "risk_notes": ["string"],
  "missing_information": ["string"]
}

Rules:
- customer means customer company, not contact person.
- contact_person means sender/person name.
- If email domain or signature says pitti.in, customer should be PITTI.
- If something is not found, use "Not found".
- Operations must be normalized like OP10, OP20, OP30.
- Capture common tool instruction clearly.
- Capture prove-out responsibility clearly.
- Capture delivery requirement clearly.
- Capture required quote outputs like operation-wise tool list, cut time, tool assembly, delivery time.
- Add missing information that an application engineer still needs.
"""

    user_prompt = f"""
Extract RFQ details from this email:

{text}
"""

    response = groq_client.chat.completions.create(
        model="llama-3.1-8b-instant",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
    )

    content = response.choices[0].message.content
    cleaned_content = clean_json_response(content)
    data = json.loads(cleaned_content)

    data["raw_text_length"] = len(text)
    data["extraction_method"] = "Groq LLM"

    required_keys = {
        "customer": "Not found",
        "contact_person": "Not found",
        "component": "Not found",
        "adaptor": "Not found",
        "delivery_requirement": "Not found",
    }

    for key, default_value in required_keys.items():
        if key not in data:
            data[key] = default_value

    list_keys = [
        "special_notes",
        "required_outputs",
        "operations",
        "risk_notes",
        "missing_information",
    ]

    for key in list_keys:
        if key not in data or not isinstance(data[key], list):
            data[key] = []

    return data


@app.post("/extract-rfq")
def extract_rfq(request: RFQRequest):
    text = request.rfq_text

    try:
        groq_result = groq_extract_rfq(text)
        if groq_result:
            return groq_result
    except Exception as error:
        print("Groq extraction failed. Using rule-based extraction.")
        print(error)

    return rule_based_extract_rfq(text)


def detect_known_feature(feature_type: str, size: str):
    ft = feature_type.lower()
    sz = size.lower()

    if "thread" in ft or "tap" in ft or "m12" in sz:
        return "thread"

    if "hole" in ft or "drill" in ft:
        return "hole"

    if "bore" in ft or "boring" in ft:
        return "bore"

    if "face" in ft or "facing" in ft or "surface" in ft:
        return "face"

    if "chamfer" in ft:
        return "chamfer"

    return "unknown"


def is_tight_tolerance(tolerance: str):
    value = tolerance.lower()

    tight_words = [
        "tight",
        "precision",
        "close",
        "h7",
        "h6",
        "+/-0.01",
        "±0.01",
        "+/- 0.01",
        "± 0.01",
        "+/-0.02",
        "±0.02",
        "+/- 0.02",
        "± 0.02",
    ]

    return any(word in value for word in tight_words)


def is_blind(hole_type: str):
    return "blind" in hole_type.lower()


def is_through(hole_type: str):
    return "through" in hole_type.lower()


def coolant_is_no(coolant: str):
    return coolant.lower() in ["no", "not available", "dry"]


def build_input_summary(request: FeatureRequest):
    return {
        "depth": request.depth or "Not specified",
        "tolerance": request.tolerance or "Not specified",
        "hole_type": request.hole_type or "Not sure",
        "surface_finish": request.surface_finish or "Not specified",
        "coolant": request.coolant or "Not sure",
        "machine_adaptor": request.machine_adaptor or "Not specified",
    }


def engineering_tool_rules(request: FeatureRequest):
    feature_kind = detect_known_feature(request.feature_type, request.size)
    material = request.material if request.material else "Not specified"

    depth = request.depth.strip()
    tolerance = request.tolerance.strip()
    hole_type = request.hole_type.strip()
    surface_finish = request.surface_finish.strip()
    coolant = request.coolant.strip()
    machine_adaptor = request.machine_adaptor.strip()

    tight = is_tight_tolerance(tolerance)
    blind = is_blind(hole_type)
    no_coolant = coolant_is_no(coolant)

    suggested_tool = "Engineer review required"
    reason = "Feature type is unclear. Application engineer must review drawing and machining requirement."
    confidence = "Low"

    primary_recommendation = {
        "option_name": "Primary Option",
        "tool": "Engineer review required",
        "when_to_use": "Use when feature type or machining requirement is unclear.",
        "pros": ["Prevents wrong tool selection"],
        "cons": ["Needs expert review before quotation"],
    }

    alternatives = []

    missing_information = [
        "Exact feature type",
        "Feature depth",
        "Tolerance",
        "Surface finish",
        "Machine spindle speed and power",
        "Coolant condition",
    ]

    risk_notes = [
        "Final tool selection must be approved by application engineer.",
    ]

    engineer_summary = "Engineer review required because feature details are unclear."

    if feature_kind == "thread":
        if blind or tight or no_coolant:
            suggested_tool = "M12 x 1.75 thread mill / bottoming tap"
            primary_recommendation = {
                "option_name": "Primary Option",
                "tool": "M12 x 1.75 thread mill",
                "when_to_use": "Use when the thread is blind, tolerance is tight, coolant is uncertain, or component damage risk must be reduced.",
                "pros": [
                    "Lower risk of damaging the component compared with tap breakage",
                    "Better control near the bottom of blind holes",
                    "Useful when safer threading is preferred",
                ],
                "cons": [
                    "Longer cycle time than tapping",
                    "Requires helical interpolation",
                    "Programming and setup are more involved",
                ],
            }
            alternatives = [
                {
                    "option_name": "Alternative Option",
                    "tool": "M12 x 1.75 bottoming tap",
                    "when_to_use": "Use for blind holes when tapping is still preferred and full thread depth is required near the bottom.",
                    "pros": [
                        "Useful for blind hole threading",
                        "Faster than thread milling",
                    ],
                    "cons": [
                        "Tap breakage risk remains",
                        "Chip evacuation must be controlled carefully",
                    ],
                },
                {
                    "option_name": "Faster Option",
                    "tool": "M12 x 1.75 machine tap",
                    "when_to_use": "Use only if the hole has enough chip space, setup is stable, and tapping risk is acceptable.",
                    "pros": [
                        "Fast cycle time",
                        "Simple setup",
                        "Economical for standard threads",
                    ],
                    "cons": [
                        "Higher risk if blind hole chip evacuation is poor",
                        "Tap breakage can damage the component",
                    ],
                },
            ]
            reason = (
                "The feature is an M12 x 1.75 internal thread. Because the entered details suggest blind hole, "
                "tight tolerance, or coolant uncertainty, thread milling is safer than using a normal machine tap as first choice."
            )
            engineer_summary = (
                "For this thread, thread mill is safer if the hole is blind, tolerance is tight, or coolant/chip evacuation is uncertain. "
                "Use machine tap only if the hole is through/stable and faster cycle time is required."
            )
        else:
            suggested_tool = "M12 x 1.75 tap / thread mill"
            primary_recommendation = {
                "option_name": "Primary Option",
                "tool": "M12 x 1.75 machine tap",
                "when_to_use": "Use for standard M12 internal threads when the hole is through or has enough chip space, setup is stable, and the machine supports tapping cycle.",
                "pros": [
                    "Fast cycle time",
                    "Simple setup",
                    "Economical for standard thread production",
                ],
                "cons": [
                    "Tap breakage can damage the component",
                    "Chip evacuation can be difficult in blind holes",
                    "One tap is usually limited to one thread size/pitch",
                ],
            }
            alternatives = [
                {
                    "option_name": "Safer Option",
                    "tool": "M12 x 1.75 thread mill",
                    "when_to_use": "Use for blind holes, expensive components, difficult chip evacuation, or when lower breakage risk is preferred.",
                    "pros": [
                        "Lower risk of damaging the component if tool breaks",
                        "Better control near bottom of blind holes",
                        "More flexible than tapping in some applications",
                    ],
                    "cons": [
                        "Longer cycle time than tapping",
                        "Requires helical interpolation",
                        "Programming and setup are more involved",
                    ],
                }
            ]
            reason = (
                "The feature is an M12 x 1.75 internal thread. A machine tap is usually the fastest and most economical "
                "choice for standard through or stable threaded holes. Thread milling remains a safer alternative for blind holes or costly parts."
            )
            engineer_summary = (
                "For a normal through/stable M12 thread, use machine tap as primary. Keep thread mill as safer backup for blind hole or costly part."
            )

        if "cast" in material.lower() or "iron" in material.lower():
            alternatives.append(
                {
                    "option_name": "Not Preferred Option",
                    "tool": "Form tap",
                    "when_to_use": "Usually avoid for cast iron because cast iron is brittle and does not form threads well.",
                    "pros": ["No chip generation in suitable ductile materials"],
                    "cons": [
                        "Generally not suitable for cast iron",
                        "High torque requirement",
                        "Can cause poor thread quality in brittle material",
                    ],
                }
            )

        confidence = "Medium"

        missing_information = [
            "Thread depth" if not depth else "",
            "Blind hole or through hole" if hole_type == "Not sure" else "",
            "Thread tolerance/class" if not tolerance else "",
            "Pre-drill size",
            "Coolant availability" if coolant == "Not sure" else "",
            "Machine tapping cycle availability",
            "Required tool life",
        ]

        missing_information = [item for item in missing_information if item]

        risk_notes = [
            "Tap breakage risk if chip evacuation is poor.",
            "Wrong pre-drill size can cause oversize/undersize thread or tap failure.",
            "Blind holes may require bottoming tap or thread milling strategy.",
            "Cast iron chips/powder must be managed properly.",
        ]

        if no_coolant:
            risk_notes.append("No coolant/dry condition increases heat, tool wear, and chip evacuation risk.")

        if tight:
            risk_notes.append("Tight thread tolerance requires closer process control and inspection.")

    elif feature_kind == "hole":
        if tight or surface_finish:
            suggested_tool = "Solid carbide drill + reamer / boring finish"
            primary_recommendation = {
                "option_name": "Primary Option",
                "tool": "Solid carbide drill followed by reamer",
                "when_to_use": "Use when hole size tolerance or surface finish is tighter than drilling alone can reliably achieve.",
                "pros": [
                    "Better size control",
                    "Better surface finish",
                    "Good for precision holes",
                ],
                "cons": [
                    "Additional tool required",
                    "Additional cycle time",
                    "Requires correct pre-drill allowance",
                ],
            }
            alternatives = [
                {
                    "option_name": "Precision Option",
                    "tool": "Drill followed by boring",
                    "when_to_use": "Use when hole location, roundness, or diameter tolerance is critical.",
                    "pros": [
                        "Better correction of hole geometry",
                        "Good for accurate bores/holes",
                    ],
                    "cons": [
                        "Slower process",
                        "Requires boring tool setup",
                    ],
                },
                {
                    "option_name": "Roughing Option",
                    "tool": "Solid carbide drill",
                    "when_to_use": "Use only if drilling tolerance is acceptable without finishing.",
                    "pros": [
                        "Good productivity",
                        "Simple process",
                    ],
                    "cons": [
                        "May not meet tight tolerance directly",
                    ],
                },
            ]
            reason = (
                "The feature is a hole and the entered tolerance/surface finish details suggest that drilling alone may not be enough. "
                "A reaming or boring finish should be considered after drilling."
            )
            engineer_summary = (
                "For this hole, drill alone may not be enough if tolerance/finish is tight. Use drill + reamer or drill + boring for safer final size."
            )
        else:
            suggested_tool = "Solid carbide drill / indexable drill"
            primary_recommendation = {
                "option_name": "Primary Option",
                "tool": "Solid carbide drill",
                "when_to_use": "Use for accurate smaller holes with good machine rigidity, suitable coolant, and normal depth-to-diameter ratio.",
                "pros": [
                    "Good accuracy",
                    "Good productivity",
                    "Suitable for many standard hole operations",
                ],
                "cons": [
                    "Can be expensive compared to HSS",
                    "Sensitive to poor setup rigidity",
                    "Deep holes may need pecking or special drill geometry",
                ],
            }
            alternatives = [
                {
                    "option_name": "Alternative Option",
                    "tool": "Indexable drill",
                    "when_to_use": "Use for larger holes or rough drilling where replaceable inserts and productivity are important.",
                    "pros": [
                        "Replaceable inserts",
                        "Good for larger diameters",
                        "Economical for production rough drilling",
                    ],
                    "cons": [
                        "May not achieve tight tolerance directly",
                        "Often needs finishing operation",
                        "Needs stable machine and setup",
                    ],
                }
            ]
            reason = (
                "The feature is a hole. Solid carbide drilling is usually suitable for accurate smaller holes. "
                "Indexable drilling may be considered for larger or rough holes."
            )
            engineer_summary = (
                "For a normal hole with no tight tolerance entered, use solid carbide drill as primary. Use indexable drill for larger/rough holes."
            )

        confidence = "Medium"

        missing_information = [
            "Hole depth" if not depth else "",
            "Through hole or blind hole" if hole_type == "Not sure" else "",
            "Hole tolerance" if not tolerance else "",
            "Surface finish" if not surface_finish else "",
            "Coolant type" if coolant == "Not sure" else "",
            "Entry/exit condition",
        ]

        missing_information = [item for item in missing_information if item]

        risk_notes = [
            "Deep holes may cause chip evacuation problems.",
            "Interrupted entry or casting skin can reduce drill life.",
            "Tight tolerance may require reaming or boring after drilling.",
        ]

        if blind:
            risk_notes.append("Blind hole drilling needs depth control and chip evacuation planning.")

        if no_coolant:
            risk_notes.append("No coolant/dry drilling increases heat and chip evacuation risk.")

    elif feature_kind == "bore":
        suggested_tool = "Rough boring + finish boring / circular interpolation"

        primary_recommendation = {
            "option_name": "Primary Option",
            "tool": "Rough boring bar + finish boring head",
            "when_to_use": "Use when bore tolerance, roundness, concentricity, and surface finish are important.",
            "pros": [
                "Good bore accuracy",
                "Good size control",
                "Suitable for critical bores",
            ],
            "cons": [
                "Requires setup and adjustment",
                "Can be slower than milling interpolation",
                "Long overhang can cause chatter",
            ],
        }

        alternatives = [
            {
                "option_name": "Alternative Option",
                "tool": "Circular interpolation using end mill",
                "when_to_use": "Use when tolerance is moderate and the machine has good interpolation accuracy.",
                "pros": [
                    "Flexible process",
                    "Can reduce special boring tool requirement",
                    "Useful for roughing or semi-finishing",
                ],
                "cons": [
                    "May not achieve tight bore tolerance",
                    "Depends on machine accuracy",
                    "Can leave interpolation marks",
                ],
            },
            {
                "option_name": "Production Option",
                "tool": "Special boring tool",
                "when_to_use": "Use for production jobs with strict tolerance, repeatability, and cycle time requirements.",
                "pros": [
                    "High repeatability",
                    "Can improve cycle time",
                    "Good for dedicated production",
                ],
                "cons": [
                    "Higher cost",
                    "Longer delivery time",
                    "Less flexible",
                ],
            },
        ]

        if tight:
            reason = (
                "The feature is a bore with tight tolerance. Rough boring followed by finish boring is preferred for accuracy, roundness, and size control."
            )
        else:
            reason = (
                "The feature is a bore. Rough boring followed by finish boring is generally preferred for accurate circular features. "
                "Circular interpolation can be considered if tolerance is moderate."
            )

        confidence = "Medium"

        missing_information = [
            "Bore tolerance" if not tolerance else "",
            "Bore depth" if not depth else "",
            "Surface finish" if not surface_finish else "",
            "Pre-machined hole size",
            "Machine rigidity",
            "Runout limits",
        ]

        missing_information = [item for item in missing_information if item]

        risk_notes = [
            "Poor rigidity can cause chatter.",
            "Long overhang boring can affect accuracy.",
            "Tight tolerance may require finish boring and inspection.",
        ]

        engineer_summary = (
            "For bores, use rough boring + finish boring if accuracy matters. Use circular interpolation only when tolerance is moderate."
        )

    elif feature_kind == "face":
        suggested_tool = "Face mill / high-feed mill / wiper insert face mill"

        primary_recommendation = {
            "option_name": "Primary Option",
            "tool": "Face mill",
            "when_to_use": "Use for general flat face machining and finishing on housing components.",
            "pros": [
                "Good productivity",
                "Good surface coverage",
                "Common and practical for flat surfaces",
            ],
            "cons": [
                "Interrupted cuts can affect insert life",
                "Needs stable clamping",
                "Cutter size must suit face width",
            ],
        }

        alternatives = [
            {
                "option_name": "Roughing Option",
                "tool": "High-feed milling cutter",
                "when_to_use": "Use for roughing when stock removal is high and final surface finish is not required in the same pass.",
                "pros": [
                    "High metal removal rate",
                    "Can reduce roughing time",
                    "Good for stable machines",
                ],
                "cons": [
                    "May not give final finish",
                    "Needs machine rigidity",
                    "May require separate finishing pass",
                ],
            },
            {
                "option_name": "Finish Option",
                "tool": "Face mill with wiper inserts",
                "when_to_use": "Use when better surface finish is required on the final face.",
                "pros": [
                    "Improved surface finish",
                    "Good for final facing",
                    "Can reduce polishing/deburring effort",
                ],
                "cons": [
                    "Insert selection is important",
                    "Requires controlled feed and setup",
                    "May not suit heavy interrupted roughing",
                ],
            },
        ]

        reason = (
            "The feature is a flat surface. Face milling is commonly used for machining flat faces on housing components. "
            "High-feed milling can be considered for roughing, while wiper inserts can help when better surface finish is required."
        )

        confidence = "Medium"

        missing_information = [
            "Face size",
            "Stock allowance",
            "Surface finish" if not surface_finish else "",
            "Flatness requirement",
            "Machine power",
            "Clamping rigidity",
        ]

        missing_information = [item for item in missing_information if item]

        risk_notes = [
            "Large interrupted cuts can cause insert chipping.",
            "Poor clamping can affect flatness.",
            "Casting skin may reduce insert life.",
        ]

        engineer_summary = (
            "Use face mill for normal flat face machining. Use high-feed cutter for roughing and wiper inserts for better finish."
        )

    elif feature_kind == "chamfer":
        suggested_tool = "Chamfer mill / countersink"

        primary_recommendation = {
            "option_name": "Primary Option",
            "tool": "Chamfer mill",
            "when_to_use": "Use for controlled chamfers on edges, profiles, and accessible hole edges.",
            "pros": [
                "Good control of chamfer size",
                "Flexible for many edges",
                "Simple operation",
            ],
            "cons": [
                "Needs correct angle",
                "May leave burr if parameters are poor",
            ],
        }

        alternatives = [
            {
                "option_name": "Alternative Option",
                "tool": "Countersink tool",
                "when_to_use": "Use for chamfering hole mouths or countersink-like features.",
                "pros": [
                    "Good for hole chamfers",
                    "Simple and common",
                ],
                "cons": [
                    "Limited use for complex edge paths",
                    "Can chatter if setup is poor",
                ],
            }
        ]

        reason = (
            "The feature is a chamfer. A chamfer mill is used for controlled chamfering of edges, while a countersink tool can be used for hole mouth chamfers."
        )

        confidence = "Medium"

        missing_information = [
            "Chamfer angle",
            "Chamfer size",
            "Edge accessibility",
            "Surface finish requirement",
        ]

        risk_notes = [
            "Incorrect chamfer angle can cause rejection.",
            "Burr formation may need deburring operation.",
        ]

        engineer_summary = (
            "Use chamfer mill for controlled edge chamfers. Use countersink tool mainly for hole mouth chamfers."
        )

    if machine_adaptor:
        risk_notes.append(f"Tool assembly/holder should be checked for {machine_adaptor} compatibility.")

    return {
        "feature_type": request.feature_type,
        "size": request.size,
        "quantity": request.quantity,
        "operation": request.operation,
        "material": material,
        "advanced_inputs": build_input_summary(request),
        "suggested_tool": suggested_tool,
        "tool_category": suggested_tool,
        "primary_recommendation": primary_recommendation,
        "alternative_recommendations": alternatives,
        "reason": reason,
        "engineer_summary": engineer_summary,
        "confidence": confidence,
        "missing_information": missing_information,
        "risk_notes": risk_notes,
        "attachment_used": bool(request.attachment_context.strip()),
        "attachment_note": "Attachment context was available, but engineering rules were used for this known feature." if request.attachment_context.strip() else "No attachment context used.",
        "needs_engineer_approval": True,
        "suggestion_method": "Engineering Rules + Advanced Inputs",
    }


def looks_like_hole_feature(feature_type: str, size: str):
    text = f"{feature_type} {size}".lower()
    hole_words = ["hole", "drill", "drilling", "through", "blind hole", "diameter", "dia", "ø"]
    return any(word in text for word in hole_words)


def looks_like_thread_feature(feature_type: str, size: str):
    text = f"{feature_type} {size}".lower()
    thread_words = ["thread", "tap", "tapping", "m12", "m10", "m8", "m6", "x 1.", "x1."]
    return any(word in text for word in thread_words)


def is_generic_tool_name(tool_name: str):
    tool = tool_name.strip().lower()
    generic_names = [
        "tap",
        "drill",
        "boring tool",
        "tool",
        "cutting tool",
        "cutter",
        "mill",
        "reamer",
    ]
    return tool in generic_names


def clean_weak_groq_result(data: dict, request: FeatureRequest):
    feature_text = f"{request.feature_type} {request.size}".lower()

    suggested_tool = data.get("suggested_tool", "")
    primary = data.get("primary_recommendation", {})
    primary_tool = primary.get("tool", "") if isinstance(primary, dict) else ""

    hole_like = looks_like_hole_feature(request.feature_type, request.size)
    thread_like = looks_like_thread_feature(request.feature_type, request.size)

    if is_generic_tool_name(suggested_tool):
        if thread_like:
            data["suggested_tool"] = "M12 x 1.75 machine tap / thread mill"
            if isinstance(primary, dict) and is_generic_tool_name(primary_tool):
                data["primary_recommendation"]["tool"] = "M12 x 1.75 machine tap"
        elif hole_like:
            data["suggested_tool"] = "Solid carbide drill / indexable drill"
            if isinstance(primary, dict) and is_generic_tool_name(primary_tool):
                data["primary_recommendation"]["tool"] = "Solid carbide drill"
        else:
            data["suggested_tool"] = "Engineer review required"
            data["confidence"] = "Low"

    if isinstance(primary, dict) and is_generic_tool_name(primary_tool):
        if thread_like:
            data["primary_recommendation"]["tool"] = "M12 x 1.75 machine tap"
        elif hole_like:
            data["primary_recommendation"]["tool"] = "Solid carbide drill"
        else:
            data["primary_recommendation"]["tool"] = "Engineer review required"

    cleaned_alternatives = []
    alternatives = data.get("alternative_recommendations", [])

    if isinstance(alternatives, list):
        for option in alternatives:
            if not isinstance(option, dict):
                continue

            option_tool = option.get("tool", "").lower()

            if "drill" in option_tool and not hole_like:
                continue

            if "tap" in option_tool and not thread_like:
                continue

            cleaned_alternatives.append(option)

    data["alternative_recommendations"] = cleaned_alternatives

    if not thread_like and not hole_like and "internal cutting feature" in feature_text:
        data["suggested_tool"] = "Engineer review required"
        data["confidence"] = "Low"
        data["reason"] = (
            "The feature description is too unclear for final tool selection. Attachment context was considered, "
            "but the drawing feature does not clearly identify whether this is a thread, bore, hole, groove, or other internal operation."
        )
        data["primary_recommendation"] = {
            "option_name": "Primary Option",
            "tool": "Engineer review required",
            "when_to_use": "Use this decision when the feature is not clearly identified from the drawing description.",
            "pros": [
                "Avoids unsafe or incorrect tool selection",
                "Forces review of drawing and operation requirement",
            ],
            "cons": [
                "Cannot finalize quotation without clarification",
            ],
        }
        data["alternative_recommendations"] = []
        data["missing_information"] = [
            "Exact feature type",
            "Drawing view or feature callout",
            "Internal diameter or thread size",
            "Depth",
            "Tolerance",
            "Surface finish",
            "Blind or through condition",
        ]
        data["risk_notes"] = [
            "Selecting a tap, drill, or boring tool without confirming feature type can cause wrong quotation.",
            "Attachment notes may mention tools, but they should not override unclear drawing requirements.",
        ]

    if data.get("attachment_used", False):
        if data.get("suggested_tool") == "Engineer review required":
            data["attachment_note"] = (
                "Attachment context was available, but the feature description is unclear. "
                "Use the attachment only after confirming the exact drawing requirement."
            )
        else:
            data["attachment_note"] = (
                "Attachment context was used as supporting information. Final tool choice still requires drawing verification."
            )

    data["needs_engineer_approval"] = True
    data["advanced_inputs"] = build_input_summary(request)

    if "engineer_summary" not in data:
        data["engineer_summary"] = "Groq suggestion generated with attachment context. Application engineer must verify."

    return data


def groq_suggest_tool(request: FeatureRequest):
    if groq_client is None:
        return None

    attachment_context = request.attachment_context[:8000] if request.attachment_context else ""

    system_prompt = """
You are a careful cutting tool application assistant for CNC machining.

Given one drawing feature, advanced machining inputs, and optional attachment context, suggest tool options.

Return ONLY valid JSON.
Do not add markdown.
Do not add explanation.

JSON format:
{
  "tool_category": "string",
  "suggested_tool": "string",
  "primary_recommendation": {
    "option_name": "Primary Option",
    "tool": "string",
    "when_to_use": "string",
    "pros": ["string"],
    "cons": ["string"]
  },
  "alternative_recommendations": [
    {
      "option_name": "Alternative Option",
      "tool": "string",
      "when_to_use": "string",
      "pros": ["string"],
      "cons": ["string"]
    }
  ],
  "reason": "string",
  "engineer_summary": "string",
  "confidence": "Low/Medium/High",
  "missing_information": ["string"],
  "risk_notes": ["string"],
  "attachment_used": true,
  "attachment_note": "string",
  "needs_engineer_approval": true
}

Strict rules:
- Never return generic tool names like "Tap", "Drill", "Tool", or "Cutter".
- Use specific names like "M12 x 1.75 machine tap", "M12 x 1.75 thread mill", "solid carbide drill", "rough boring bar", "finish boring head".
- Do not suggest drilling unless the feature clearly says hole, drill, drilling, through hole, blind hole, diameter, dia, or Ø.
- Do not suggest tapping unless the feature clearly says thread, tap, tapping, or has a thread size like M12 x 1.75.
- If the feature is unclear, return "Engineer review required" as suggested_tool.
- Attachment context is supporting information only. It must not override unclear feature details.
- Use advanced inputs like depth, tolerance, blind/through, surface finish, coolant, and machine adaptor.
- Mention machining risks.
- Always require engineer approval.
"""

    user_prompt = f"""
Feature Type: {request.feature_type}
Size: {request.size}
Quantity: {request.quantity}
Operation: {request.operation}
Material: {request.material if request.material else "Not specified"}
Depth: {request.depth if request.depth else "Not specified"}
Tolerance: {request.tolerance if request.tolerance else "Not specified"}
Hole Type: {request.hole_type if request.hole_type else "Not sure"}
Surface Finish: {request.surface_finish if request.surface_finish else "Not specified"}
Coolant: {request.coolant if request.coolant else "Not sure"}
Machine Adaptor: {request.machine_adaptor if request.machine_adaptor else "Not specified"}

Attachment Context:
{attachment_context}
"""

    response = groq_client.chat.completions.create(
        model="llama-3.1-8b-instant",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
    )

    content = response.choices[0].message.content
    cleaned_content = clean_json_response(content)
    data = json.loads(cleaned_content)

    data["feature_type"] = request.feature_type
    data["size"] = request.size
    data["quantity"] = request.quantity
    data["operation"] = request.operation
    data["material"] = request.material if request.material else "Not specified"
    data["suggestion_method"] = "Groq LLM + Attachment Context + Advanced Inputs"

    if "tool_category" not in data:
        data["tool_category"] = data.get("suggested_tool", "Engineer review required")

    if "suggested_tool" not in data:
        data["suggested_tool"] = data.get("tool_category", "Engineer review required")

    if "primary_recommendation" not in data or not isinstance(data["primary_recommendation"], dict):
        data["primary_recommendation"] = {
            "option_name": "Primary Option",
            "tool": data.get("suggested_tool", "Engineer review required"),
            "when_to_use": "Engineer review required.",
            "pros": [],
            "cons": [],
        }

    if "alternative_recommendations" not in data or not isinstance(data["alternative_recommendations"], list):
        data["alternative_recommendations"] = []

    if "reason" not in data:
        data["reason"] = "Engineer review required."

    if "engineer_summary" not in data:
        data["engineer_summary"] = "Engineer review required."

    if "confidence" not in data:
        data["confidence"] = "Low"

    if "missing_information" not in data or not isinstance(data["missing_information"], list):
        data["missing_information"] = []

    if "risk_notes" not in data or not isinstance(data["risk_notes"], list):
        data["risk_notes"] = []

    if "attachment_used" not in data:
        data["attachment_used"] = bool(attachment_context.strip())

    if "attachment_note" not in data:
        data["attachment_note"] = "Attachment context was provided."

    data["needs_engineer_approval"] = True

    data = clean_weak_groq_result(data, request)

    return data


@app.post("/suggest-tool")
def suggest_tool(request: FeatureRequest):
    feature_kind = detect_known_feature(request.feature_type, request.size)

    if feature_kind != "unknown":
        return engineering_tool_rules(request)

    try:
        groq_result = groq_suggest_tool(request)
        if groq_result:
            return groq_result
    except Exception as error:
        print("Groq tool suggestion failed. Using engineering rules.")
        print(error)

    return engineering_tool_rules(request)


def normalize_text(value):
    return re.sub(r"[^a-zA-Z0-9]", "", value.lower())


@app.post("/detect-common-tools")
def detect_common_tools(request: CommonToolRequest):
    tools = request.tool_suggestions
    grouped = {}

    for tool in tools:
        size_key = normalize_text(str(tool.get("size", "")))
        tool_key = normalize_text(str(tool.get("suggested_tool", "")))
        feature_key = normalize_text(str(tool.get("feature_type", "")))

        common_key = f"{feature_key}_{size_key}_{tool_key}"

        if common_key not in grouped:
            grouped[common_key] = {
                "feature_type": tool.get("feature_type", ""),
                "size": tool.get("size", ""),
                "suggested_tool": tool.get("suggested_tool", ""),
                "operations": [],
                "quote_only_once": False,
                "note": "",
            }

        operation = tool.get("operation", "")
        if operation not in grouped[common_key]["operations"]:
            grouped[common_key]["operations"].append(operation)

    common_tools = []
    unique_tools = []

    for item in grouped.values():
        operations = item["operations"]

        if len(operations) > 1:
            item["quote_only_once"] = True
            item["note"] = "Common tool found in multiple operations. Quote only once."
            common_tools.append(item)
        else:
            item["quote_only_once"] = False
            item["note"] = "Unique tool for this operation."
            unique_tools.append(item)

    return {
        "common_tools": common_tools,
        "unique_tools": unique_tools,
        "common_tool_count": len(common_tools),
        "unique_tool_count": len(unique_tools),
    }


@app.post("/generate-quotation-draft")
def generate_quotation_draft(request: QuotationDraftRequest):
    extracted = request.extracted_data or {}
    tools = request.tool_suggestions
    common_result = request.common_tool_result or {}

    customer = extracted.get("customer", "Not found")
    component = extracted.get("component", "Not found")
    adaptor = extracted.get("adaptor", "Not found")

    common_tools = common_result.get("common_tools", [])
    unique_tools = common_result.get("unique_tools", [])

    operation_wise = {}

    for tool in tools:
        operation = tool.get("operation", "Unknown")

        if operation not in operation_wise:
            operation_wise[operation] = []

        operation_wise[operation].append(
            {
                "feature_type": tool.get("feature_type", ""),
                "size": tool.get("size", ""),
                "quantity": tool.get("quantity", ""),
                "suggested_tool": tool.get("suggested_tool", ""),
                "confidence": tool.get("confidence", ""),
                "engineer_summary": tool.get("engineer_summary", ""),
            }
        )

    technical_notes = [
        "Tool list is prepared based on entered drawing features.",
        "All suggested tools require final approval from application engineer.",
        "Cut time and tool assembly details must be added after detailed process review.",
    ]

    commercial_notes = [
        "Common tools used in multiple operations should be quoted only once.",
        "Standard and non-standard tool delivery times should be confirmed before final submission.",
        "Supplier must prove out tools at customer plant if required by RFQ.",
    ]

    if adaptor != "Not found":
        technical_notes.append(f"Tool holders/adaptors should be compatible with {adaptor} requirement.")

    return {
        "title": "Technical-Commercial Quotation Draft",
        "customer": customer,
        "component": component,
        "adaptor": adaptor,
        "total_entered_tools": len(tools),
        "common_tool_count": len(common_tools),
        "unique_tool_count": len(unique_tools),
        "operation_wise_tools": operation_wise,
        "common_tools": common_tools,
        "unique_tools": unique_tools,
        "technical_notes": technical_notes,
        "commercial_notes": commercial_notes,
        "status": "Draft - Engineer review required",
    }

class OCRFeatureExtractionRequest(BaseModel):
    ocr_text: str


def normalize_ocr_drawing_text(raw_text: str):
    text = raw_text

    replacements = {
        "Wi2": "M12",
        "W12": "M12",
        "Ml2": "M12",
        "MIZ": "M12",
        "MI2": "M12",
        "M1Z": "M12",
        "BIC.30": "Ø10.30",
        "B1C.30": "Ø10.30",
        "BIC.i0": "Ø10.10",
        "B1C.i0": "Ø10.10",
        "B1C.10": "Ø10.10",
        "BIC.10": "Ø10.10",
        "B1C": "Ø10",
        "BIC": "Ø10",
        "THO": "THRU",
        "THQ": "THRU",
        "T H O": "THRU",
        "YF": "DEPTH",
        "THD": "THREAD",
        "TRIS": "THIS",
        "T41S": "THIS",
        "SYWMETRICAL": "SYMMETRICAL",
        "ABOL": "ABOUT",
        "CENTERLIN": "CENTERLINE",
        "CRANKSHAHT": "CRANKSHAFT",
        "BRIAK": "BREAK",
        "TINIGG": "FINISH",
    }

    for wrong, right in replacements.items():
        text = text.replace(wrong, right)

    text = re.sub(r"\b6X\s+Ø\s*", "6X Ø", text, flags=re.IGNORECASE)
    text = re.sub(r"\bM\s*12\b", "M12", text, flags=re.IGNORECASE)
    text = text.replace("|", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def clean_placeholder_value(value):
    if value is None:
        return ""

    value = str(value).strip()

    bad_values = [
        "string",
        "unknown",
        "n/a",
        "na",
        "not specified",
        "not found",
        "none",
        "-",
    ]

    if value.lower() in bad_values:
        return ""

    return value


def normalize_feature_type(feature_type, source_text, size):
    raw = clean_placeholder_value(feature_type)
    text = f"{raw} {source_text} {size}".lower()

    if "thread" in text or re.search(r"\bM\d+", text):
        return "Internal Thread"

    if "bore" in text and "depth" not in text:
        return "Bore"

    if "hole" in text or "drill" in text or "ø" in text or "dia" in text:
        return "Hole"

    if "face" in text or "surface" in text:
        return "Face"

    if "chamfer" in text:
        return "Chamfer"

    return "Unknown"


def safe_quantity(value):
    try:
        qty = int(value)
        if qty <= 0:
            return 1
        if qty > 999:
            return 1
        return qty
    except Exception:
        return 1


def regex_extract_drawing_features(cleaned_text: str):
    features = []
    joined_text = cleaned_text

    hole_patterns = [
        r"(?P<qty>\d+)\s*[xX]\s*Ø\s*(?P<size>\d+(?:\.\d+)?)",
        r"(?P<qty>\d+)\s*[xX]\s*DIA\s*(?P<size>\d+(?:\.\d+)?)",
        r"(?P<qty>\d+)\s*[xX]\s*DIAMETER\s*(?P<size>\d+(?:\.\d+)?)",
    ]

    thread_patterns = [
        r"(?P<thread>M\s*\d+\s*[xX]\s*\d+(?:\.\d+)?(?:-\d+[Hh])?)",
        r"(?P<thread>M\d+\s*[xX]\s*\d+(?:\.\d+)?(?:-\d+[Hh])?)",
    ]

    for pattern in hole_patterns:
        matches = re.finditer(pattern, joined_text, flags=re.IGNORECASE)
        for match in matches:
            qty = safe_quantity(match.group("qty"))
            size = match.group("size")

            nearby_start = max(0, match.start() - 30)
            nearby_end = min(len(joined_text), match.end() + 50)
            nearby_text = joined_text[nearby_start:nearby_end]

            depth_match = re.search(
                r"(?:DEPTH|DP|DEEP|THRU|T|F)\s*(?P<depth>\d+(?:[\.,]\d+)?)",
                nearby_text,
                flags=re.IGNORECASE,
            )

            depth = ""
            if depth_match:
                depth = depth_match.group("depth").replace(",", ".")

            hole_type = "Through" if re.search(r"THRU|THROUGH", nearby_text, flags=re.IGNORECASE) else "Not sure"

            features.append(
                {
                    "feature_type": "Hole",
                    "size": f"Ø{size}",
                    "quantity": qty,
                    "depth": depth,
                    "tolerance": "",
                    "hole_type": hole_type,
                    "surface_finish": "",
                    "source_text": match.group(0),
                    "confidence": "Medium",
                    "engineer_note": "OCR detected a possible hole callout. Verify diameter, quantity, and depth from drawing.",
                }
            )

    for pattern in thread_patterns:
        matches = re.finditer(pattern, joined_text, flags=re.IGNORECASE)
        for match in matches:
            thread_text = match.group("thread")
            thread_text = re.sub(r"\s+", " ", thread_text).replace("M ", "M")

            nearby_start = max(0, match.start() - 80)
            nearby_end = min(len(joined_text), match.end() + 100)
            nearby_text = joined_text[nearby_start:nearby_end]

            qty_match = re.search(r"(?P<qty>\d+)\s*[xX]", nearby_text)
            depth_match = re.search(
                r"(?:DEPTH|DP|DEEP|THRU)\s*(?P<depth>\d+(?:[\.,]\d+)?)",
                nearby_text,
                flags=re.IGNORECASE,
            )

            qty = safe_quantity(qty_match.group("qty")) if qty_match else 1
            depth = depth_match.group("depth").replace(",", ".") if depth_match else ""
            hole_type = "Through" if re.search(r"THRU|THROUGH", nearby_text, flags=re.IGNORECASE) else "Not sure"

            features.append(
                {
                    "feature_type": "Internal Thread",
                    "size": thread_text,
                    "quantity": qty,
                    "depth": depth,
                    "tolerance": "6H" if re.search(r"6H", thread_text, flags=re.IGNORECASE) else "",
                    "hole_type": hole_type,
                    "surface_finish": "",
                    "source_text": nearby_text.strip(),
                    "confidence": "Medium",
                    "engineer_note": "OCR detected a possible thread callout. Verify thread size, class, quantity, and depth from drawing.",
                }
            )

    return features


def groq_extract_features_from_ocr(cleaned_text: str):
    if groq_client is None:
        return []

    limited_text = cleaned_text[:10000]

    system_prompt = """
You are an engineering drawing OCR interpretation assistant.

You receive noisy OCR text from a mechanical drawing.
Your task is to identify possible machining features.

Return ONLY valid JSON.
Do not add markdown.
Do not add explanation.
Do not return placeholder values like "string".

JSON format:
{
  "features": [
    {
      "feature_type": "Hole",
      "size": "Ø10.30",
      "quantity": 6,
      "depth": "24.0",
      "tolerance": "",
      "hole_type": "Not sure",
      "surface_finish": "",
      "source_text": "6X Ø10.30 T 24.0",
      "confidence": "Low",
      "engineer_note": "Verify from drawing before using."
    }
  ],
  "warnings": ["string"]
}

Allowed feature_type values:
- Hole
- Internal Thread
- Bore
- Face
- Chamfer
- Unknown

Important rules:
- OCR can be wrong. Never claim certainty.
- Mark every feature as needing engineer verification.
- Common OCR mistakes:
  - Wi2, W12, MIZ, MI2 may mean M12.
  - BIC.30 or B1C.30 may mean Ø10.30.
  - THO may mean THRU.
  - YF may mean DEPTH.
- If text looks like "6X Ø10.30", identify feature_type Hole, quantity 6, size Ø10.30.
- If text looks like "M12 X 1.75-6H", identify feature_type Internal Thread.
- If "THRU" or "THROUGH" appears near thread/hole, hole_type is Through.
- If depth like 20.00 appears near thread/hole, put it in depth.
- Do not create a Bore just because the word DEPTH appears.
- Do not invent exact values if OCR is unclear.
- If unsure, use confidence Low.
- Keep source_text short and directly related to the feature.
"""

    user_prompt = f"""
Noisy OCR drawing text:

{limited_text}
"""

    response = groq_client.chat.completions.create(
        model="llama-3.1-8b-instant",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
    )

    content = response.choices[0].message.content
    cleaned_content = clean_json_response(content)
    data = json.loads(cleaned_content)

    if "features" not in data or not isinstance(data["features"], list):
        return []

    cleaned_features = []

    for item in data["features"]:
        if not isinstance(item, dict):
            continue

        source_text = clean_placeholder_value(item.get("source_text", ""))
        size = clean_placeholder_value(item.get("size", ""))
        feature_type = normalize_feature_type(item.get("feature_type", ""), source_text, size)

        if not source_text and not size:
            continue

        if feature_type == "Unknown" and not size:
            continue

        if feature_type == "Bore" and not re.search(r"bore|Ø|dia|diameter", source_text, flags=re.IGNORECASE):
            continue

        if size == "":
            continue

        cleaned_features.append(
            {
                "feature_type": feature_type,
                "size": size,
                "quantity": safe_quantity(item.get("quantity", 1)),
                "depth": clean_placeholder_value(item.get("depth", "")),
                "tolerance": clean_placeholder_value(item.get("tolerance", "")),
                "hole_type": clean_placeholder_value(item.get("hole_type", "Not sure")) or "Not sure",
                "surface_finish": clean_placeholder_value(item.get("surface_finish", "")),
                "source_text": source_text,
                "confidence": clean_placeholder_value(item.get("confidence", "Low")) or "Low",
                "engineer_note": clean_placeholder_value(
                    item.get("engineer_note", "OCR candidate. Engineer verification required before use.")
                ) or "OCR candidate. Engineer verification required before use.",
            }
        )

    return cleaned_features


def feature_score(feature):
    method = feature.get("extraction_method", "")
    confidence = feature.get("confidence", "").lower()
    source_text = feature.get("source_text", "")
    feature_type = feature.get("feature_type", "")

    score = 0

    if method == "Regex cleanup":
        score += 3

    if confidence == "high":
        score += 3
    elif confidence == "medium":
        score += 2
    elif confidence == "low":
        score += 1

    if feature_type in ["Hole", "Internal Thread", "Bore", "Face", "Chamfer"]:
        score += 2

    if source_text:
        score += 1

    return score


def get_thread_base(size: str):
    size_text = clean_placeholder_value(size).upper().replace(" ", "")

    match = re.search(r"M\d+", size_text)
    if match:
        return match.group(0)

    return size_text


def has_thread_pitch(size: str):
    size_text = clean_placeholder_value(size).upper().replace(" ", "")
    return bool(re.search(r"\bM\d+X\d+(?:\.\d+)?", size_text))


def feature_score(feature):
    method = feature.get("extraction_method", "")
    confidence = feature.get("confidence", "").lower()
    source_text = feature.get("source_text", "")
    feature_type = feature.get("feature_type", "")
    size = clean_placeholder_value(feature.get("size", ""))
    depth = clean_placeholder_value(feature.get("depth", ""))
    tolerance = clean_placeholder_value(feature.get("tolerance", ""))

    score = 0

    if method == "Regex cleanup":
        score += 5

    if confidence == "high":
        score += 3
    elif confidence == "medium":
        score += 2
    elif confidence == "low":
        score += 1

    if feature_type in ["Hole", "Internal Thread", "Bore", "Face", "Chamfer"]:
        score += 2

    if source_text:
        score += 1

    if depth:
        score += 1

    if tolerance:
        score += 1

    if feature_type == "Internal Thread":
        if has_thread_pitch(size):
            score += 5
        if "6H" in size.upper() or tolerance.upper() == "6H":
            score += 2

    score += min(len(size), 30) / 10

    return score


def build_ocr_merge_key(feature):
    feature_type = normalize_feature_type(
        feature.get("feature_type", ""),
        feature.get("source_text", ""),
        feature.get("size", ""),
    )

    size = clean_placeholder_value(feature.get("size", ""))

    if feature_type == "Internal Thread":
        thread_base = get_thread_base(size)

        if not thread_base:
            source_text = clean_placeholder_value(feature.get("source_text", ""))
            thread_base = get_thread_base(source_text)

        return f"{feature_type}_{thread_base}".lower().replace(" ", "")

    quantity = safe_quantity(feature.get("quantity", 1))
    return f"{feature_type}_{size}_{quantity}".lower().replace(" ", "")


def merge_feature_details(best_feature, new_feature):
    merged = dict(best_feature)

    if not merged.get("depth") and new_feature.get("depth"):
        merged["depth"] = new_feature.get("depth")

    if not merged.get("tolerance") and new_feature.get("tolerance"):
        merged["tolerance"] = new_feature.get("tolerance")

    if merged.get("hole_type") in ["", "Not sure"] and new_feature.get("hole_type"):
        merged["hole_type"] = new_feature.get("hole_type")

    if not merged.get("surface_finish") and new_feature.get("surface_finish"):
        merged["surface_finish"] = new_feature.get("surface_finish")

    if not merged.get("source_text") and new_feature.get("source_text"):
        merged["source_text"] = new_feature.get("source_text")

    return merged


def merge_ocr_feature_candidates(regex_features, groq_features):
    all_features = []

    for feature in regex_features:
        feature["extraction_method"] = "Regex cleanup"
        feature["needs_engineer_verification"] = True
        all_features.append(feature)

    for feature in groq_features:
        feature["extraction_method"] = "Groq OCR interpretation"
        feature["needs_engineer_verification"] = True
        all_features.append(feature)

    best_by_key = {}

    for feature in all_features:
        feature_type = normalize_feature_type(
            feature.get("feature_type", ""),
            feature.get("source_text", ""),
            feature.get("size", ""),
        )

        feature["feature_type"] = feature_type

        size = clean_placeholder_value(feature.get("size", ""))

        if not size:
            continue

        if feature_type == "Unknown":
            continue

        key = build_ocr_merge_key(feature)

        if key not in best_by_key:
            best_by_key[key] = feature
        else:
            existing = best_by_key[key]

            if feature_score(feature) > feature_score(existing):
                best_by_key[key] = merge_feature_details(feature, existing)
            else:
                best_by_key[key] = merge_feature_details(existing, feature)

    merged = list(best_by_key.values())

    merged.sort(
        key=lambda item: (
            0 if item.get("feature_type") == "Internal Thread" else 1,
            item.get("feature_type", ""),
            item.get("size", ""),
        )
    )

    return merged


@app.post("/extract-features-from-ocr")
def extract_features_from_ocr(request: OCRFeatureExtractionRequest):
    raw_text = request.ocr_text or ""
    cleaned_text = normalize_ocr_drawing_text(raw_text)

    regex_features = regex_extract_drawing_features(cleaned_text)

    groq_features = []
    groq_error = ""

    try:
        groq_features = groq_extract_features_from_ocr(cleaned_text)
    except Exception as error:
        print("Groq OCR feature extraction failed.")
        print(error)
        groq_error = str(error)

    merged_features = merge_ocr_feature_candidates(regex_features, groq_features)

    warnings = [
        "OCR feature extraction is only a suggestion. Engineer must verify all dimensions from drawing.",
        "Do not directly use OCR features for final tooling without manual checking.",
    ]

    if groq_error:
        warnings.append("Groq OCR interpretation failed, regex cleanup results only were used.")

    if not merged_features:
        warnings.append("No reliable machining features were detected. Try clearer scan or manual entry.")

    return {
        "cleaned_ocr_text": cleaned_text[:15000],
        "regex_feature_count": len(regex_features),
        "groq_feature_count": len(groq_features),
        "feature_count": len(merged_features),
        "features": merged_features,
        "warnings": warnings,
    }

class RFQPackageAnalysisRequest(BaseModel):
    rfq_text: str = ""
    attachment_context: str = ""
    ocr_features: list = []
    default_operation: str = "OP10"
    default_material: str = "Cast Iron"
    default_coolant: str = "Not sure"
    default_machine_adaptor: str = "BT50"


def package_clean_text(value):
    if value is None:
        return ""

    text = str(value).strip()

    bad_values = [
        "string",
        "unknown",
        "not found",
        "not specified",
        "n/a",
        "na",
        "none",
        "-",
    ]

    if text.lower() in bad_values:
        return ""

    return text


def package_safe_quantity(value):
    try:
        qty = int(value)
        if qty <= 0:
            return 1
        if qty > 999:
            return 1
        return qty
    except Exception:
        return 1


def package_get_thread_base(value):
    text = package_clean_text(value).upper().replace(" ", "")

    match = re.search(r"M\d+", text)
    if match:
        return match.group(0)

    return text


def package_has_thread_pitch(value):
    text = package_clean_text(value).upper().replace(" ", "")
    return bool(re.search(r"\bM\d+X\d+(?:\.\d+)?", text))


def package_normalize_feature_type(feature):
    raw_type = package_clean_text(feature.get("feature_type", ""))
    size = package_clean_text(feature.get("size", ""))
    source_text = package_clean_text(feature.get("source_text", ""))

    text = f"{raw_type} {size} {source_text}".lower()

    if "thread" in text or re.search(r"\bm\d+", text):
        return "Internal Thread"

    if "bore" in text:
        return "Bore"

    if "hole" in text or "drill" in text or "ø" in text or "dia" in text:
        return "Hole"

    if "face" in text or "surface" in text:
        return "Face"

    if "chamfer" in text:
        return "Chamfer"

    return "Unknown"


def package_feature_score(feature):
    score = 0

    feature_type = package_normalize_feature_type(feature)
    size = package_clean_text(feature.get("size", ""))
    source_text = package_clean_text(feature.get("source_text", ""))
    extraction_method = package_clean_text(feature.get("extraction_method", ""))
    confidence = package_clean_text(feature.get("confidence", "")).lower()
    quantity = package_safe_quantity(feature.get("quantity", 1))
    depth = package_clean_text(feature.get("depth", ""))
    tolerance = package_clean_text(feature.get("tolerance", ""))
    hole_type = package_clean_text(feature.get("hole_type", ""))

    if feature_type in ["Internal Thread", "Hole", "Bore", "Face", "Chamfer"]:
        score += 10

    if extraction_method == "Regex cleanup":
        score += 8

    if confidence == "high":
        score += 5
    elif confidence == "medium":
        score += 3
    elif confidence == "low":
        score += 1

    if size:
        score += 3

    if quantity > 1:
        score += 3

    if depth:
        score += 2

    if tolerance:
        score += 2

    if hole_type and hole_type != "Not sure":
        score += 2

    if source_text:
        score += 1

    if feature_type == "Internal Thread":
        if package_has_thread_pitch(size):
            score += 12
        if "6H" in size.upper() or "6H" in tolerance.upper():
            score += 4

    if feature_type == "Hole":
        if "Ø" in size:
            score += 4
        if re.search(r"Ø\d+\.\d+", size):
            score += 4

    score += min(len(size), 40) / 10

    return score


def package_build_feature_key(feature):
    feature_type = package_normalize_feature_type(feature)
    size = package_clean_text(feature.get("size", ""))
    source_text = package_clean_text(feature.get("source_text", ""))

    if feature_type == "Internal Thread":
        thread_base = package_get_thread_base(size)

        if not thread_base:
            thread_base = package_get_thread_base(source_text)

        return f"thread_{thread_base}".lower().replace(" ", "")

    quantity = package_safe_quantity(feature.get("quantity", 1))
    return f"{feature_type}_{size}_{quantity}".lower().replace(" ", "")


def package_merge_feature_details(best_feature, new_feature):
    merged = dict(best_feature)

    fields_to_fill = [
        "depth",
        "tolerance",
        "surface_finish",
        "source_text",
        "source_file",
        "engineer_note",
    ]

    for field in fields_to_fill:
        if not package_clean_text(merged.get(field, "")) and package_clean_text(new_feature.get(field, "")):
            merged[field] = new_feature.get(field, "")

    current_hole_type = package_clean_text(merged.get("hole_type", ""))
    new_hole_type = package_clean_text(new_feature.get("hole_type", ""))

    if current_hole_type in ["", "Not sure"] and new_hole_type:
        merged["hole_type"] = new_hole_type

    current_qty = package_safe_quantity(merged.get("quantity", 1))
    new_qty = package_safe_quantity(new_feature.get("quantity", 1))

    if new_qty > current_qty:
        merged["quantity"] = new_qty

    return merged


def package_dedupe_features(features):
    best_by_key = {}
    removed_duplicates = []

    for raw_feature in features:
        if not isinstance(raw_feature, dict):
            continue

        feature = dict(raw_feature)
        feature_type = package_normalize_feature_type(feature)
        size = package_clean_text(feature.get("size", ""))

        if feature_type == "Unknown":
            removed_duplicates.append(
                {
                    "reason": "Unknown feature type removed",
                    "feature": feature,
                }
            )
            continue

        if not size:
            removed_duplicates.append(
                {
                    "reason": "Feature without size removed",
                    "feature": feature,
                }
            )
            continue

        feature["feature_type"] = feature_type
        feature["quantity"] = package_safe_quantity(feature.get("quantity", 1))
        feature["size"] = size
        feature["depth"] = package_clean_text(feature.get("depth", ""))
        feature["tolerance"] = package_clean_text(feature.get("tolerance", ""))
        feature["hole_type"] = package_clean_text(feature.get("hole_type", "")) or "Not sure"
        feature["surface_finish"] = package_clean_text(feature.get("surface_finish", ""))
        feature["confidence"] = package_clean_text(feature.get("confidence", "")) or "Low"
        feature["source_text"] = package_clean_text(feature.get("source_text", ""))

        key = package_build_feature_key(feature)

        if key not in best_by_key:
            best_by_key[key] = feature
            continue

        existing = best_by_key[key]

        if package_feature_score(feature) > package_feature_score(existing):
            best_by_key[key] = package_merge_feature_details(feature, existing)
            removed_duplicates.append(
                {
                    "reason": "Weaker duplicate removed",
                    "kept": feature,
                    "removed": existing,
                }
            )
        else:
            best_by_key[key] = package_merge_feature_details(existing, feature)
            removed_duplicates.append(
                {
                    "reason": "Weaker duplicate removed",
                    "kept": existing,
                    "removed": feature,
                }
            )

    final_features = list(best_by_key.values())

    final_features.sort(
        key=lambda item: (
            0 if item.get("feature_type") == "Internal Thread" else 1,
            item.get("feature_type", ""),
            item.get("size", ""),
        )
    )

    return final_features, removed_duplicates


def package_apply_defaults(feature, request: RFQPackageAnalysisRequest):
    return {
        "feature_type": feature.get("feature_type", ""),
        "size": feature.get("size", ""),
        "quantity": package_safe_quantity(feature.get("quantity", 1)),
        "operation": feature.get("operation") or request.default_operation or "OP10",
        "material": feature.get("material") or request.default_material or "",
        "depth": feature.get("depth", ""),
        "tolerance": feature.get("tolerance", ""),
        "hole_type": feature.get("hole_type") or "Not sure",
        "surface_finish": feature.get("surface_finish", ""),
        "coolant": feature.get("coolant") or request.default_coolant or "Not sure",
        "machine_adaptor": feature.get("machine_adaptor") or request.default_machine_adaptor or "",
        "source_file": feature.get("source_file", ""),
        "source_text": feature.get("source_text", ""),
        "confidence": feature.get("confidence", "Low"),
        "extraction_method": feature.get("extraction_method", "Package analysis"),
        "needs_engineer_verification": True,
    }


@app.post("/analyze-rfq-package")
def analyze_rfq_package(request: RFQPackageAnalysisRequest):
    warnings = [
        "RFQ package analysis is an assistant workflow. Engineer must verify drawing dimensions and final tool choices.",
    ]

    raw_features = request.ocr_features or []

    final_features, removed_duplicates = package_dedupe_features(raw_features)

    final_features = [package_apply_defaults(feature, request) for feature in final_features]

    tool_suggestions = []
    suggestion_errors = []

    for feature in final_features:
        try:
            feature_request = FeatureRequest(
                feature_type=feature.get("feature_type", ""),
                size=feature.get("size", ""),
                quantity=package_safe_quantity(feature.get("quantity", 1)),
                operation=feature.get("operation", request.default_operation),
                material=feature.get("material", request.default_material),
                depth=feature.get("depth", ""),
                tolerance=feature.get("tolerance", ""),
                hole_type=feature.get("hole_type", "Not sure"),
                surface_finish=feature.get("surface_finish", ""),
                coolant=feature.get("coolant", request.default_coolant),
                machine_adaptor=feature.get("machine_adaptor", request.default_machine_adaptor),
                attachment_context=request.attachment_context[:12000],
            )

            suggestion = suggest_tool(feature_request)
            tool_suggestions.append(suggestion)
        except Exception as error:
            suggestion_errors.append(
                {
                    "feature": feature,
                    "error": str(error),
                }
            )

    if suggestion_errors:
        warnings.append("Some features could not generate tool suggestions.")

    return {
        "status": "RFQ package analyzed",
        "final_feature_count": len(final_features),
        "tool_suggestion_count": len(tool_suggestions),
        "final_features": final_features,
        "tool_suggestions": tool_suggestions,
        "removed_duplicates": removed_duplicates,
        "warnings": warnings,
        "suggestion_errors": suggestion_errors,
    }