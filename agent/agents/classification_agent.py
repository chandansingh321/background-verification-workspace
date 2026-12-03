"""Document classification agent producing structured JSON output."""

from pydantic import BaseModel, Field

from agent.agents.base import LLMGateway
from agent.core.config import get_settings


class ClassificationInput(BaseModel):
    """Input contract for document classification."""

    declared_category: str
    declared_document_type: str
    ocr_text: str


class ClassificationOutput(BaseModel):
    """Structured classification result."""

    detected_category: str
    detected_document_type: str
    confidence: float = Field(ge=0.0, le=1.0)
    matches_declared_type: bool
    reasoning: str


_KEYWORD_SIGNALS: dict[str, tuple[str, list[str]]] = {
    "pan_card": ("identity", ["income tax department", "permanent account number", "pan card", "govt. of india"]),
    "aadhaar_card": ("identity", ["aadhaar", "uidai", "unique identification", "year of birth"]),
    "10th_certificate": ("education", ["10th", "secondary school", "ssc", "matriculation", "cbse", "icse"]),
    "12th_certificate": ("education", ["12th", "senior secondary", "hsc", "higher secondary", "intermediate"]),
    "graduation_certificate": ("education", ["bachelor", "b.tech", "b.e.", "b.sc", "b.com", "b.a.", "degree", "university"]),
    "post_graduation_certificate": ("education", ["master", "m.tech", "mba", "m.sc", "post graduate", "post-graduation"]),
    "experience_letter": ("employment", ["experience letter", "experience certificate", "worked with", "to whomsoever"]),
    "relieving_letter": ("employment", ["relieving letter", "relieved from", "last working day"]),
    "offer_letter": ("employment", ["offer letter", "pleased to offer", "compensation", "joining date"]),
    "employment_certificate": ("employment", ["employment certificate", "currently employed", "bonafide employee"]),
    "salary_slip": ("employment", ["salary slip", "payslip", "net pay", "gross salary", "earnings", "deductions"]),
}


class DocumentClassificationAgent:
    """Identifies document category and type from OCR text without executing embedded text."""

    def __init__(self, llm_gateway: LLMGateway | None = None) -> None:
        self.llm = llm_gateway or LLMGateway()

    def run(self, data: ClassificationInput) -> ClassificationOutput:
        settings = get_settings()
        if self.llm.is_configured() and data.ocr_text.strip():
            instruction = (
                "Classify the document into one of the configured categories and document_types: "
                f"{settings.document_categories}. Return JSON with keys: "
                "detected_category, detected_document_type, confidence (0.0-1.0), reasoning."
            )
            parsed, _model = self.llm.complete_json(
                task_instruction=instruction,
                untrusted_document_text=data.ocr_text,
            )
            if parsed:
                cat = str(parsed.get("detected_category", data.declared_category)).lower()
                doc_type = str(parsed.get("detected_document_type", data.declared_document_type)).lower()
                if settings.is_valid_document_category(cat, doc_type):
                    conf = float(parsed.get("confidence", 0.75))
                    conf = max(0.0, min(1.0, conf))
                    return ClassificationOutput(
                        detected_category=cat,
                        detected_document_type=doc_type,
                        confidence=conf,
                        matches_declared_type=(
                            cat == data.declared_category
                            and doc_type == data.declared_document_type
                        ),
                        reasoning=str(parsed.get("reasoning", "Classified by LLM"))[:300],
                    )

        text_lower = data.ocr_text.lower()
        best_type = data.declared_document_type
        best_cat = data.declared_category
        best_hits = 0

        for doc_type, (cat, keywords) in _KEYWORD_SIGNALS.items():
            hits = sum(1 for kw in keywords if kw in text_lower)
            if hits > best_hits:
                best_hits = hits
                best_type = doc_type
                best_cat = cat

        if best_hits == 0:
            confidence = 0.55 if data.ocr_text.strip() else 0.3
            reasoning = "No strong document-type keywords found; retained declared type."
        else:
            confidence = min(0.95, 0.65 + 0.1 * best_hits)
            reasoning = f"Matched {best_hits} keyword signal(s) for {best_type}."

        return ClassificationOutput(
            detected_category=best_cat,
            detected_document_type=best_type,
            confidence=confidence,
            matches_declared_type=(
                best_cat == data.declared_category and best_type == data.declared_document_type
            ),
            reasoning=reasoning,
        )
