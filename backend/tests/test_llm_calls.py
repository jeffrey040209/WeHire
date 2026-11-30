"""Pure metadata/adapter checks. Every HTTP response is mocked, never live Alibaba."""
import json
from types import SimpleNamespace
import httpx
import pytest
from app.agents import scorecard_drafting as agent
from app.core.config import Settings
from app.services.llm_calls import response_metadata
from test_scorecards import context, snapshot, output


def response(content=None,usage=None):
    return {"id":"chatcmpl-test-001","model":"deepseek-v4.1-flash-1017",
        "choices":[{"finish_reason":"stop","message":{"content":content or json.dumps(output())}}],
        **({"usage":usage} if usage is not None else {}),"secret":"must-not-be-recorded"}


def usage():
    return {"prompt_tokens":100,"completion_tokens":25,"total_tokens":125,
        "prompt_tokens_details":{"cached_tokens":40},"completion_tokens_details":{"reasoning_tokens":5}}


def test_allowlisted_usage_extraction_ignores_optional_details():
    parsed=response_metadata(response(usage=usage()))
    assert parsed=={"provider_request_id":"chatcmpl-test-001","returned_model":"deepseek-v4.1-flash-1017",
        "input_tokens":100,"output_tokens":25,"total_tokens":125}
    assert "must-not-be-recorded" not in json.dumps(parsed)


@pytest.mark.parametrize("value",[None,True,-1,1.5,"100",2**70])
def test_missing_or_invalid_usage_is_unknown_not_zero(value):
    parsed=response_metadata({"usage":{"prompt_tokens":value}})
    assert parsed["input_tokens"] is None and parsed["total_tokens"] is None
    assert response_metadata({})["output_tokens"] is None
    assert response_metadata({"usage":{"prompt_tokens":0}})["input_tokens"]==0


def test_safe_provider_ids_and_malformed_optional_details():
    parsed=response_metadata({"id":"secret@example.com","model":"private model with spaces",
        "usage":{"prompt_tokens_details":[],"completion_tokens_details":"bad"}},"req-safe-001")
    assert parsed["provider_request_id"]=="req-safe-001" and parsed["returned_model"] is None


def test_response_observed_before_lease_cancellation():
    observations=[];checks=[]
    ctx=context()
    def check():
        if checks:raise RuntimeError("cancelled")
    ctx.check=check
    ctx.record_response=lambda data,request_id:observations.append(response_metadata(data,request_id))
    def respond(request):
        checks.append(True)
        return httpx.Response(200,json=response(usage=usage()))
    provider=agent.AlibabaProvider(Settings(_env_file=None,dashscope_api_key="synthetic-key"),transport=httpx.MockTransport(respond))
    with pytest.raises(RuntimeError,match="cancelled"):provider.generate(snapshot(),[],ctx)
    assert observations[0]["total_tokens"]==125


def test_error_response_can_still_report_usage():
    observations=[];ctx=context();ctx.record_response=lambda data,request_id:observations.append(response_metadata(data,request_id))
    provider=agent.AlibabaProvider(Settings(_env_file=None,dashscope_api_key="synthetic-key"),
        transport=httpx.MockTransport(lambda request:httpx.Response(429,json={"request_id":"req-rate-001","usage":usage()})))
    with pytest.raises(agent.ProviderError,match="provider_temporary"):provider.generate(snapshot(),[],ctx)
    assert observations[0]["total_tokens"]==125


def test_response_header_id_survives_interrupted_body():
    class BrokenStream(httpx.SyncByteStream):
        def __iter__(self):
            raise httpx.ReadTimeout("private-network-error")
            yield b""
    observations=[];ctx=context()
    ctx.record_response=lambda data,request_id:observations.append(response_metadata(data,request_id))
    provider=agent.AlibabaProvider(Settings(_env_file=None,dashscope_api_key="synthetic-key"),
        transport=httpx.MockTransport(lambda request:httpx.Response(200,headers={"x-request-id":"req-partial-001"},stream=BrokenStream())))
    with pytest.raises(agent.ProviderError,match="provider_temporary"):provider.generate(snapshot(),[],ctx)
    assert observations[0]["provider_request_id"]=="req-partial-001"
    assert observations[0]["total_tokens"] is None
