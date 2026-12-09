"""Reusable, bounded Tavily Basic Search tool. No arbitrary URLs or hidden retries."""
import ipaddress
import json
import time
from urllib.parse import urlsplit, urlunsplit
import httpx
from pydantic import BaseModel, Field
from langchain_core.tools import StructuredTool
from langsmith import tracing_context
from app.schemas.salary import PublicSource

class SearchArguments(BaseModel):
    query: str = Field(min_length=3, max_length=1000)

class SearchError(Exception):
    def __init__(self, code, *, retry=False):
        self.code, self.retry = code, retry
        super().__init__(code)

def public_url(value):
    if not isinstance(value, str) or len(value) > 2000: return None
    try:
        u = urlsplit(value); host = u.hostname or ""
        if u.scheme != "https" or u.username or u.password or u.port not in (None,443): return None
        if not host or "." not in host or host.endswith((".local", ".internal", ".localhost")): return None
        try:
            if not ipaddress.ip_address(host).is_global: return None
        except ValueError: pass
        return urlunsplit((u.scheme,u.netloc,u.path,u.query,""))
    except ValueError: return None

class TavilySearch:
    def __init__(self, settings, *, transport=None):
        self.settings, self.transport = settings, transport

    def search(self, query, context):
        if not self.settings.tavily_api_key or not self.settings.tavily_api_key.get_secret_value():
            raise SearchError("research_configuration")
        context.check()
        timeout = min(self.settings.tavily_timeout_seconds, context.deadline-time.monotonic())
        if timeout <= 0: context.check(); raise SearchError("research_temporary", retry=True)
        # Fixed Basic search with auto parameters disabled: never upgrade to advanced/research.
        body = {"query": query, "search_depth":"basic", "topic":"general", "max_results":5,
            "include_answer":False, "include_raw_content":False, "auto_parameters":False,
            "include_usage":True, "include_published_date":True}
        try:
            with httpx.Client(timeout=timeout, transport=self.transport, trust_env=False, follow_redirects=False) as client:
                with client.stream("POST", "https://api.tavily.com/search", json=body,
                    headers={"Authorization":"Bearer "+self.settings.tavily_api_key.get_secret_value()}) as response:
                    status=response.status_code
                    if status in (401,403): raise SearchError("research_configuration")
                    if status in (402,432,433): raise SearchError("research_budget")
                    if status == 429 or status >= 500: raise SearchError("research_temporary",retry=True)
                    if status != 200: raise SearchError("research_request")
                    chunks=[]; size=0
                    for chunk in response.iter_bytes():
                        context.check(); size+=len(chunk)
                        if size > 300000: raise SearchError("research_response")
                        chunks.append(chunk)
            data=json.loads(b"".join(chunks))
            if not isinstance(data,dict) or not isinstance(data.get("results"),list): raise SearchError("research_response")
            return data
        except (httpx.TransportError, httpx.TimeoutException): raise SearchError("research_temporary",retry=True) from None
        except (ValueError, UnicodeError): raise SearchError("research_response") from None

    def tool(self, context):
        # Deliberately scoped tool invocation, rather than an unrestricted agent/tool loop.
        def execute(query: str): return self.search(query, context)
        return StructuredTool.from_function(execute, name="tavily_basic_search",
            description="Find public salary evidence using one bounded Tavily Basic Search request.",
            args_schema=SearchArguments)

    def invoke(self, query, context):
        with tracing_context(enabled=False, parent=False):
            return self.tool(context).invoke({"query":query},config={"callbacks":[]})

def sources(data, retrieved_at):
    output=[]
    for row in data.get("results",[])[:5]:
        if not isinstance(row,dict): continue
        url=public_url(row.get("url")); excerpt=row.get("content"); title=row.get("title")
        if not url or not isinstance(excerpt,str) or not excerpt.strip(): continue
        # Store exactly what the PublicSource schema yields (it strips whitespace), so later provenance
        # checks compare like with like. Search titles can carry stray leading/trailing whitespace.
        title=title.strip()[:300].rstrip() if isinstance(title,str) else ""
        published=row.get("published_date")
        output.append({"url":url,"title":title or url,"excerpt":excerpt.strip()[:4000].rstrip(),"retrieved_at":retrieved_at,
            "published_date":(published.strip()[:100] or None) if isinstance(published,str) else None})
    return output
