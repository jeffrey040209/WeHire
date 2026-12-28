"""Read JSON data sections from model-facing messages for contract assertions."""
import json
import re

LABELS={"Role brief":"brief","HR revision request":"revision_request","Previous proposal":"previous_proposal",
    "Required output schema":"schema","Synthetic format example":"synthetic_example","Document ID":"document_id",
    "Document version":"document_version","Source segments":"segments","Approved configuration ID":"configuration_id",
    "Approved mandatory rules":"mandatory_rules","Role context":"role_context","Previous draft":"previous_draft",
    "Safe validation errors":"validation_errors","Previous rejected output":"previous_output","Original seniority":"seniority","Page number":"page",
    "Project passages":"project_passages"}


def prompt_data(content):
    matches=list(re.finditer(r"(?m)^([^\n]+?) \(JSON[^\n]*\):\n",content))
    assert matches,"Expected model-facing JSON data sections"
    result={"instruction":content[:matches[0].start()].strip()}
    for match in matches:
        key=LABELS[match.group(1)]
        assert key not in result,"Duplicate prompt section"
        result[key]=json.JSONDecoder().raw_decode(content[match.end():].lstrip())[0]
    return result
