"""Shared Alibaba JSON adapter and per-request accounting context."""
import json
import time
from urllib.parse import urlsplit
import httpx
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


class AlibabaProvider:
    def __init__(self, settings=None, *, transport=None):
        self.settings = settings or get_settings()
        self.transport = transport

    def generate(self, snapshot, messages, context):
        if not configured(self.settings) or not valid_endpoint(snapshot.base_url):
            raise ProviderError("provider_configuration")
        context.check()
        remaining = context.deadline - time.monotonic()
        timeout = max(0.1, min(snapshot.timeout_seconds, remaining))
        body = {"model": snapshot.model, "messages": messages,
                "response_format": {"type": "json_object"}, "enable_thinking": False,
                "max_tokens": 8000}
        request_id=None
        try:
            # No implicit retries or redirects; each outbound request has one accounting row.
            with httpx.Client(timeout=timeout, transport=self.transport, trust_env=False) as client:
                with client.stream("POST", snapshot.base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": "Bearer " + self.settings.dashscope_api_key.get_secret_value()}, json=body) as response:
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

    def finish(self, status, validation, error=None):
        if self.finished or self.logging_failed:return
        self.finished=True
        if self.recorder is not None:
            self.recorder.finish(self.identifier,status,validation,error,
                max(0,int((time.monotonic()-self.started)*1000)))

