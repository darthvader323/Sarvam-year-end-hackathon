from enum import Enum


class FamilyRole(str, Enum):
    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"


class ConsentType(str, Enum):
    STORY_STORAGE = "story_storage"
    VOICE_CLONING = "voice_cloning"


class ProfileStatus(str, Enum):
    ACTIVE = "active"
    DELETING = "deleting"
    DELETED = "deleted"


class RecordingType(str, Enum):
    INTERVIEW = "interview"
    STORY = "story"
    VOICE_SAMPLE = "voice_sample"
    DOCUMENT = "document"


class RecordingStatus(str, Enum):
    CREATED = "created"
    UPLOADING = "uploading"
    UPLOADED = "uploaded"
    TRANSCRIBING = "transcribing"
    TRANSCRIBED = "transcribed"
    EXTRACTING = "extracting"
    PROCESSED = "processed"
    FAILED = "failed"
    DELETING = "deleting"


class TranscriptionMode(str, Enum):
    TRANSCRIBE = "transcribe"
    VERBATIM = "verbatim"
    CODEMIX = "codemix"
    TRANSLATE = "translate"
    TRANSLIT = "translit"


class InterviewStatus(str, Enum):
    ACTIVE = "active"
    COMPLETED = "completed"


class VerificationStatus(str, Enum):
    NEEDS_REVIEW = "needs_review"
    VERIFIED = "verified"
    REJECTED = "rejected"


class FactStatus(str, Enum):
    EXPLICIT = "explicit"
    APPROXIMATE = "approximate"
    INFERRED = "inferred"
    UNCERTAIN = "uncertain"


class DateCertainty(str, Enum):
    CONFIRMED = "confirmed"
    APPROXIMATE = "approximate"
    UNKNOWN = "unknown"


class EntityType(str, Enum):
    PERSON = "person"
    PLACE = "place"
    ORGANIZATION = "organization"
    OTHER = "other"


class AnswerStatus(str, Enum):
    ANSWERED = "answered"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CONFLICTING_EVIDENCE = "conflicting_evidence"


class VoiceProfileStatus(str, Enum):
    PROCESSING = "processing"
    READY = "ready"
    APPROVED = "approved"
    FAILED = "failed"
    REVOKED = "revoked"
    DELETED = "deleted"


class NarrationStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    DELETED = "deleted"


class SpeakerType(str, Enum):
    PRESET = "preset"
    CLONED = "cloned"


class JobType(str, Enum):
    TRANSCRIPTION = "transcription"
    MEMORY_EXTRACTION = "memory_extraction"
    VOICE_CLONING = "voice_cloning"
    VOICE_TEST = "voice_test"
    NARRATION = "narration"
    PROFILE_DELETION = "profile_deletion"
    RECORDING_DELETION = "recording_deletion"
    DOCUMENT_READING = "document_reading"


class JobStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


INTERVIEW_CATEGORIES: list[dict[str, str]] = [
    {
        "id": "childhood",
        "name": "Childhood",
        "description": "Early memories, growing up, neighborhood, and games.",
        "starter_question_hi": "आपका बचपन कहाँ बीता था? आपकी सबसे पुरानी याद क्या है?",
        "starter_question_en": "Where did you spend your childhood, and what is your earliest memory?",
    },
    {
        "id": "family",
        "name": "Family",
        "description": "Parents, siblings, elders, home life, and family bonds.",
        "starter_question_hi": "अपने परिवार के बारे में बताइए—घर का माहौल कैसा हुआ करता था?",
        "starter_question_en": "Tell me about your family—what was daily life like at home?",
    },
    {
        "id": "education",
        "name": "Education",
        "description": "Schools, college, teachers, favorite subjects, and student life.",
        "starter_question_hi": "आपकी पढ़ाई कहाँ हुई? क्या कोई शिक्षक हैं जिन्हें आप आज भी याद करते हैं?",
        "starter_question_en": "Where did you study? Is there a teacher you still remember fondly?",
    },
    {
        "id": "friendships",
        "name": "Friendships",
        "description": "Close friends, adventures, and unforgettable moments together.",
        "starter_question_hi": "आपके सबसे करीबी दोस्त कौन थे और आप साथ में क्या करते थे?",
        "starter_question_en": "Who were your closest friends, and what did you love doing together?",
    },
    {
        "id": "career",
        "name": "Career",
        "description": "First job, work life, challenges, and proud achievements.",
        "starter_question_hi": "आपकी पहली नौकरी कैसी थी? वह दिन आपको कैसा याद है?",
        "starter_question_en": "What was your first job like, and how do you remember your first day?",
    },
    {
        "id": "relationships",
        "name": "Relationships",
        "description": "Love, marriage, partnerships, and building a life together.",
        "starter_question_hi": "आपकी शादी या जीवनसाथी से पहली मुलाकात की कहानी क्या है?",
        "starter_question_en": "How did you meet your partner, or what do you remember most about your wedding?",
    },
    {
        "id": "traditions",
        "name": "Traditions",
        "description": "Festivals, recipes, customs, songs, and cultural heritage.",
        "starter_question_hi": "बचपन में आपके घर त्योहार कैसे मनाए जाते थे?",
        "starter_question_en": "How did your family celebrate festivals when you were younger?",
    },
    {
        "id": "life_milestones",
        "name": "Life Milestones",
        "description": "Turning points, moves, journeys, and life-changing moments.",
        "starter_question_hi": "आपके जीवन का वह कौन सा पल था जिसने सब कुछ बदल दिया?",
        "starter_question_en": "What was a turning point or major milestone that changed your life?",
    },
    {
        "id": "life_lessons",
        "name": "Life Lessons",
        "description": "Values, hard-earned wisdom, and advice for future generations.",
        "starter_question_hi": "ज़िंदगी ने आपको सबसे बड़ी सीख क्या दी है?",
        "starter_question_en": "What is the most important lesson life has taught you?",
    },
    {
        "id": "hopes_and_aspirations",
        "name": "Hopes and Aspirations",
        "description": "Messages, dreams, and wishes for children and grandchildren.",
        "starter_question_hi": "आने वाली पीढ़ी के लिए आप क्या संदेश देना चाहते हैं?",
        "starter_question_en": "What message or hope would you like to leave for future generations?",
    },
]

SUPPORTED_BULBUL_EMOTION_TAGS: frozenset[str] = frozenset(
    {
        "<happy>",
        "<sad>",
        "<whisper>",
        "<fear>",
        "<confused>",
        "<excited>",
        "<angry>",
        "<warm>",
        "[LAUGH]",
        "[SIGH]",
        "[CRY]",
        "[PAUSE]",
        "[CHUCKLE]",
    }
)
