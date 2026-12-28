"""Technical interview question bank: one set of questions per level, each labelled with the skill it tests, with a
model answer, key points, what an answer at each rating sounds like, red flags and follow-ups; and the AI call that
writes a level's questions from the role and its approved scorecard criteria."""
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.interview_competencies import CriterionLevel, Key, Line
from app.schemas.model_output import MODEL_REPLY, clip
from app.schemas.vacancy import Input

MAX_QUESTIONS = 40  # per level, AI and staff questions together
MAX_WRITE = 30  # questions one write asks for; the AI writes them in batches
BATCH = 8  # questions one AI call writes
DEFAULT_WRITE = 3


def batches(count):
    """How many AI calls a write of count questions takes."""
    return -(-count // BATCH)
QuestionType = Literal["concept", "scenario", "debugging", "experience", "coding"]
Point = Annotated[Line, Field(min_length=2, max_length=200)]
MAX_SOLUTION = 3000


def code_lines(value):
    """Code as written: line breaks and indentation kept, tabs as four spaces, trailing spaces and the blank lines
    around it trimmed."""
    if not isinstance(value, str):
        return value
    lines = [line.rstrip() for line in value.expandtabs(4).splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


class Question(Input):
    """One question as staff left it. skill is a short label for what it tests; solution is a coding question's
    working code (answer then says why it works); answer_levels is empty or four texts, for ratings 1 to 4."""
    key: Key | None = None
    skill: Line = Field(default="", max_length=80)
    type: QuestionType = "concept"
    question: str = Field(min_length=5, max_length=1500)
    answer: str = Field(default="", max_length=4000)
    solution: str = Field(default="", max_length=MAX_SOLUTION)
    key_points: list[Point] = Field(default_factory=list, max_length=6)
    answer_levels: list[Annotated[Line, Field(max_length=300)]] = Field(default_factory=list, max_length=4)
    red_flags: list[Point] = Field(default_factory=list, max_length=4)
    follow_ups: list[Annotated[Line, Field(min_length=5, max_length=300)]] = Field(default_factory=list, max_length=3)
    source: Literal["ai", "staff"] = "staff"

    @field_validator("question")
    @classmethod
    def tidy(cls, value):
        # A coding task may span lines; trailing spaces and blank runs are trimmed.
        return "\n".join(line.rstrip() for line in value.strip().splitlines())

    @field_validator("solution")
    @classmethod
    def code(cls, value):
        return code_lines(value)

    @model_validator(mode="after")
    def four_levels(self):
        if self.answer_levels and len(self.answer_levels) != 4:
            raise ValueError("Answer levels need all four ratings, or none")
        return self


MAX_LANGUAGE = 100
CodingLanguage = Annotated[Line, Field(max_length=MAX_LANGUAGE)]
# How hard a level's coding question is. Staff choose it per level; until they do, the level sets it.
CodingDifficulty = Literal["easy", "medium", "hard"]
LEVEL_DIFFICULTY: dict[str, CodingDifficulty] = {"intern": "easy", "junior": "easy", "senior": "medium", "lead": "hard", "manager": "hard"}


def default_difficulty(level):
    """The coding difficulty a level gets until staff choose one: easy for interns and juniors, medium for
    seniors, hard for leads and managers (medium when the level is unknown)."""
    return LEVEL_DIFFICULTY.get(level or "", "medium")


class BankEdit(Input):
    """A level's questions exactly as staff left them; revision is the one they opened. coding_language, when
    given, replaces the level's coding language; left out, it stays as it is."""
    level: CriterionLevel = ""
    revision: int = Field(ge=0)
    questions: list[Question] = Field(default_factory=list, max_length=MAX_QUESTIONS)
    coding_language: CodingLanguage | None = None


class WriteRequest(Input):
    """Write a level's questions with AI: how many, and whether one may be a coding question when the role needs it.
    coding_language, when given, is saved as the level's coding language first; empty lets the AI choose.
    coding_difficulty, when given, is saved as the level's coding difficulty first; left out, the saved one (or the
    level's default) is used."""
    level: CriterionLevel = ""
    count: int = Field(default=DEFAULT_WRITE, ge=1, le=MAX_WRITE)
    coding: bool = True
    coding_language: CodingLanguage | None = None
    coding_difficulty: CodingDifficulty | None = None


# ---------- the AI call ----------

class DraftedQuestion(Input):
    model_config = MODEL_REPLY
    skill: Annotated[Line, clip(80)] = Field(min_length=2, max_length=80, description="The skill this question tests, 2 to 5 words.")
    type: QuestionType = Field(description="concept, scenario, debugging, experience or coding")
    question: Annotated[str, clip(1500)] = Field(min_length=10, max_length=1500, description="The question, as the interviewer says or shows it.")
    answer: Annotated[str, clip(4000)] = Field(min_length=20, max_length=4000,
        description="A model answer for this level; for a coding question, one or two sentences on why the solution works.")
    solution: Annotated[str, clip(MAX_SOLUTION)] = Field(default="", max_length=MAX_SOLUTION,
        description="Coding question only: the working code, one statement per line with real line breaks and indentation. Empty otherwise.")
    key_points: list[Annotated[Line, clip(200)]] = Field(min_length=2, max_length=6, description="What a good answer must cover, 3 to 5 short phrases.")
    answer_levels: list[Annotated[Line, clip(300)]] = Field(min_length=4, max_length=4,
        description="Exactly four texts: what a 1 (weak), 2 (partial), 3 (good) and 4 (excellent) answer sounds like.")
    red_flags: list[Annotated[Line, clip(200)]] = Field(default_factory=list, max_length=4, description="Answers that are a warning sign, 1 to 3.")
    follow_ups: list[Annotated[Line, clip(300)]] = Field(min_length=1, max_length=3, description="1 or 2 follow-up questions to go deeper.")

    @field_validator("key_points", "red_flags", "follow_ups", mode="before")
    @classmethod
    def at_most(cls, value, info):
        limit = {"key_points": 6, "red_flags": 4, "follow_ups": 3}[info.field_name]
        return value[:limit] if isinstance(value, list) else value

    @field_validator("solution")
    @classmethod
    def code(cls, value):
        return code_lines(value)

    @model_validator(mode="after")
    def coding_solution(self):
        # A coding question needs its code on real lines (job 915 came back as one flattened line); other types
        # carry no code.
        if self.type != "coding":
            return self.model_copy(update={"solution": ""}) if self.solution else self
        if len(self.solution) < 10:
            raise ValueError("A coding question needs its working code in solution")
        if len(self.solution) > 80 and "\n" not in self.solution:
            raise ValueError("Write the solution code over several lines, one statement per line, not as one line")
        return self


class QuestionsOutput(Input):
    """One AI reply: one batch of at most BATCH questions."""
    model_config = MODEL_REPLY
    # Extras are cut to the count asked for instead of failing the reply.
    questions: list[DraftedQuestion] = Field(min_length=1, max_length=BATCH * 2)

    @field_validator("questions", mode="before")
    @classmethod
    def first_ones(cls, value):
        return value[:BATCH * 2] if isinstance(value, list) else value


class QuestionsWritten(Input):
    """Every batch of one write together: what the job saves."""
    questions: list[DraftedQuestion] = Field(min_length=1, max_length=MAX_WRITE)


class SnapshotCriterion(Input):
    """One criterion of the role's approved (resume) scorecard at this level: what the role needs, and how much."""
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    weight: float | None = Field(default=None, ge=0, le=100)


class QuestionsSnapshot(Input):
    vacancy_id: int = Field(gt=0)
    bank_id: int = Field(gt=0)
    configuration_id: int = Field(gt=0)
    source_revision: int = Field(gt=0)
    role_title: str = Field(min_length=1, max_length=200)
    level: str = Field(default="", max_length=16)
    years: str = Field(default="", max_length=40)
    jd: str = Field(default="", max_length=20000)
    responsibilities: str = Field(default="", max_length=20000)
    # Jobs queued before 0063 carry a tech stack; it is no longer sent to the model.
    tech_stack: str = Field(default="", max_length=1000)
    coding_language: str = Field(default="", max_length=MAX_LANGUAGE)
    # Jobs queued before 0069 have none; the prompt then falls back to the level.
    coding_difficulty: CodingDifficulty | Literal[""] = ""
    criteria: list[SnapshotCriterion] = Field(default_factory=list, max_length=20)
    count: int = Field(ge=1, le=MAX_WRITE)
    coding: bool
    provider: Literal["alibaba"] = "alibaba"
    model: str
    base_url: str
    temperature: float = Field(ge=0, le=1)
    max_tokens: int = Field(ge=1, le=8000)
    timeout_seconds: float = Field(gt=0, le=300)


class QuestionsResult(Input):
    vacancy_id: int = Field(gt=0)
    bank_id: int = Field(gt=0)
    output: QuestionsWritten
    # Each batch is one call, plus one repair call when its reply could not be used.
    model_calls: int = Field(ge=1, le=2 * batches(MAX_WRITE))
