HEALTH_WORKER = "health_worker"
CLINICIAN = "clinician"
ADMIN = "admin"
RESEARCHER = "researcher"
ROLES = (HEALTH_WORKER, CLINICIAN, ADMIN, RESEARCHER)

SEXES = ("female", "male", "other", "unknown")

DRAFT = "draft"
SUBMITTED = "submitted"
QUEUED = "queued"
PROCESSING = "processing"
COMPLETE = "complete"
FAILED = "failed"

QUALITY_PENDING = "pending"
QUALITY_PASSED = "passed"
QUALITY_FAILED = "failed"

RISK_LOW = "LOW"
RISK_ELEVATED = "ELEVATED"
RISK_HIGH = "HIGH"
RISK_UNCERTAIN = "UNCERTAIN"

BAND_HIGH = "HIGH"
BAND_LOW = "LOW"

REC_NO_REFERRAL = "NO_REFERRAL"
REC_REFER = "REFER_CONFIRMATORY"
REC_REVIEW = "REVIEW_REQUIRED"

REFERRAL_RECOMMENDED = "recommended"
REFERRAL_REFERRED = "referred"
REFERRAL_COMPLETED = "completed"
REFERRAL_DECLINED = "declined"

TEST_TYPES = ("sputum_smear", "genexpert", "chest_xray", "other")

REVIEW_CONFIRM = "CONFIRM"
REVIEW_OVERRIDE = "OVERRIDE"

ALLOWED_AUDIO_EXTENSIONS = (".wav", ".mp3", ".flac", ".ogg")

DISCLAIMER = (
    "Screening support only. This result does not diagnose tuberculosis. "
    "Confirm with clinical assessment and laboratory testing."
)
