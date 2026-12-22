"""LangChain chat-model adapter with bounded OpenAI-compatible transport and call accounting."""
import json
import logging
import re
import sys
import time
from urllib.parse import urlsplit
import httpx
from pydantic import ConfigDict, Field, PrivateAttr, SecretStr
from typing import Literal
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, convert_to_messages, convert_to_openai_messages
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_core.prompts import ChatPromptTemplate
from langsmith import tracing_context
from app.core.config import get_settings
from app.prompts.correction import ARRAY_REPLY, CORRECTION
from app.schemas.model_output import object_reply
from app.workers import diagnostics

logger = logging.getLogger(__name__)

# Which check failed (value-free); persisted in llm_calls.error_detail and job attempt diagnostics.
DETAILS = frozenset({"missing_api_key", "invalid_endpoint", "endpoint_changed", "invalid_request_options", "deadline_exceeded",
    "timeout", "transport_error", "response_too_large", "response_unreadable", "output_truncated",
    "content_filtered", "unexpected_tool_call", "missing_tool_call", "unexpected_finish_reason",
    "content_not_text", "text_with_tool_calls", "invalid_tool_calls", "tool_arguments_invalid", "model_not_served"})


class ProviderError(Exception):
    def __init__(self, code, *, retry=False, detail=None):
        self.code, self.retry = code, retry
        self.detail = detail if detail in DETAILS or (type(detail) is str and re.fullmatch(r"http_[1-5][0-9]{2}", detail)) else None
        super().__init__(code)  # Never attach provider response/credentials/prompt.


def finish_detail(reason):
    """Map a provider finish_reason to an allowlisted detail; unknown values are never echoed."""
    return {"length": "output_truncated", "content_filter": "content_filtered", "tool_calls": "unexpected_tool_call",
        "stop": "missing_tool_call"}.get(reason, "unexpected_finish_reason") if type(reason) is str else "unexpected_finish_reason"


def valid_endpoint(value):
    """Any OpenAI-compatible https base URL. The API key is sent as a bearer token, so plain http,
    embedded credentials, query strings and fragments are rejected."""
    try:
        url = urlsplit(value)
        url.port
    except (ValueError, TypeError, AttributeError):
        return False
    return (url.scheme == "https" and bool(url.hostname) and not url.username and not url.password
            and not url.query and not url.fragment)


def configured(settings):
    return bool(settings.llm_api_key and settings.llm_api_key.get_secret_value() and
                settings.llm_model and valid_endpoint(settings.llm_base_url))


# Models the configured endpoint serves (GET /models), per base URL: (read at, ids). Read only for LLM_MODEL=auto or
# after the endpoint rejected the configured model, so a working setup sends no extra request.
_SERVED = {}
_SERVED_TTL = 300
# Endpoints whose configured model turned out not to be served: their requests resolve the model first.
_CHECKED = set()


def served_models(settings, transport=None, *, fresh=False):
    """Model ids the configured endpoint lists, cached for five minutes; None when the list cannot be read."""
    base = settings.llm_base_url.rstrip("/")
    cached = _SERVED.get(base)
    if cached and not fresh and time.monotonic() - cached[0] < _SERVED_TTL:
        return cached[1]
    key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else ""
    if not key or not valid_endpoint(base):
        return None
    try:
        with httpx.Client(timeout=10, transport=transport, trust_env=False) as client:
            response = client.get(base + "/models", headers={"Authorization": "Bearer " + key})
        listed = response.json().get("data") if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    ids = [item["id"] for item in listed if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]] \
        if isinstance(listed, list) else []
    if not ids:
        return None
    _SERVED[base] = (time.monotonic(), ids)
    return ids


def choose_model(requested, served):
    """The configured model when it is served; with LLM_MODEL=auto, or when the endpoint serves exactly one other
    model (a self-hosted server), that model; otherwise the configured one, for the provider's own error to explain."""
    if not served or requested in served:
        return requested
    if requested == "auto" or len(served) == 1:
        return served[0]
    return requested


