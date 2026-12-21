"""Candidate-controlled answers only; identity and results are server assigned."""
from typing import Literal
from pydantic import Field,model_validator,field_validator
from app.schemas.vacancy import Input

Answer=Literal["yes","no","need_to_discuss"]

class AnswerInput(Input):
    question_id:int=Field(gt=0,strict=True)
    answer:Answer
    # Optional explanation for HR, e.g. "No, I can start on 15 April". Blank notes are stored as none.
    note:str|None=Field(default=None,max_length=1000)

    @field_validator("note")
    @classmethod
    def blank_note_is_none(cls,value):
        return value or None

class SubmitAnswers(Input):
    configuration_id:int=Field(gt=0,strict=True)
    questionnaire_id:int=Field(gt=0,strict=True)
    previous_submission_id:int|None=Field(default=None,gt=0,strict=True)
    answers:list[AnswerInput]=Field(max_length=250)

    @model_validator(mode="after")
    def unique_questions(self):
        ids=[item.question_id for item in self.answers]
        if len(ids)!=len(set(ids)):raise ValueError("Duplicate answer question IDs")
        return self

class ConfirmContext(Input):
    configuration_id:int=Field(gt=0,strict=True)
    confirmed:Literal[True]

    @field_validator("confirmed",mode="before")
    @classmethod
    def explicit_confirmation(cls,value):
        if value is not True:raise ValueError("Explicit boolean confirmation is required")
        return value
