import { useEffect, useMemo, useState } from "react";
import axios from "axios";
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle,
  ChevronDown,
  FileSearch,
  FileText,
  Layers,
  Loader2,
  PlusCircle,
  RefreshCw,
  Search,
  Sparkles,
  Upload,
  Wrench,
} from "lucide-react";
import "./App.css";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

const emptyFeatureForm = {
  feature_type: "",
  size: "",
  quantity: 1,
  operation: "OP10",
  material: "Cast Iron",
  depth: "",
  tolerance: "",
  hole_type: "Not sure",
  surface_finish: "",
  coolant: "Not sure",
  machine_adaptor: "BT50",
};

const defaultProcessValues = {
  operation: "OP10",
  material: "Cast Iron",
  coolant: "Not sure",
  machine_adaptor: "BT50",
};

function getThreadBaseFromText(value) {
  const text = String(value || "").toUpperCase().replace(/\s+/g, "");
  const match = text.match(/M\d+/);
  return match ? match[0] : text;
}

function featureQualityScore(feature) {
  let score = 0;

  const size = String(feature.size || "");
  const sourceText = String(feature.source_text || "");
  const method = String(feature.extraction_method || "");
  const confidence = String(feature.confidence || "").toLowerCase();

  if (method === "Regex cleanup") score += 6;
  if (confidence === "high") score += 3;
  if (confidence === "medium") score += 2;
  if (confidence === "low") score += 1;

  if (/M\d+\s*X\s*\d+(\.\d+)?/i.test(size)) score += 8;
  if (/6H/i.test(size)) score += 2;
  if (Number(feature.quantity) > 1) score += 2;
  if (feature.depth) score += 1;
  if (sourceText) score += 1;

  score += Math.min(size.length, 30) / 10;

  return score;
}

function buildFrontendFeatureKey(feature) {
  const featureType = String(feature.feature_type || "").toLowerCase();
  const size = String(feature.size || "").trim();

  if (featureType.includes("thread")) {
    const base = getThreadBaseFromText(size || feature.source_text);
    return `thread_${base}`;
  }

  return `${featureType}_${size}_${feature.quantity}`.toLowerCase().replace(/\s+/g, "");
}

function dedupeExtractedFeatures(features) {
  const bestByKey = {};

  for (const feature of features) {
    const key = buildFrontendFeatureKey(feature);

    if (!bestByKey[key]) {
      bestByKey[key] = feature;
      continue;
    }

    const existing = bestByKey[key];

    if (featureQualityScore(feature) > featureQualityScore(existing)) {
      bestByKey[key] = {
        ...feature,
        depth: feature.depth || existing.depth,
        tolerance: feature.tolerance || existing.tolerance,
        hole_type:
          feature.hole_type && feature.hole_type !== "Not sure"
            ? feature.hole_type
            : existing.hole_type,
      };
    } else {
      bestByKey[key] = {
        ...existing,
        depth: existing.depth || feature.depth,
        tolerance: existing.tolerance || feature.tolerance,
        hole_type:
          existing.hole_type && existing.hole_type !== "Not sure"
            ? existing.hole_type
            : feature.hole_type,
      };
    }
  }

  return Object.values(bestByKey);
}

