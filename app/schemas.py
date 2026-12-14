import json
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

from app.document_info import parse_name as parse_document_name
from app.ids import (
    code_formats,
    describe_code_formats,
    is_patient_code,
    clean_patient_code,
    patient_code_pattern,
)


class RoleCreate(BaseModel):
    name: str = Field(min_length=1)
    permissions: List[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1)
    permissions: Optional[List[str]] = None


class Role(BaseModel):
    id: str
    name: str
    permissions: List[str]


class UserCreate(BaseModel):
    username: str = Field(min_length=1)
    email: EmailStr
    first_name: str
    last_name: str
    status: str = "active"
    is_active: bool = True
    role_id: Optional[str] = None


class UserUpdate(BaseModel):
    username: Optional[str] = Field(default=None, min_length=1)
    email: Optional[EmailStr] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    status: Optional[str] = None
    is_active: Optional[bool] = None
    role_id: Optional[str] = None


class User(BaseModel):
    id: str
    username: str
    email: str
    first_name: str
    last_name: str
    status: str
    is_active: bool
    role_id: Optional[str] = None
    created_at: datetime
    role_name: Optional[str] = None
    permissions: List[str] = Field(default_factory=list)

    @property
    def can_sign_in(self) -> bool:
        """Active only when the account is switched on AND its status is active.

        An `inactive` or `suspended` status blocks the account the same as
        unticking "Active" does.
        """
        return self.is_active and self.status == "active"


class UserBrief(BaseModel):
    id: str
    username: str
    first_name: str
    last_name: str
    is_active: bool


class DicomLoop(BaseModel):
    frames: int
    fps: float
    images: List[str]


class OriginalGrant(BaseModel):
    id: str
    file_id: str
    user_id: str
    username: Optional[str] = None
    reason: Optional[str] = None
    granted_by_id: Optional[str] = None
    granted_by_username: Optional[str] = None
    granted_at: Optional[datetime] = None
    revoked_by_id: Optional[str] = None
    revoked_at: Optional[str] = None


class OriginalGrantCreate(BaseModel):
    user_id: str = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Say why the original is needed")
        return value


_PATIENT_OPTIONAL_FIELDS = (
    "instcode",
    "pname",
    "pemail",
    "phone1",
    "phone2",
    "wphone1",
    "wphone2",
    "street",
    "street2",
    "street3",
    "city",
    "state",
    "zip",
    "country",
    "ptemail",
    "ptphone",
    "ptphone2",
    "ptwphone",
    "ptwphone2",
    "ptstreet",
    "ptstreet2",
    "ptstreet3",
    "ptcity",
    "ptstate",
    "ptzip",
    "ptcountry",
    "fstname",
    "lstname",
    "dt_reg",
    "dt_b",
    "dt_d",
    "deidentified_file_path",
)

PATIENT_IDENTIFIERS = ("fstname", "lstname", "ptemail")

PATIENT_IDENTITY_REQUIRED = (
    "At least one of fstname, lstname or ptemail is required"
)

APPLICATION_FILE_REQUIRED = "original_file_path is required"

PATIENT_CODE_REQUIRED = (
    "A patient code is required. It comes from the documents"
)


def patient_code_invalid(value: str) -> str:
    if code_formats():
        return f"'{value}' is not an allowed patient code. Allowed: {describe_code_formats()}"
    return (
        f"'{value}' is not a patient code. Expected two to four letters "
        f"followed by three or four digits (AA0001, AVDD1200); the pattern "
        f"is {patient_code_pattern()}"
    )


def patient_has_identity(values: Mapping[str, Any]) -> bool:
    return any(str(values.get(name) or "").strip() for name in PATIENT_IDENTIFIERS)