def resolve_model(settings, requested, transport=None):
    if requested != "auto" and settings.llm_base_url.rstrip("/") not in _CHECKED:
        return requested
    chosen = choose_model(requested, served_models(settings, transport))
    if chosen == "auto":
        raise ProviderError("provider_configuration", detail="model_not_served")
    return chosen


class AlibabaChatModel(BaseChatModel):
    """One LangChain invocation = one bounded HTTP request, never an implicit retry.

    The callable is private so snapshots, credentials and worker context are never
    serialized as LangChain model parameters. Database accounting stays in CallContext.
    """
    model_config = ConfigDict(hide_input_in_errors=True)
    model_name: str
    api_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    base_url: str | None = None
    temperature: float | None = Field(default=None, ge=0, lt=2, allow_inf_nan=False)
    max_tokens: int = Field(default=8000, ge=1, le=32768, strict=True)
    timeout: float = Field(default=45, gt=0, le=300, allow_inf_nan=False)
    max_retries: Literal[0] = 0
    _request: object = PrivateAttr()

    def __init__(self, model_name, request, **parameters):
        super().__init__(model_name=model_name, cache=False, callbacks=[], verbose=False,
            disable_streaming=True, **parameters)
        self._request = request

    @property
    def _llm_type(self):
        return "wehire-alibaba-bounded"

    @property
    def _identifying_params(self):
        return {"model_name": self.model_name, "base_url": self.base_url,
            "temperature": self.temperature, "max_tokens": self.max_tokens,
            "timeout": self.timeout, "max_retries": self.max_retries}

    def bind_tools(self, tools, *, tool_choice="auto", **kwargs):
        if kwargs:
            raise ProviderError("provider_request", detail="invalid_request_options")
        return self.bind(tools=[convert_to_openai_tool(tool) for tool in tools], tool_choice=tool_choice)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if stop or set(kwargs) - {"tools", "tool_choice"}:
            raise ProviderError("provider_request", detail="invalid_request_options")
        if kwargs:
            message = self._request(convert_to_openai_messages(messages), **kwargs)
        else:
            message = AIMessage(content=self._request(convert_to_openai_messages(messages)))
        return ChatResult(generations=[ChatGeneration(message=message)])


