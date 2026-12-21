from typing import Literal

from pydantic import BaseModel, Field

DocumentType = Literal["saudi_national_id", "passport"]
TestLabel = Literal["genuine", "impostor", "attack_print", "attack_screen", "unknown"]


class SessionCreate(BaseModel):
    document_type: DocumentType
    issuing_country: str | None = Field(default=None, min_length=3, max_length=3, description="ISO 3166 alpha-3")
    test_label: TestLabel = "unknown"
    note: str | None = Field(default=None, max_length=500)


class DocumentFields(BaseModel):
    full_name: str | None = None
    document_number: str | None = None
    date_of_birth: str | None = None  # YYYY-MM-DD
    dob_calendar: Literal["gregorian", "hijri"] = "gregorian"
    expiry_date: str | None = None
    expiry_calendar: Literal["gregorian", "hijri"] = "gregorian"
    nationality: str | None = None
    sex: str | None = None
    mrz_line1: str | None = None
    mrz_line2: str | None = None


class FieldsSubmit(BaseModel):
    fields: DocumentFields
    source: Literal["copilot_manual", "typed"]
    # Values as Copilot returned them, before the tester corrected them (for accuracy tracking)
    extracted: dict[str, str] | None = None
    copilot_raw: str | None = Field(default=None, max_length=50_000)


class ReviewSubmit(BaseModel):
    decision: Literal["verified", "rejected", "retry_requested"]
    reason: str = Field(min_length=3, max_length=2000)
