"""Render code-owned LangChain templates once; dynamic values stay literal JSON data."""
import json
from langchain_core.prompts import PromptTemplate


def render_prompt(template, **values):
    prompt=PromptTemplate.from_template(template,template_format="f-string")
    if set(prompt.input_variables)!=set(values):
        # Report no values, prompt contents or arbitrary dynamic field names.
        raise ValueError("Prompt variables do not match the template")
    encoded={key:json.dumps(value,ensure_ascii=False,allow_nan=False) for key,value in values.items()}
    # format(), not invoke(): rendering does not start a traced/model Runnable.
    # Substituted strings are never evaluated as a second prompt template.
    return prompt.format(**encoded)