class AlibabaProvider:
    def __init__(self, settings=None, *, transport=None):
        self.settings = settings or get_settings()
        self.transport = transport

    def generate(self, snapshot, messages, context):
        # BaseMessage instances are literal content, so JSON/XML braces in untrusted
        # resume text or previous outputs never become prompt-template variables.
        # Explicitly suppress LangSmith even if tracing is enabled in the host env.
        with tracing_context(enabled=False, parent=False):
            prompt = ChatPromptTemplate.from_messages(convert_to_messages(messages))
            model = AlibabaChatModel(snapshot.model,
                lambda rendered: self._request(rendered, context, model),
                api_key=self.settings.llm_api_key, base_url=snapshot.base_url,
                temperature=snapshot.temperature, max_tokens=snapshot.max_tokens,
                timeout=snapshot.timeout_seconds, max_retries=0)
            rendered = prompt.invoke({}, config={"callbacks": []})
            response = model.invoke(rendered, config={"callbacks": []})
            # Asked for one JSON object, some models wrap it in a one-item array or a code fence.
            return object_reply(response.content)

    def request_tools(self, snapshot, messages, context, tools, *, tool_choice="required"):
        """One accounted request using LangChain's native tool-call contract."""
        with tracing_context(enabled=False, parent=False):
            model = AlibabaChatModel(snapshot.model,
                lambda rendered, **options: self._request(rendered, context, model, **options),
                api_key=self.settings.llm_api_key, base_url=snapshot.base_url,
                temperature=snapshot.temperature, max_tokens=snapshot.max_tokens,
                timeout=snapshot.timeout_seconds, max_retries=0)
            return model.bind_tools(tools, tool_choice=tool_choice).invoke(
                convert_to_messages(messages), config={"callbacks": []})

    def _model_rejected(self, requested):
        """The endpoint refused the request: read the models it lists. Returns the listed model to use instead when
        the configured one is not among them (remembered by this process); None when the list cannot settle it."""
        served = served_models(self.settings, self.transport, fresh=True)
        if not served or requested in served:
            return None
        _CHECKED.add(self.settings.llm_base_url.rstrip("/"))
        chosen = choose_model(requested, served)
        logger.warning("Model %r is not served by the configured endpoint; it lists %s.%s", requested, served[:10],
            f" Using {chosen!r} instead." if chosen != requested else " Set LLM_MODEL to one of them or to auto.")
        if chosen == requested:
            raise ProviderError("provider_configuration", detail="model_not_served")
        return chosen

    def _request(self, messages, context, model, *, tools=None, tool_choice=None):
        if not model.api_key or not model.api_key.get_secret_value():
            raise ProviderError("provider_configuration", detail="missing_api_key")
        if not valid_endpoint(model.base_url):
            raise ProviderError("provider_configuration", detail="invalid_endpoint")
        # The key belongs to the currently configured provider: never send it to an endpoint pinned
        # by an older job snapshot after LLM_BASE_URL has changed.
        if model.base_url.rstrip("/") != self.settings.llm_base_url.rstrip("/"):
            raise ProviderError("provider_configuration", detail="endpoint_changed")
        context.check()
        remaining = context.deadline - time.monotonic()
        if remaining <= 0:
            context.check()
            raise ProviderError("provider_temporary", retry=True, detail="deadline_exceeded")
        timeout = min(model.timeout, remaining)
        # LLM_MODEL=auto, or a configured model the endpoint turned out not to serve, becomes the model it lists.
        model_name = resolve_model(self.settings, model.model_name, self.transport)
        # Provider-specific options (LLM_EXTRA_BODY) first; application-owned fields always win.
        body = {**self.settings.llm_request_extras, "model": model_name, "messages": messages,
                "response_format": {"type": "json_object"}, "max_tokens": model.max_tokens}
        if tools is not None:
            body.pop("response_format", None)
            body.update(tools=tools, tool_choice=tool_choice)
        if model.temperature is not None:
            body["temperature"] = model.temperature
        request_id=None
        outcome={}
        failure=None
        try:
            try:
                # No implicit retries or redirects; each outbound request has one accounting row.
                with httpx.Client(timeout=timeout, transport=self.transport, trust_env=False) as client:
                    with client.stream("POST", model.base_url.rstrip("/") + "/chat/completions",
                        headers={"Authorization": "Bearer " + model.api_key.get_secret_value()}, json=body) as response:
                        status=response.status_code
                        outcome["status"]=status
                        request_id=response.headers.get("x-request-id")
                        chunks, size = [], 0
                        for chunk in response.iter_bytes():
                            size += len(chunk)
                            if size > 500000:
                                _capture(context,{},request_id)
                                raise ProviderError("invalid_model_output", detail="response_too_large")
                            chunks.append(chunk)
                            # Bound total response time. Lease cancellation is checked after
                            # capturing a complete response so known usage is not discarded.
                            if time.monotonic() >= context.deadline:
                                data=_decode_response(chunks)
                                outcome["data"]=data
                                _capture(context,data,request_id)
                                context.check()
                data=_decode_response(chunks)
                outcome["data"]=data
                # Refused because the configured model is not served (nothing billed): send the same request once
                # more with the model the endpoint lists, before anything is recorded for this call.
                if status in (401, 403, 404) and model_name == model.model_name and self._model_rejected(model_name):
                    return self._request(messages, context, model, tools=tools, tool_choice=tool_choice)
                _capture(context,data,request_id)
                context.check()
                http = f"http_{status}" if type(status) is int and 100 <= status <= 599 else None
                if status == 429 or status >= 500:
                    raise ProviderError("provider_temporary", retry=True, detail=http)
                if status in (401, 403):
                    raise ProviderError("provider_configuration", detail=http)
                if status != 200:
                    raise ProviderError("provider_request", detail=http)
                try:
                    choice = data["choices"][0]
                    choice["message"]
                except (KeyError, IndexError, TypeError):
                    raise ProviderError("invalid_model_output", detail="response_unreadable") from None
                if tools is not None:
                    if tool_choice == "auto" and choice.get("finish_reason") == "stop":
                        content=choice["message"].get("content")
                        if not isinstance(content,str):
                            raise ProviderError("invalid_model_output", detail="content_not_text")
                        if choice["message"].get("tool_calls"):
                            raise ProviderError("invalid_model_output", detail="text_with_tool_calls")
                        return AIMessage(content=content)
                    message = choice["message"]
                    calls = message.get("tool_calls")
                    # Some providers end a tool-call reply with "stop"; only a reply cut off mid-call is unusable.
                    if choice.get("finish_reason") not in ("tool_calls", "stop") or not isinstance(calls, list) or not calls:
                        raise ProviderError("invalid_model_output", detail=finish_detail(choice.get("finish_reason"))
                            if choice.get("finish_reason") != "tool_calls" else "invalid_tool_calls")
                    parsed = []
                    # At most three calls per round are run; any more are left out rather than failing the round.
                    for index, call in enumerate(calls[:3]):
                        try:
                            arguments = json.loads(call["function"]["arguments"] or "{}")
                        except (ValueError, KeyError, TypeError):
                            raise ProviderError("invalid_model_output", detail="tool_arguments_invalid") from None
                        if not isinstance(arguments, dict):
                            raise ProviderError("invalid_model_output", detail="tool_arguments_invalid")
                        identifier = call.get("id") if isinstance(call.get("id"), str) and call.get("id") else f"call-{index}"
                        parsed.append({"name": call["function"]["name"], "args": arguments, "id": identifier})
                    return AIMessage(content=message.get("content") or "", tool_calls=parsed)
                if choice.get("finish_reason") != "stop":
                    raise ProviderError("invalid_model_output", detail=finish_detail(choice.get("finish_reason")))
                value = choice["message"].get("content")
                if not isinstance(value, str):
                    raise ProviderError("invalid_model_output", detail="content_not_text")
                return value
            except httpx.TimeoutException:
                if request_id is not None:_capture(context,{},request_id)
                raise ProviderError("provider_temporary", retry=True, detail="timeout") from None
            except httpx.TransportError:
                if request_id is not None:_capture(context,{},request_id)
                raise ProviderError("provider_temporary", retry=True, detail="transport_error") from None
            except (ValueError, KeyError, IndexError, TypeError):
                raise ProviderError("invalid_model_output", detail="response_unreadable") from None
        except ProviderError as error:
            failure=error
            raise
        finally:
            _log_payload(context, body, outcome, failure)