function App() {
  const [health, setHealth] = useState(null);
  const [healthLoading, setHealthLoading] = useState(false);

  const [rfqText, setRfqText] = useState("");
  const [rfqLoading, setRfqLoading] = useState(false);
  const [extractedData, setExtractedData] = useState(null);

  const [attachmentLoading, setAttachmentLoading] = useState(false);
  const [uploadedAttachments, setUploadedAttachments] = useState([]);
  const [attachmentContext, setAttachmentContext] = useState("");

  const [reviewFeatures, setReviewFeatures] = useState([]);
  const [ocrCleanedText, setOcrCleanedText] = useState("");
  const [ocrWarnings, setOcrWarnings] = useState([]);

  const [processDefaults, setProcessDefaults] = useState(defaultProcessValues);

  const [manualFeatureForm, setManualFeatureForm] = useState(emptyFeatureForm);
  const [suggestionLoading, setSuggestionLoading] = useState(false);
  const [packageLoading, setPackageLoading] = useState(false);
  const [packageAnalysis, setPackageAnalysis] = useState(null);
  const [toolSuggestions, setToolSuggestions] = useState([]);

  const [commonLoading, setCommonLoading] = useState(false);
  const [commonToolResult, setCommonToolResult] = useState(null);

  const [error, setError] = useState("");

  const allAttachmentText = useMemo(() => {
    return uploadedAttachments
      .map((item) => [item.normalText || "", item.ocrText || ""].filter(Boolean).join("\n\n"))
      .filter(Boolean)
      .join("\n\n")
      .slice(0, 12000);
  }, [uploadedAttachments]);

  useEffect(() => {
    checkHealth();
  }, []);

  useEffect(() => {
    setAttachmentContext(allAttachmentText);
  }, [allAttachmentText]);

  async function checkHealth() {
    try {
      setHealthLoading(true);
      const response = await axios.get(`${API_BASE_URL}/health`);
      setHealth(response.data);
    } catch {
      setHealth(null);
      setError("Backend is not reachable. Start FastAPI backend first.");
    } finally {
      setHealthLoading(false);
    }
  }

  function isPdfFile(file) {
    return file.name.toLowerCase().endsWith(".pdf");
  }

  function isImageFile(file) {
    const name = file.name.toLowerCase();
    return (
      name.endsWith(".png") ||
      name.endsWith(".jpg") ||
      name.endsWith(".jpeg") ||
      name.endsWith(".webp") ||
      name.endsWith(".bmp") ||
      name.endsWith(".tif") ||
      name.endsWith(".tiff")
    );
  }

  function isNormalTextFile(file) {
    const name = file.name.toLowerCase();
    return name.endsWith(".pdf") || name.endsWith(".docx") || name.endsWith(".txt");
  }

  async function extractRfq() {
    if (!rfqText.trim()) {
      setError("Paste RFQ email text first.");
      return;
    }

    try {
      setError("");
      setRfqLoading(true);

      const response = await axios.post(`${API_BASE_URL}/extract-rfq`, {
        rfq_text: rfqText,
      });

      setExtractedData(response.data);

      if (response.data?.adaptor && response.data.adaptor !== "Not found") {
        setProcessDefaults((prev) => ({
          ...prev,
          machine_adaptor: response.data.adaptor,
        }));
      }
    } catch {
      setError("RFQ extraction failed. Check backend/Groq setup.");
    } finally {
      setRfqLoading(false);
    }
  }

  async function uploadAttachment(file) {
    const localId = `${file.name}-${Date.now()}`;

    const attachmentRecord = {
      localId,
      filename: file.name,
      normalTextExtracted: false,
      normalTextCount: 0,
      normalPreview: "",
      normalText: "",
      ocrScanned: false,
      ocrSuccess: false,
      ocrTextCount: 0,
      ocrPreview: "",
      ocrText: "",
      featuresFound: 0,
      status: "Processing",
      warnings: [],
    };

    setUploadedAttachments((prev) => [attachmentRecord, ...prev]);

    let normalText = "";
    let ocrText = "";
    let extractedFeatureList = [];
    let cleanedOcrText = "";
    let warnings = [];

    try {
      setError("");
      setAttachmentLoading(true);

      if (isNormalTextFile(file)) {
        try {
          const normalFormData = new FormData();
          normalFormData.append("file", file);

          const normalResponse = await axios.post(`${API_BASE_URL}/upload-attachment`, normalFormData, {
            headers: { "Content-Type": "multipart/form-data" },
          });

          normalText = normalResponse.data.full_text || "";

          attachmentRecord.normalTextExtracted = Boolean(normalResponse.data.text_extracted);
          attachmentRecord.normalTextCount = normalResponse.data.character_count || 0;
          attachmentRecord.normalPreview = normalResponse.data.preview_text || "";
          attachmentRecord.normalText = normalText;
        } catch {
          warnings.push("Normal text extraction failed.");
        }
      }

      if (isPdfFile(file) || isImageFile(file)) {
        try {
          const ocrFormData = new FormData();
          ocrFormData.append("file", file);

          const ocrResponse = await axios.post(`${API_BASE_URL}/upload-drawing-ocr`, ocrFormData, {
            headers: { "Content-Type": "multipart/form-data" },
          });

          ocrText = ocrResponse.data.full_text || "";

          attachmentRecord.ocrScanned = true;
          attachmentRecord.ocrSuccess = Boolean(ocrResponse.data.ocr_success);
          attachmentRecord.ocrTextCount = ocrResponse.data.character_count || 0;
          attachmentRecord.ocrPreview = ocrResponse.data.preview_text || "";
          attachmentRecord.ocrText = ocrText;

          if (Array.isArray(ocrResponse.data.warnings)) {
            warnings = [...warnings, ...ocrResponse.data.warnings];
          }

          if (ocrText.trim()) {
            const featureResponse = await axios.post(`${API_BASE_URL}/extract-features-from-ocr`, {
              ocr_text: ocrText,
            });

            extractedFeatureList = featureResponse.data.features || [];
            cleanedOcrText = featureResponse.data.cleaned_ocr_text || "";

            if (Array.isArray(featureResponse.data.warnings)) {
              warnings = [...warnings, ...featureResponse.data.warnings];
            }

            attachmentRecord.featuresFound = extractedFeatureList.length;
          }
        } catch {
          warnings.push("OCR scan or OCR feature extraction failed.");
        }
      }

      attachmentRecord.status = "Done";
      attachmentRecord.warnings = warnings;

      setUploadedAttachments((prev) =>
        prev.map((item) => (item.localId === localId ? { ...attachmentRecord } : item))
      );

      if (cleanedOcrText) {
        setOcrCleanedText(cleanedOcrText);
      }

      if (warnings.length > 0) {
        setOcrWarnings((prev) => [...warnings, ...prev].slice(0, 10));
      }

      const dedupedFeatureList = dedupeExtractedFeatures(extractedFeatureList);

      if (dedupedFeatureList.length > 0) {
        const featuresWithDefaults = dedupedFeatureList.map((feature, index) => ({
          id: `${file.name}-${Date.now()}-${index}`,
          selected: true,
          source_file: file.name,
          feature_type: feature.feature_type || "",
          size: feature.size || "",
          quantity: feature.quantity || 1,
          operation: processDefaults.operation,
          material: processDefaults.material,
          depth: feature.depth || "",
          tolerance: feature.tolerance || "",
          hole_type: feature.hole_type || "Not sure",
          surface_finish: feature.surface_finish || "",
          coolant: processDefaults.coolant,
          machine_adaptor: processDefaults.machine_adaptor,
          confidence: feature.confidence || "Low",
          extraction_method: feature.extraction_method || "OCR",
          source_text: feature.source_text || "",
          engineer_note:
            feature.engineer_note || "OCR candidate. Engineer verification required before using.",
        }));

        setReviewFeatures((prev) => {
          const combined = [...featuresWithDefaults, ...prev];
          return dedupeExtractedFeatures(combined).map((feature, index) => ({
            ...feature,
            id: feature.id || `deduped-${Date.now()}-${index}`,
            selected: feature.selected !== false,
            operation: feature.operation || processDefaults.operation,
            material: feature.material || processDefaults.material,
            coolant: feature.coolant || processDefaults.coolant,
            machine_adaptor: feature.machine_adaptor || processDefaults.machine_adaptor,
          }));
        });
      }
    } catch {
      setError("Attachment upload failed.");
      setUploadedAttachments((prev) =>
        prev.map((item) =>
          item.localId === localId
            ? {
                ...item,
                status: "Failed",
                warnings: ["Attachment processing failed."],
              }
            : item
        )
      );
    } finally {
      setAttachmentLoading(false);
    }
  }

  async function handleAttachmentChange(event) {
    const files = Array.from(event.target.files || []);

    if (!files.length) {
      return;
    }

    for (const file of files) {
      await uploadAttachment(file);
    }

    event.target.value = "";
  }

  function updateProcessDefault(field, value) {
    setProcessDefaults((prev) => ({
      ...prev,
      [field]: value,
    }));

    setReviewFeatures((prev) =>
      prev.map((feature) => ({
        ...feature,
        [field]: value,
      }))
    );
  }

  function updateReviewFeature(id, field, value) {
    setReviewFeatures((prev) =>
      prev.map((feature) => (feature.id === id ? { ...feature, [field]: value } : feature))
    );
  }

  function toggleReviewFeature(id) {
    setReviewFeatures((prev) =>
      prev.map((feature) =>
        feature.id === id ? { ...feature, selected: !feature.selected } : feature
      )
    );
  }

  function removeReviewFeature(id) {
    setReviewFeatures((prev) => prev.filter((feature) => feature.id !== id));
  }

  function selectAllFeatures() {
    setReviewFeatures((prev) => prev.map((feature) => ({ ...feature, selected: true })));
  }

  function unselectAllFeatures() {
    setReviewFeatures((prev) => prev.map((feature) => ({ ...feature, selected: false })));
  }

  async function suggestSingleFeature(feature) {
    const response = await axios.post(`${API_BASE_URL}/suggest-tool`, {
      feature_type: feature.feature_type,
      size: feature.size,
      quantity: Number(feature.quantity) || 1,
      operation: feature.operation || "OP10",
      material: feature.material || "",
      depth: feature.depth || "",
      tolerance: feature.tolerance || "",
      hole_type: feature.hole_type || "Not sure",
      surface_finish: feature.surface_finish || "",
      coolant: feature.coolant || "Not sure",
      machine_adaptor: feature.machine_adaptor || "",
      attachment_context: attachmentContext,
    });

    return response.data;
  }

  async function analyzeRfqPackage() {
    if (!rfqText.trim()) {
      setError("Paste RFQ email content first.");
      return;
    }

    if (!reviewFeatures.length) {
      setError("Upload attachments first so the system can detect features.");
      return;
    }

    try {
      setError("");
      setPackageLoading(true);
      setCommonToolResult(null);

      const response = await axios.post(`${API_BASE_URL}/analyze-rfq-package`, {
        rfq_text: rfqText,
        attachment_context: attachmentContext,
        ocr_features: reviewFeatures,
        default_operation: processDefaults.operation,
        default_material: processDefaults.material,
        default_coolant: processDefaults.coolant,
        default_machine_adaptor: processDefaults.machine_adaptor,
      });

      const analysis = response.data;
      setPackageAnalysis(analysis);

      const finalFeatures = (analysis.final_features || []).map((feature, index) => ({
        id: `package-final-${Date.now()}-${index}`,
        selected: true,
        ...feature,
      }));

      setReviewFeatures(finalFeatures);
      setToolSuggestions(analysis.tool_suggestions || []);
    } catch {
      setError("RFQ package analysis failed. Check backend endpoint /analyze-rfq-package.");
    } finally {
      setPackageLoading(false);
    }
  }

  async function suggestToolsForSelectedFeatures() {
    const selectedFeatures = reviewFeatures.filter((feature) => feature.selected);

    if (!selectedFeatures.length) {
      setError("Select at least one extracted feature first.");
      return;
    }

    const invalidFeature = selectedFeatures.find(
      (feature) => !feature.feature_type?.trim() || !feature.size?.trim()
    );

    if (invalidFeature) {
      setError("One selected feature is missing feature type or size. Edit or unselect it.");
      return;
    }

    try {
      setError("");
      setSuggestionLoading(true);

      const results = [];

      for (const feature of selectedFeatures) {
        const result = await suggestSingleFeature(feature);
        results.push(result);
      }

      setToolSuggestions((prev) => {
        const combined = [...results, ...prev];
        const bestByKey = {};

        for (const suggestion of combined) {
          const key = buildFrontendFeatureKey({
            feature_type: suggestion.feature_type,
            size: suggestion.size,
            quantity: suggestion.quantity,
            source_text: suggestion.size,
          });

          if (!bestByKey[key]) {
            bestByKey[key] = suggestion;
            continue;
          }

          const existing = bestByKey[key];
          const currentScore = featureQualityScore(suggestion);
          const existingScore = featureQualityScore(existing);

          bestByKey[key] = currentScore > existingScore ? suggestion : existing;
        }

        return Object.values(bestByKey);
      });

      setCommonToolResult(null);
    } catch {
      setError("Tool suggestion failed for selected features.");
    } finally {
      setSuggestionLoading(false);
    }
  }

  async function suggestManualTool() {
    if (!manualFeatureForm.feature_type.trim() || !manualFeatureForm.size.trim()) {
      setError("Enter manual feature type and size first.");
      return;
    }

    try {
      setError("");
      setSuggestionLoading(true);

      const result = await suggestSingleFeature(manualFeatureForm);
      setToolSuggestions((prev) => [result, ...prev]);
      setCommonToolResult(null);
    } catch {
      setError("Manual tool suggestion failed.");
    } finally {
      setSuggestionLoading(false);
    }
  }

  function updateManualForm(field, value) {
    setManualFeatureForm((prev) => ({
      ...prev,
      [field]: value,
    }));
  }

  function addManualFeatureToReview() {
    if (!manualFeatureForm.feature_type.trim() || !manualFeatureForm.size.trim()) {
      setError("Enter manual feature type and size first.");
      return;
    }

    const newFeature = {
      id: `manual-${Date.now()}`,
      selected: true,
      source_file: "Manual entry",
      confidence: "Manual",
      extraction_method: "Manual",
      source_text: "Manual entry",
      engineer_note: "Manually added feature.",
      ...manualFeatureForm,
    };

    setReviewFeatures((prev) => dedupeExtractedFeatures([newFeature, ...prev]));
    setManualFeatureForm(emptyFeatureForm);
    setError("");
  }

  async function detectCommonTools() {
    if (!toolSuggestions.length) {
      setError("Generate at least one tool suggestion first.");
      return;
    }

    try {
      setError("");
      setCommonLoading(true);

      const response = await axios.post(`${API_BASE_URL}/detect-common-tools`, {
        tool_suggestions: toolSuggestions,
      });

      setCommonToolResult(response.data);
    } catch {
      setError("Common tool detection failed.");
    } finally {
      setCommonLoading(false);
    }
  }

  function removeSuggestion(index) {
    setToolSuggestions((prev) => prev.filter((_, itemIndex) => itemIndex !== index));
    setCommonToolResult(null);
  }

  function renderList(items) {
    if (!items || items.length === 0) {
      return <p className="muted">None found</p>;
    }

    return (
      <ul className="compact-list">
        {items.map((item, index) => (
          <li key={`${item}-${index}`}>{item}</li>
        ))}
      </ul>
    );
  }

  function renderExtractedData() {
    if (!extractedData) {
      return null;
    }

    return (
      <div className="result-card">
        <div className="sub-heading">
          <FileText size={18} />
          <h3>Extracted RFQ Details</h3>
        </div>

        <div className="info-grid">
          <div>
            <span>Customer</span>
            <strong>{extractedData.customer}</strong>
          </div>
          <div>
            <span>Contact</span>
            <strong>{extractedData.contact_person}</strong>
          </div>
          <div>
            <span>Component</span>
            <strong>{extractedData.component}</strong>
          </div>
          <div>
            <span>Adaptor</span>
            <strong>{extractedData.adaptor}</strong>
          </div>
          <div>
            <span>Delivery</span>
            <strong>{extractedData.delivery_requirement}</strong>
          </div>
          <div>
            <span>Method</span>
            <strong>{extractedData.extraction_method}</strong>
          </div>
        </div>

        <div className="two-column">
          <div>
            <h4>Operations</h4>
            {renderList(extractedData.operations)}
          </div>
          <div>
            <h4>Required Outputs</h4>
            {renderList(extractedData.required_outputs)}
          </div>
        </div>

        <div className="two-column">
          <div>
            <h4>Special Notes</h4>
            {renderList(extractedData.special_notes)}
          </div>
          <div>
            <h4>Missing Information</h4>
            {renderList(extractedData.missing_information)}
          </div>
        </div>
      </div>
    );
  }

  function renderAttachmentCard() {
    return (
      <section className="card">
        <div className="section-heading">
          <Upload size={23} />
          <div>
            <p className="eyebrow">Step 2</p>
            <h2>Upload RFQ Attachments & Drawings</h2>
            <p>
              Upload RFQ attachments here. The app scans PDFs, drawings, and images automatically.
            </p>
          </div>
        </div>

        <label className="upload-box">
          <input
            type="file"
            multiple
            accept=".pdf,.docx,.txt,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff"
            onChange={handleAttachmentChange}
            disabled={attachmentLoading}
          />
          <Upload size={34} />
          <strong>{attachmentLoading ? "Scanning files..." : "Drop files here or click to upload"}</strong>
          <span>PDF, DOCX, TXT, PNG, JPG, JPEG, WEBP, BMP, TIFF</span>
        </label>

        {attachmentLoading && (
          <div className="inline-loading">
            <Loader2 className="spin" size={18} />
            <span>Extracting text, running OCR, and finding machining features...</span>
          </div>
        )}

        {uploadedAttachments.length > 0 && (
          <div className="attachment-list">
            <h3>Uploaded Files</h3>

            {uploadedAttachments.map((item) => (
              <div className="attachment-item" key={item.localId}>
                <div className="attachment-main">
                  <div>
                    <strong>{item.filename}</strong>
                    <p>{item.status}</p>
                  </div>

                  <div className="attachment-badges">
                    <span className={item.normalTextExtracted ? "badge success" : "badge"}>
                      Text: {item.normalTextExtracted ? "Yes" : "No"}
                    </span>
                    <span className={item.ocrScanned ? "badge success" : "badge"}>
                      OCR: {item.ocrScanned ? "Yes" : "No"}
                    </span>
                    <span className={item.featuresFound > 0 ? "badge success" : "badge"}>
                      Features: {item.featuresFound}
                    </span>
                  </div>
                </div>

                <div className="attachment-stats">
                  <span>Text chars: {item.normalTextCount}</span>
                  <span>OCR chars: {item.ocrTextCount}</span>
                </div>
              </div>
            ))}
          </div>
        )}

        {ocrWarnings.length > 0 && (
          <div className="warning-box">
            <AlertTriangle size={18} />
            <div>
              <strong>OCR Warning</strong>
              {renderList([...new Set(ocrWarnings)])}
            </div>
          </div>
        )}

        {ocrCleanedText && (
          <details className="details-box">
            <summary>
              View cleaned OCR text <ChevronDown size={16} />
            </summary>
            <pre>{ocrCleanedText}</pre>
          </details>
        )}
      </section>
    );
  }

  function renderFeatureReview() {
    return (
      <section className="card feature-review-card">
        <div className="section-heading">
          <FileSearch size={23} />
          <div>
            <p className="eyebrow">Step 3</p>
            <h2>Analyze RFQ Package</h2>
            <p>
              Review detected features if needed, then let the system clean duplicates and generate final tool suggestions.
            </p>
          </div>
        </div>

        <div className="process-defaults">
          <label>
            Default Operation
            <select
              value={processDefaults.operation}
              onChange={(event) => updateProcessDefault("operation", event.target.value)}
            >
              <option>OP10</option>
              <option>OP20</option>
              <option>OP30</option>
              <option>OP40</option>
              <option>Unknown</option>
            </select>
          </label>

          <label>
            Material
            <input
              value={processDefaults.material}
              onChange={(event) => updateProcessDefault("material", event.target.value)}
              placeholder="Cast Iron"
            />
          </label>

          <label>
            Coolant
            <select
              value={processDefaults.coolant}
              onChange={(event) => updateProcessDefault("coolant", event.target.value)}
            >
              <option>Not sure</option>
              <option>Yes</option>
              <option>No</option>
              <option>Dry</option>
            </select>
          </label>

          <label>
            Adaptor
            <input
              value={processDefaults.machine_adaptor}
              onChange={(event) => updateProcessDefault("machine_adaptor", event.target.value)}
              placeholder="BT50"
            />
          </label>
        </div>

        <div className="review-actions">
          <button
            className="primary-btn no-margin"
            onClick={analyzeRfqPackage}
            disabled={packageLoading || attachmentLoading}
          >
            {packageLoading ? <Loader2 className="spin" size={18} /> : <Sparkles size={18} />}
            Analyze RFQ Package
          </button>

          <button className="secondary-btn" onClick={selectAllFeatures}>
            Select All
          </button>

          <button className="secondary-btn" onClick={unselectAllFeatures}>
            Unselect All
          </button>

          <button
            className="secondary-btn"
            onClick={suggestToolsForSelectedFeatures}
            disabled={suggestionLoading}
          >
            {suggestionLoading ? <Loader2 className="spin" size={18} /> : <Wrench size={18} />}
            Suggest Selected Only
          </button>
        </div>

        {packageAnalysis && (
          <div className="result-card">
            <div className="sub-heading">
              <Sparkles size={18} />
              <h3>Package Analysis Result</h3>
            </div>

            <div className="info-grid">
              <div>
                <span>Final Features</span>
                <strong>{packageAnalysis.final_feature_count}</strong>
              </div>
              <div>
                <span>Tool Suggestions</span>
                <strong>{packageAnalysis.tool_suggestion_count}</strong>
              </div>
              <div>
                <span>Duplicates Removed</span>
                <strong>{packageAnalysis.removed_duplicates?.length || 0}</strong>
              </div>
            </div>

            {packageAnalysis.removed_duplicates?.length > 0 && (
              <details className="details-box">
                <summary>
                  View removed duplicates <ChevronDown size={16} />
                </summary>
                <pre>{JSON.stringify(packageAnalysis.removed_duplicates, null, 2)}</pre>
              </details>
            )}
          </div>
        )}

        {reviewFeatures.length === 0 ? (
          <div className="empty-state">
            <FileSearch size={36} />
            <h3>No drawing features detected yet</h3>
            <p>
              Upload drawing PDFs or scanned images above. Detected holes, threads, bores, and other
              machining features will appear here automatically.
            </p>
          </div>
        ) : (
          <div className="feature-table-wrap">
            <table className="feature-table">
              <thead>
                <tr>
                  <th>Use</th>
                  <th>Feature</th>
                  <th>Size</th>
                  <th>Qty</th>
                  <th>OP</th>
                  <th>Depth</th>
                  <th>Tolerance</th>
                  <th>Hole Type</th>
                  <th>Source</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {reviewFeatures.map((feature) => (
                  <tr key={feature.id}>
                    <td>
                      <input
                        className="check-input"
                        type="checkbox"
                        checked={feature.selected}
                        onChange={() => toggleReviewFeature(feature.id)}
                      />
                    </td>

                    <td>
                      <input
                        value={feature.feature_type}
                        onChange={(event) =>
                          updateReviewFeature(feature.id, "feature_type", event.target.value)
                        }
                      />
                    </td>

                    <td>
                      <input
                        value={feature.size}
                        onChange={(event) =>
                          updateReviewFeature(feature.id, "size", event.target.value)
                        }
                      />
                    </td>

                    <td>
                      <input
                        type="number"
                        min="1"
                        value={feature.quantity}
                        onChange={(event) =>
                          updateReviewFeature(feature.id, "quantity", event.target.value)
                        }
                      />
                    </td>

                    <td>
                      <select
                        value={feature.operation}
                        onChange={(event) =>
                          updateReviewFeature(feature.id, "operation", event.target.value)
                        }
                      >
                        <option>OP10</option>
                        <option>OP20</option>
                        <option>OP30</option>
                        <option>OP40</option>
                        <option>Unknown</option>
                      </select>
                    </td>

                    <td>
                      <input
                        value={feature.depth}
                        onChange={(event) =>
                          updateReviewFeature(feature.id, "depth", event.target.value)
                        }
                        placeholder="-"
                      />
                    </td>

                    <td>
                      <input
                        value={feature.tolerance}
                        onChange={(event) =>
                          updateReviewFeature(feature.id, "tolerance", event.target.value)
                        }
                        placeholder="-"
                      />
                    </td>

                    <td>
                      <select
                        value={feature.hole_type}
                        onChange={(event) =>
                          updateReviewFeature(feature.id, "hole_type", event.target.value)
                        }
                      >
                        <option>Not sure</option>
                        <option>Through</option>
                        <option>Blind</option>
                        <option>Not applicable</option>
                      </select>
                    </td>

                    <td>
                      <div className="source-cell">
                        <span>{feature.source_file || "Package analysis"}</span>
                        <small>{feature.source_text}</small>
                      </div>
                    </td>

                    <td>
                      <button className="danger-link" onClick={() => removeReviewFeature(feature.id)}>
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <details className="manual-details">
          <summary>
            <PlusCircle size={18} />
            Add Feature Manually
          </summary>

          <div className="manual-panel">
            <div className="form-grid">
              <label>
                Feature Type
                <input
                  value={manualFeatureForm.feature_type}
                  onChange={(event) => updateManualForm("feature_type", event.target.value)}
                  placeholder="Internal Thread / Hole / Bore / Face / Chamfer"
                />
              </label>

              <label>
                Size
                <input
                  value={manualFeatureForm.size}
                  onChange={(event) => updateManualForm("size", event.target.value)}
                  placeholder="M12 x 1.75 / Ø10.30 / Ø108"
                />
              </label>

              <label>
                Quantity
                <input
                  type="number"
                  min="1"
                  value={manualFeatureForm.quantity}
                  onChange={(event) => updateManualForm("quantity", event.target.value)}
                />
              </label>

              <label>
                Operation
                <select
                  value={manualFeatureForm.operation}
                  onChange={(event) => updateManualForm("operation", event.target.value)}
                >
                  <option>OP10</option>
                  <option>OP20</option>
                  <option>OP30</option>
                  <option>OP40</option>
                  <option>Unknown</option>
                </select>
              </label>

              <label>
                Material
                <input
                  value={manualFeatureForm.material}
                  onChange={(event) => updateManualForm("material", event.target.value)}
                  placeholder="Cast Iron"
                />
              </label>

              <label>
                Depth
                <input
                  value={manualFeatureForm.depth}
                  onChange={(event) => updateManualForm("depth", event.target.value)}
                  placeholder="20 mm / 2D / Not sure"
                />
              </label>

              <label>
                Tolerance
                <input
                  value={manualFeatureForm.tolerance}
                  onChange={(event) => updateManualForm("tolerance", event.target.value)}
                  placeholder="6H / H7 / ±0.02"
                />
              </label>

              <label>
                Hole Type
                <select
                  value={manualFeatureForm.hole_type}
                  onChange={(event) => updateManualForm("hole_type", event.target.value)}
                >
                  <option>Not sure</option>
                  <option>Through</option>
                  <option>Blind</option>
                  <option>Not applicable</option>
                </select>
              </label>

              <label>
                Coolant
                <select
                  value={manualFeatureForm.coolant}
                  onChange={(event) => updateManualForm("coolant", event.target.value)}
                >
                  <option>Not sure</option>
                  <option>Yes</option>
                  <option>No</option>
                  <option>Dry</option>
                </select>
              </label>

              <label>
                Adaptor
                <input
                  value={manualFeatureForm.machine_adaptor}
                  onChange={(event) => updateManualForm("machine_adaptor", event.target.value)}
                  placeholder="BT50"
                />
              </label>
            </div>

            <div className="button-row">
              <button className="secondary-btn" onClick={addManualFeatureToReview}>
                Add to Review Table
              </button>
              <button className="primary-btn no-margin" onClick={suggestManualTool}>
                Suggest This Manual Feature
              </button>
            </div>
          </div>
        </details>
      </section>
    );
  }

  function renderEngineerQuickReview(suggestion) {
    const primary = suggestion.primary_recommendation || {};
    const advancedInputs = suggestion.advanced_inputs || {};

    return (
      <div className="engineer-review">
        <div className="engineer-review-header">
          <Sparkles size={18} />
          <h4>Engineer Quick Review</h4>
        </div>

        <div className="review-grid">
          <div>
            <span>Recommended Tool</span>
            <strong>{primary.tool || suggestion.suggested_tool}</strong>
          </div>
          <div>
            <span>Decision</span>
            <strong>{suggestion.engineer_summary || "Engineer approval required."}</strong>
          </div>
          <div>
            <span>Use When</span>
            <strong>{primary.when_to_use || "Application engineer should verify."}</strong>
          </div>
          <div>
            <span>Inputs</span>
            <strong>
              {advancedInputs.hole_type || "Not sure"} / {advancedInputs.coolant || "Not sure"} /{" "}
              {advancedInputs.machine_adaptor || "Not specified"}
            </strong>
          </div>
        </div>

        <div className="two-column">
          <div>
            <h5>Confirm Before Tooling</h5>
            {renderList(suggestion.missing_information)}
          </div>
          <div>
            <h5>Main Risks</h5>
            {renderList(suggestion.risk_notes)}
          </div>
        </div>
      </div>
    );
  }

  function renderRecommendationBlock(title, recommendation) {
    if (!recommendation) {
      return null;
    }

    return (
      <div className="recommendation-block">
        <h4>{title}</h4>
        <div className="recommendation-title">{recommendation.tool}</div>
        <p>{recommendation.when_to_use}</p>
      </div>
    );
  }

  function renderToolSuggestions() {
    if (!toolSuggestions.length) {
      return null;
    }

    return (
      <section className="card">
        <div className="section-heading">
          <Wrench size={23} />
          <div>
            <p className="eyebrow">Step 4</p>
            <h2>Final Tool Suggestions</h2>
            <p>These are cleaned package-level suggestions. Engineer approval is still required.</p>
          </div>
        </div>

        <div className="suggestion-stack">
          {toolSuggestions.map((suggestion, index) => (
            <div className="suggestion-card" key={`${suggestion.feature_type}-${suggestion.size}-${index}`}>
              <div className="suggestion-header">
                <div>
                  <span className="badge success">{suggestion.suggestion_method}</span>
                  <h3>
                    {suggestion.operation} · {suggestion.feature_type} · {suggestion.size}
                  </h3>
                </div>

                <button className="danger-link" onClick={() => removeSuggestion(index)}>
                  Remove
                </button>
              </div>

              {renderEngineerQuickReview(suggestion)}

              <div className="reason-box">
                <h4>Detailed Reason</h4>
                <p>{suggestion.reason}</p>
              </div>

              {renderRecommendationBlock("Primary Recommendation", suggestion.primary_recommendation)}

              {suggestion.alternative_recommendations?.length > 0 && (
                <div className="alternative-grid">
                  {suggestion.alternative_recommendations.map((item, altIndex) => (
                    <div className="alternative-card" key={`${item.tool}-${altIndex}`}>
                      {renderRecommendationBlock(item.option_name || "Alternative", item)}
                    </div>
                  ))}
                </div>
              )}

              <div className="approval-box">
                <CheckCircle size={18} />
                <span>Engineer verification required before final tooling decision.</span>
              </div>
            </div>
          ))}
        </div>
      </section>
    );
  }

  function renderCommonTools() {
    return (
      <section className="card">
        <div className="section-heading">
          <Layers size={23} />
          <div>
            <p className="eyebrow">Step 5</p>
            <h2>Detect Common Tools</h2>
            <p>Find tools repeated across OP10, OP20, and other operations.</p>
          </div>
        </div>

        <button className="primary-btn no-margin" onClick={detectCommonTools} disabled={commonLoading}>
          {commonLoading ? <Loader2 className="spin" size={18} /> : <Layers size={18} />}
          Detect Common Tools
        </button>

        {commonToolResult && (
          <div className="two-column">
            <div>
              <h3>Common Tools</h3>
              {commonToolResult.common_tools?.length ? (
                commonToolResult.common_tools.map((tool, index) => (
                  <div className="mini-card" key={`common-${index}`}>
                    <strong>{tool.suggested_tool}</strong>
                    <p>
                      {tool.feature_type} · {tool.size}
                    </p>
                    <p>Operations: {tool.operations.join(", ")}</p>
                    <span className="badge success">Quote only once</span>
                  </div>
                ))
              ) : (
                <p className="muted">No common tools found yet.</p>
              )}
            </div>

            <div>
              <h3>Unique Tools</h3>
              {commonToolResult.unique_tools?.length ? (
                commonToolResult.unique_tools.map((tool, index) => (
                  <div className="mini-card" key={`unique-${index}`}>
                    <strong>{tool.suggested_tool}</strong>
                    <p>
                      {tool.feature_type} · {tool.size}
                    </p>
                    <p>Operations: {tool.operations.join(", ")}</p>
                  </div>
                ))
              ) : (
                <p className="muted">No unique tools found yet.</p>
              )}
            </div>
          </div>
        )}
      </section>
    );
  }

  return (
    <div className="app-shell">
      <header className="hero">
        <div className="hero-content">
          <div className="logo-mark">
            <Wrench size={30} />
          </div>

          <div>
            <p className="hero-kicker">Surge Engineers · AI tooling workflow</p>
            <h1>Surge AI Tooling Assistant</h1>
            <p>
              Read RFQs, scan drawings, extract machining features, and generate tool suggestions.
            </p>
          </div>
        </div>

        <div className="status-card">
          <div className="status-row">
            <Activity size={17} />
            <strong>Backend</strong>
            <span className={health ? "status-dot on" : "status-dot"}></span>
          </div>

          <div className="status-row">
            <Bot size={17} />
            <strong>Groq</strong>
            <span className={health?.llm_available ? "status-dot on" : "status-dot"}></span>
          </div>

          <div className="status-row">
            <FileSearch size={17} />
            <strong>OCR</strong>
            <span className={health?.ocr_available ? "status-dot on" : "status-dot"}></span>
          </div>

          <button className="tiny-btn" onClick={checkHealth} disabled={healthLoading}>
            {healthLoading ? <Loader2 className="spin" size={14} /> : <RefreshCw size={14} />}
            Refresh
          </button>
        </div>
      </header>

      {error && (
        <div className="error-banner">
          <AlertTriangle size={18} />
          <span>{error}</span>
        </div>
      )}

      <main className="main-grid">
        <section className="card">
          <div className="section-heading">
            <FileText size={23} />
            <div>
              <p className="eyebrow">Step 1</p>
              <h2>Paste RFQ Email</h2>
              <p>Extract customer, component, adaptor, operations, delivery notes, and missing data.</p>
            </div>
          </div>

          <textarea
            value={rfqText}
            onChange={(event) => setRfqText(event.target.value)}
            placeholder="Paste email content here..."
            rows={8}
          />

          <div className="center-row">
            <button className="primary-btn" onClick={extractRfq} disabled={rfqLoading}>
              {rfqLoading ? <Loader2 className="spin" size={18} /> : <Search size={18} />}
              Extract RFQ Details
            </button>
          </div>

          {renderExtractedData()}
        </section>

        {renderAttachmentCard()}
        {renderFeatureReview()}
        {renderToolSuggestions()}
        {renderCommonTools()}
      </main>
    </div>
  );
}

export default App;