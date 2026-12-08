"""LangChain chat-model adapter with bounded Alibaba transport and call accounting."""
import json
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

class ProviderError(Exception):
    def __init__(self, code, *, retry=False):
        self.code, self.retry = code, retry
        super().__init__(code)  # Never attach provider response/credentials/prompt.


def valid_endpoint(value):
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        return False
    host = url.hostname or ""
    return (url.scheme == "https" and not url.username and not url.password and
        not url.query and not url.fragment and port in (None, 443) and
        (host in {"dashscope.aliyuncs.com", "dashscope-intl.aliyuncs.com", "dashscope-us.aliyuncs.com"}
         or host.endswith(".maas.aliyuncs.com")) and
        url.path.rstrip("/") == "/compatible-mode/v1")


def configured(settings):
    return bool(settings.dashscope_api_key and settings.dashscope_api_key.get_secret_value() and
                settings.scorecard_model and valid_endpoint(settings.dashscope_base_url))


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
    timeout: float = Field(default=45, gt=0, le=60, allow_inf_nan=False)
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
            raise ProviderError("provider_request")
        return self.bind(tools=[convert_to_openai_tool(tool) for tool in tools], tool_choice=tool_choice)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if stop or set(kwargs) - {"tools", "tool_choice"}:
            raise ProviderError("provider_request")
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
                api_key=self.settings.dashscope_api_key, base_url=snapshot.base_url,
                temperature=snapshot.temperature, max_tokens=snapshot.max_tokens,
                timeout=snapshot.timeout_seconds, max_retries=0)
            rendered = prompt.invoke({}, config={"callbacks": []})
            response = model.invoke(rendered, config={"callbacks": []})
            return response.content

    def request_tools(self, snapshot, messages, context, tools, *, tool_choice="required"):
        """One accounted request using LangChain's native tool-call contract."""
        with tracing_context(enabled=False, parent=False):
            model = AlibabaChatModel(snapshot.model,
                lambda rendered, **options: self._request(rendered, context, model, **options),
                api_key=self.settings.dashscope_api_key, base_url=snapshot.base_url,
                temperature=snapshot.temperature, max_tokens=snapshot.max_tokens,
                timeout=snapshot.timeout_seconds, max_retries=0)
            return model.bind_tools(tools, tool_choice=tool_choice).invoke(
                convert_to_messages(messages), config={"callbacks": []})

    def _request(self, messages, context, model, *, tools=None, tool_choice=None):
        if not model.api_key or not model.api_key.get_secret_value() or not valid_endpoint(model.base_url):
            raise ProviderError("provider_configuration")
        context.check()
        remaining = context.deadline - time.monotonic()
        if remaining <= 0:
            context.check()
            raise ProviderError("provider_temporary", retry=True)
        timeout = min(model.timeout, remaining)
        body = {"model": model.model_name, "messages": messages,
                "response_format": {"type": "json_object"}, "enable_thinking": False,
                "max_tokens": model.max_tokens}
        if tools is not None:
            body.pop("response_format", None)
            body.update(tools=tools, tool_choice=tool_choice)
        if model.temperature is not None:
            body["temperature"] = model.temperature
        request_id=None
        try:
            # No implicit retries or redirects; each outbound request has one accounting row.
            with httpx.Client(timeout=timeout, transport=self.transport, trust_env=False) as client:
                with client.stream("POST", model.base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": "Bearer " + model.api_key.get_secret_value()}, json=body) as response:
                    status=response.status_code
                    request_id=response.headers.get("x-request-id")
                    chunks, size = [], 0
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > 500000:
                            _capture(context,{},request_id)
                            raise ProviderError("invalid_model_output")
                        chunks.append(chunk)
                        # Bound total response time. Lease cancellation is checked after
                        # capturing a complete response so known usage is not discarded.
                        if time.monotonic() >= context.deadline:
                            data=_decode_response(chunks)
                            _capture(context,data,request_id)
                            context.check()
            data=_decode_response(chunks)
            _capture(context,data,request_id)
            context.check()
            if status == 429 or status >= 500:
                raise ProviderError("provider_temporary", retry=True)
            if status in (401, 403):
                raise ProviderError("provider_configuration")
            if status != 200:
                raise ProviderError("provider_request")
            choice = data["choices"][0]
            if tools is not None:
                if tool_choice == "auto" and choice.get("finish_reason") == "stop":
                    content=choice["message"].get("content")
                    if not isinstance(content,str) or choice["message"].get("tool_calls"):
                        raise ProviderError("invalid_model_output")
                    return AIMessage(content=content)
                if choice.get("finish_reason") != "tool_calls":
                    raise ProviderError("invalid_model_output")
                message = choice["message"]
                calls = message.get("tool_calls")
                if not isinstance(calls, list) or not calls or len(calls) > 3:
                    raise ProviderError("invalid_model_output")
                parsed = []
                for call in calls:
                    arguments = json.loads(call["function"]["arguments"])
                    if not isinstance(arguments, dict) or not isinstance(call["id"], str):
                        raise ProviderError("invalid_model_output")
                    parsed.append({"name": call["function"]["name"], "args": arguments, "id": call["id"]})
                return AIMessage(content=message.get("content") or "", tool_calls=parsed)
            if choice.get("finish_reason") != "stop":
                raise ProviderError("invalid_model_output")
            value = choice["message"]["content"]
            if not isinstance(value, str):
                raise ProviderError("invalid_model_output")
            return value
        except (httpx.TimeoutException, httpx.TransportError):
            if request_id is not None:_capture(context,{},request_id)
            raise ProviderError("provider_temporary", retry=True) from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise ProviderError("invalid_model_output") from None


def _decode_response(chunks):
    try:
        data=json.loads(b"".join(chunks))
        return data if isinstance(data,dict) else {}
    except (ValueError,UnicodeError):
        return {}


def _capture(context, data, request_id=None):
    callback=getattr(context,"record_response",None)
    if callback is not None:callback(data,request_id)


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

    def finish(self, status, validation, error=None, *, validation_errors=None):
        if self.finished or self.logging_failed:return
        self.finished=True
        if self.recorder is not None:
            self.recorder.finish(self.identifier,status,validation,error,
                max(0,int((time.monotonic()-self.started)*1000)),
                **({"validation_errors": validation_errors} if validation_errors is not None else {}))