def _decode_response(chunks):
    try:
        data=json.loads(b"".join(chunks))
        return data if isinstance(data,dict) else {}
    except (ValueError,UnicodeError):
        return {}


def _capture(context, data, request_id=None):
    callback=getattr(context,"record_response",None)
    if callback is not None:callback(data,request_id)


def _log_payload(context, body, outcome, error):
    """Best-effort developer copy of the request/response (llm_run_logs); never fails the call."""
    callback=getattr(context,"record_payload",None)
    if callback is None:return
    detail=getattr(error,"detail",None) or getattr(error,"code",None) if isinstance(error,ProviderError) else None
    try:callback(body,outcome.get("data"),outcome.get("status"),detail)
    except Exception:  # noqa: BLE001 - debugging logs must not change the call's outcome.
        pass


class CallContext:
    """Wrap worker context with an optional observer; never holds a DB session."""
    def __init__(self, context, recorder, identifier):
        self.context,self.recorder,self.identifier=context,recorder,identifier
        self.started=time.monotonic()
        self.finished=False
        self.logging_failed=False

    def __getattr__(self, name):
        return getattr(self.context,name)

    def record_response(self, data, request_id=None):
        if self.recorder is not None:
            try:self.recorder.response(self.identifier,data,request_id)
            except Exception:
                self.logging_failed=True
                raise

    def record_payload(self, request, response, http_status=None, error=None):
        if self.recorder is not None and hasattr(self.recorder,"payload"):
            self.recorder.payload(self.identifier,request,response,http_status,error)

    def finish(self, status, validation, error=None, *, validation_errors=None):
        if self.finished or self.logging_failed:return
        self.finished=True
        if self.recorder is not None:
            # Agents call finish() inside their except blocks: describe the active exception
            # (value-free) so every failed call records which check failed and where.
            active = sys.exc_info()[1] if (error or validation == "failed") else None
            options = {"validation_errors": validation_errors} if validation_errors is not None else {}
            if active is not None:
                options["error_detail"] = diagnostics.describe(active, frame_limit=diagnostics.CAUSE_FRAMES)
            self.recorder.finish(self.identifier,status,validation,error,
                max(0,int((time.monotonic()-self.started)*1000)), **options)