class _PatientFields(BaseModel):
    instcode: Optional[str] = None
    pname: Optional[str] = None
    pemail: Optional[EmailStr] = None
    phone1: Optional[str] = None
    phone2: Optional[str] = None
    wphone1: Optional[str] = None
    wphone2: Optional[str] = None
    street: Optional[str] = None
    street2: Optional[str] = None
    street3: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip: Optional[str] = None
    country: Optional[str] = None

    fstname: Optional[str] = None
    lstname: Optional[str] = None
    ptemail: Optional[EmailStr] = None
    ptphone: Optional[str] = None
    ptphone2: Optional[str] = None
    ptwphone: Optional[str] = None
    ptwphone2: Optional[str] = None
    ptstreet: Optional[str] = None
    ptstreet2: Optional[str] = None
    ptstreet3: Optional[str] = None
    ptcity: Optional[str] = None
    ptstate: Optional[str] = None
    ptzip: Optional[str] = None
    ptcountry: Optional[str] = None

    dt_reg: Optional[date] = None
    dt_b: Optional[date] = None
    dt_d: Optional[date] = None

    original_file_path: Optional[str] = Field(default=None, min_length=1)
    deidentified_file_path: Optional[str] = None

    no_records: Optional[bool] = None

    @field_validator(*_PATIENT_OPTIONAL_FIELDS, mode="before")
    @classmethod
    def _blank_to_null(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("original_file_path", mode="before")
    @classmethod
    def _strip_path(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip() or None
        return value


class PatientCreate(_PatientFields):
    id: str

    @field_validator("id", mode="before")
    @classmethod
    def _normalize_code(cls, value: Any) -> Any:
        return clean_patient_code(value)

    @field_validator("id")
    @classmethod
    def _check_code(cls, value: str) -> str:
        if not value:
            raise ValueError(PATIENT_CODE_REQUIRED)
        if not is_patient_code(value):
            raise ValueError(patient_code_invalid(value))
        return value

    @model_validator(mode="after")
    def _require_an_identifier(self) -> "PatientCreate":
        if not self.no_records and not patient_has_identity(self.model_dump()):
            raise ValueError(PATIENT_IDENTITY_REQUIRED)
        return self


class PatientUpdate(_PatientFields):
    pass


class Patient(_PatientFields):
    id: str

    pemail: Optional[str] = None
    ptemail: Optional[str] = None
    original_file_path: Optional[str] = None
    details_checked_at: Optional[str] = None
    details_checked_by: Optional[str] = None


DEID_STATUSES = ("pending", "queued", "processing", "done", "failed")


class PatientApplicationFile(BaseModel):
    id: str
    application_id: str
    original_file_name: str
    sanitized_file_name: str
    deidentified_file_name: Optional[str] = None
    file_extension: str
    mime_type: str
    file_size: int
    deid_status: str
    is_deidentified: bool
    created_at: datetime
    description: Optional[str] = None
    file_path: str
    de_identified_file_path: Optional[str] = None
    review_status: str = "pending"
    review_note: Optional[str] = None
    redaction_boxes: Optional[int] = None
    leaded_phi: bool = False

    @computed_field
    @property
    def modality(self) -> Optional[str]:
        parts = parse_document_name(self.deidentified_file_name or "")
        return parts and parts["modality"]

    @computed_field
    @property
    def document_date(self) -> Optional[str]:
        parts = parse_document_name(self.deidentified_file_name or "")
        return parts and parts["day"]

    @computed_field
    @property
    def redaction(self) -> Optional[str]:
        parts = parse_document_name(self.deidentified_file_name or "")
        return parts and parts["redaction"]


class DocumentInfoUpdate(BaseModel):
    modality: str
    document_date: str


REVIEW_STATUSES = ("pending", "approved", "rejected")


class LeadedMark(BaseModel):
    leaded_phi: bool


class FileReview(BaseModel):
    review_status: str = Field(pattern="^(approved|rejected)$")
    review_note: Optional[str] = None


class BulkResult(BaseModel):
    total: int
    changed: int
    skipped: int
    reasons: dict = Field(default_factory=dict)


class DeidProgress(BaseModel):
    file_id: str
    stage: str
    page: int = 0
    page_total: int = 0
    percent: float = 0.0
    file_index: int = 0
    file_total: int = 1
    updated_at: float = 0.0
    error: Optional[str] = None


class DeidProgressList(BaseModel):
    items: List[DeidProgress] = Field(default_factory=list)


class DeidBatchSummary(BaseModel):
    application_id: str
    total: int
    deidentified: int
    failed: int
    deidentified_names: List[str] = Field(default_factory=list)
    failed_names: List[str] = Field(default_factory=list)


class PatientApplicationFileUpdate(BaseModel):
    description: Optional[str] = None
    deid_status: Optional[str] = Field(
        default=None, pattern="^(pending|queued|processing|done|failed|deleted)$"
    )
    is_deidentified: Optional[bool] = None
    deidentified_file_name: Optional[str] = None
    de_identified_file_path: Optional[str] = None
    sanitized_file_name: Optional[str] = None
    redaction_boxes: Optional[int] = None
    leaded_phi: Optional[bool] = None
    review_status: Optional[str] = Field(
        default=None, pattern="^(pending|approved|rejected|deleted)$"
    )
    review_note: Optional[str] = None


class DeidentifiedFile(BaseModel):
    id: str
    application_id: str
    patient_id: str
    name: str
    original_file_name: str
    file_type: str
    file_size: int
    created_at: datetime
    deid_status: str
    de_identified_file_path: Optional[str] = None


class RejectedFile(BaseModel):
    id: str
    application_id: str
    patient_id: str
    original_file_name: str
    deidentified_file_name: Optional[str] = None
    file_extension: str
    file_size: int
    created_at: datetime
    deid_status: str
    review_note: Optional[str] = None
    has_original: bool
    has_deidentified: bool


METADATA_STATUSES = ("ok", "unsupported", "failed")

METADATA_EXTENSIONS = {
    "pdf": "pdf",
    "dcm": "dicom",
    "dicom": "dicom",
    "doc": "word",
    "docx": "word",
    "jpg": "image",
    "jpeg": "image",
    "png": "image",
    "tif": "image",
    "tiff": "image",
    "bmp": "image",
    "gif": "image",
}


class FileMetadata(BaseModel):
    id: str
    file_id: str
    file_type: str
    metadata: dict = Field(default_factory=dict)
    status: str
    error: Optional[str] = None
    created_at: datetime


class FileMetadataCreate(BaseModel):
    file_id: str
    file_type: str
    metadata: dict = Field(default_factory=dict)
    status: str = Field(pattern="^(ok|unsupported|failed)$")
    error: Optional[str] = None


class FileMetadataRow(FileMetadata):
    file_name: Optional[str] = None
    application_id: Optional[str] = None
    patient_id: Optional[str] = None


class WordBlock(BaseModel):
    kind: str
    style: str
    text: str


class WordPreview(BaseModel):
    blocks: List[WordBlock] = Field(default_factory=list)
    tables: List[List[List[str]]] = Field(default_factory=list)
    truncated: bool = False


UPLOAD_JOB_STATUSES = ("pending", "running", "done", "partial", "failed")


class UploadJobFile(BaseModel):
    name: str
    status: str = Field(pattern="^(pending|stored|failed)$")
    file_id: Optional[str] = None
    error: Optional[str] = None


class UploadJob(BaseModel):
    id: str
    application_id: str
    status: str
    total: int
    stored: int
    failed: int
    created_at: datetime
    finished_at: Optional[datetime] = None
    error: Optional[str] = None
    folder: Optional[str] = None
    files: List[UploadJobFile] = Field(default_factory=list)


APPLICATION_STATUSES = ("draft", "submitted", "approved", "rejected", "deleted")

_STATUS_PATTERN = "^(draft|submitted|approved|rejected|deleted)$"

ENROLLMENT_CHECKS = {
    "files_complete": "All required files were submitted",
    "eligible": "The patient is eligible",
    "consent": "The right consent form is present",
    "no_identifiers": "No identifiers were found",
}
PURGE_CHECK = "eligible"


class PatientApplicationCreate(BaseModel):
    patient_id: str = Field(min_length=1)
    status: str = Field(default="draft", pattern=_STATUS_PATTERN)
    description: Optional[str] = None
    assigned_to_id: Optional[str] = None
    original_file_path: Optional[str] = None

    @field_validator("assigned_to_id", "original_file_path", mode="before")
    @classmethod
    def _blank_to_null(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value


class PatientApplicationUpdate(BaseModel):
    status: Optional[str] = Field(default=None, pattern=_STATUS_PATTERN)
    description: Optional[str] = None
    status_reason: Optional[str] = None
    assigned_to_id: Optional[str] = None
    original_file_path: Optional[str] = None
    checklist: Optional[Dict[str, bool]] = None

    @field_validator("assigned_to_id", "original_file_path", mode="before")
    @classmethod
    def _blank_to_null(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value


class ApplicationRejection(BaseModel):
    reason: Optional[str] = None
    failed_checks: List[str] = Field(default_factory=list)


class PatientApplication(BaseModel):
    id: str
    patient_id: str
    submitted_by_id: Optional[str] = None
    reviewed_by_id: Optional[str] = None
    status: str
    description: Optional[str] = None
    created_by_id: Optional[str] = None
    updated_by_id: Optional[str] = None
    submitted_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
    status_reason: Optional[str] = None
    assigned_to_id: Optional[str] = None
    original_file_path: Optional[str] = None
    checklist: Optional[Dict[str, Any]] = None
    assigned_to_username: Optional[str] = None
    created_by_username: Optional[str] = None
    submitted_by_username: Optional[str] = None
    reviewed_by_username: Optional[str] = None

    @field_validator("checklist", mode="before")
    @classmethod
    def _parse_checklist(cls, value: Any) -> Any:
        if isinstance(value, str):
            try:
                return json.loads(value) if value.strip() else None
            except ValueError:
                return None
        return value


class AuditLogCreate(BaseModel):
    action: str = Field(pattern="^(CREATE|UPDATE|DELETE|REPLACE)$")
    entity_type: str
    entity_id: str
    user_id: Optional[str] = None
    old_values: Optional[dict] = None
    new_values: Optional[dict] = None


class AccessLog(BaseModel):
    id: str
    occurred_at: datetime
    action: str
    outcome: str
    actor_id: Optional[str] = None
    actor_username: Optional[str] = None
    actor_role: Optional[str] = None
    source_ip: Optional[str] = None
    user_agent: Optional[str] = None
    request_id: Optional[str] = None
    method: Optional[str] = None
    path: Optional[str] = None
    resource_type: Optional[str] = None
    resource_id: Optional[str] = None
    patient_id: Optional[str] = None
    application_id: Optional[str] = None
    identified: Optional[bool] = None
    record_count: Optional[int] = None
    byte_count: Optional[int] = None
    detail: Optional[str] = None

    @field_validator("occurred_at")
    @classmethod
    def _as_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


class AuditLog(BaseModel):
    id: str
    action: str
    entity_type: str
    entity_id: str
    user_id: Optional[str] = None
    old_values: Optional[dict] = None
    new_values: Optional[dict] = None
    created_at: datetime


class AbstractionCriteria(BaseModel):
    patient_ids: List[str] = Field(default_factory=list)
    modalities: List[str] = Field(default_factory=list)
    file_types: List[str] = Field(default_factory=list)
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    search: Optional[str] = None

    @field_validator("patient_ids", "modalities", "file_types", mode="before")
    @classmethod
    def _clean_list(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.split(",")
        if isinstance(value, list):
            return sorted({str(v).strip().upper() for v in value if str(v).strip()})
        return value

    @field_validator("modalities")
    @classmethod
    def _modality_codes(cls, value: List[str]) -> List[str]:
        from app.document_info import clean_modality

        codes = []
        for typed in value:
            code = clean_modality(typed)
            if code is None:
                raise ValueError(f"'{typed}' is not a known modality")
            codes.append(code)
        return sorted(set(codes))

    @field_validator("search", mode="before")
    @classmethod
    def _blank_search(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _date_order(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from is after date_to")
        return self


class AbstractionDocument(BaseModel):
    file_id: str
    application_id: str
    patient_id: str
    name: str
    file_type: str
    modality: Optional[str] = None
    document_date: Optional[str] = None


class AbstractionPreview(BaseModel):
    total: int
    patients: int
    documents: List[AbstractionDocument]


class AbstractionFolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    purpose: str = Field(min_length=1, max_length=1000)
    criteria: AbstractionCriteria
    assigned_to_id: Optional[str] = None

    @field_validator("name", "purpose")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Required")
        return value


class AbstractionFolder(BaseModel):
    id: str
    name: str
    purpose: Optional[str] = None
    owner_id: Optional[str] = None
    owner_username: Optional[str] = None
    status: str
    criteria: Optional[Dict[str, Any]] = None
    file_count: int = 0
    folder_path: Optional[str] = None
    created_at: Optional[datetime] = None
    expires_at: Optional[str] = None
    deleted_at: Optional[str] = None
    deleted_by_id: Optional[str] = None
    deleted_reason: Optional[str] = None
    assigned_to_id: Optional[str] = None
    assigned_to_username: Optional[str] = None

    @field_validator("criteria", mode="before")
    @classmethod
    def _parse_criteria(cls, value: Any) -> Any:
        if isinstance(value, str):
            try:
                return json.loads(value) if value.strip() else None
            except ValueError:
                return None
        return value


class AbstractionDelete(BaseModel):
    reason: Optional[str] = None
