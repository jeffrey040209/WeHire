"""Register all models and their ORM soft-delete policy."""
from app.models.external import ExternalAssessmentInvite, ExternalResumeReceipt
from app.models.disc import BuiltinDiscSubmission, BuiltinDiscDraft, BuiltinDiscReport, BuiltinDiscRoleFit
from app.models.iq import BuiltinIqSubmission, BuiltinIqDraft
from app.models.review import ScreeningRecommendation, ScreeningDecision, ScreeningValidation
from app.models.pipeline import RecruitmentRun, GraphCheckpoint
from app.models.screening import ScreeningResult
from app.models.eligibility import ApplicationScreeningContext, EligibilitySubmission, CandidateMandatoryAnswer
from app.models.questionnaire import Questionnaire, QuestionnaireItem
from app.models.identity import (
    AccountPhoto, Administrator, AdminSetup, Application, AuthSession, LoginRateLimit, Role, User, UserRole, Vacancy, VacancyAssignment,
)
from app.models.vacancy import VacancyLifecycle, EligibilityRule, RatingAnchor, ScreeningCriterion, VacancyConfiguration
from app.models.evidence import EvidenceExtraction, EvidenceSource, CandidateEvidence
from app.models.document import Document,DocumentContent,DocumentPhoto,ResumeUploadReceipt
from app.models.llm import LLMCall, LLMRunLog
from app.models.scorecard import ScorecardApplication
from app.models.workflow import AuditEvent, JobResult, ProcessingJob, WorkerPresence
from app.db import soft_delete as _soft_delete  # noqa: F401 -- register Session listeners


from app.models.library import (LibraryDocument, LibraryVersion, LibraryContent, LibraryReceipt, LibraryIndex, LibraryChunk, LibraryEmbedding, LibraryModelCall)
from app.models.vacancy_context import VacancyContextDocument, VacancyKnowledgeDocument  # noqa: E402,F401 -- after library models it references

from app.models.drafting import VacancyDraftApplication, InterviewQuestionSet

from app.models.salary import SalaryResearch, SalaryReview, ResearchToolCall, ResearchToolBudget

from app.models.assessment import AssessmentSubmission, AssessmentImage, AssessmentImageContent, AssessmentExtraction, AssessmentInterpretation

from app.models.assistant import AssistantConversation, AssistantMessage, AssistantToolCall, AssistantAction

from app.models.candidate_discovery import CandidateEvidenceIndex, CandidateEvidenceChunk

from app.models.assessment_link import AssessmentLink  # noqa: E402,F401

__all__ = [
    "AccountPhoto",
    "CandidateDiscoveryRun",
    "CandidateDiscoveryResult",
    "CandidateEvidenceIndex",
    "CandidateEvidenceChunk",
    "AssistantConversation",
    "AssistantMessage",
    "AssistantToolCall",
    "AssistantAction",
    "ScreeningRecommendation",
    "ScreeningValidation",
    "ScreeningDecision",
    "RecruitmentRun",
    "GraphCheckpoint",
    "ScreeningResult",
    "ApplicationScreeningContext",
    "EligibilitySubmission",
    "CandidateMandatoryAnswer",
    "Questionnaire",
    "QuestionnaireItem",
    "EvidenceExtraction",
    "EvidenceSource",
    "CandidateEvidence",
    "Document",
    "DocumentContent",
    "ResumeUploadReceipt",
    "LLMCall",
    "LLMRunLog",
    "ScorecardApplication",
    "AuditEvent",
    "JobResult",
    "ProcessingJob",
    "WorkerPresence",
    "VacancyLifecycle",
    "EligibilityRule",
    "RatingAnchor",
    "ScreeningCriterion",
    "VacancyConfiguration",
    "Administrator",
    "AdminSetup",
    "Application",
    "ExternalResumeReceipt",
    "AuthSession",
    "LoginRateLimit",
    "Role",
    "User",
    "UserRole",
    "Vacancy",
    "VacancyAssignment",
    "AssessmentSubmission",
    "AssessmentImage",
    "AssessmentImageContent",
    "AssessmentExtraction",
    "AssessmentInterpretation",
]



from app.models.discovery import CandidateDiscoveryRun, CandidateDiscoveryResult

from app.models.notifications import StaffNotificationState

from app.models.interview import Interview, GoogleConnection, StaffSignature, InterviewPrep, InterviewCompetencies, AppSetting, InterviewQuestionBank, InterviewFeedbackForm, InterviewFeedback  # noqa: E402,F401

from app.models.offer import Offer, OfferAttachment  # noqa: E402,F401