class ReplyRejected(ValueError):
    """Raised by a parse step that already knows which rules a reply broke (value-free issues) and, optionally,
    a hint for the retry written from the snapshot, never from the reply."""
    def __init__(self, issues, hint=None):
        super().__init__("reply_rejected")
        self.issues, self.hint = issues, hint


def _is_array(raw):
    """Whether a reply is a JSON array at the top level (after unwrapping a code fence)."""
    try:
        return isinstance(json.loads(object_reply(raw)), list)
    except (TypeError, ValueError):
        return False


def retry_once(context, snapshot, messages, parse, *, provider, agent_name, purpose, feedback, log, first_call=1):
    """One model call, and when its reply cannot be used (invalid JSON, wrong shape, or a check in parse fails)
    exactly one more, with the problems listed but no values. parse(raw) returns the result or raises ValueError /
    ProviderError("invalid_model_output"). Provider errors (quota, network, timeouts) are never retried here.
    Returns (result, calls used); a reply that still fails raises ProviderError("invalid_model_output") carrying
    .calls, so callers keep their call numbering."""
    recorder = getattr(context, "llm_recorder", None)
    parent = None
    for attempt in (0, 1):
        context.check()
        number = first_call + attempt
        identifier = recorder.start(snapshot, number, parent, agent_name=agent_name,
            purpose="repair" if attempt else purpose) if recorder else None
        observed = CallContext(context, recorder, identifier)
        raw = None
        try:
            raw = provider.generate(snapshot, messages, observed)
            observed.record_response({})
            context.check()
            result = parse(object_reply(raw))
            observed.finish("completed", "passed")
            return result, attempt + 1
        except (ValueError, ProviderError) as error:
            invalid = not isinstance(error, ProviderError) or error.code == "invalid_model_output"
            issues = (error.issues if isinstance(error, ReplyRejected) else feedback(error)) if invalid else None
            observed.finish("completed" if invalid else "failed", "failed" if invalid else "not_run",
                "invalid_model_output" if invalid else error.code, validation_errors=issues)
            if not invalid:
                raise
            log(number, issues)
            if attempt:
                failure = ProviderError("invalid_model_output")
                failure.calls = attempt + 1
                raise failure from None
            parent = identifier
            # The rejected reply is not sent back: shown its own answer, qwen4-max copied it word for word
            # (jobs 837 and 848). The retry is the original request plus a note naming what was wrong.
            hints = [ARRAY_REPLY] if _is_array(raw) else []
            hints += [error.hint] if getattr(error, "hint", None) else []
            correction = "\n".join([CORRECTION.format(issues=json.dumps(issues)), *hints])
            messages = [*messages, {"role": "user", "content": correction}]
        except BaseException:
            observed.finish("interrupted", "not_run", "call_interrupted")
            raise
