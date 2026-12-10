/** Plain-language labels for the backend's value-free failure reason codes (llm_calls.failure_reason). */
const LABELS: Record<string, string> = {
  output_truncated: "the response hit the output length limit",
  content_filtered: "the provider's content filter blocked the response",
  unexpected_tool_call: "the model asked to call a tool instead of answering",
  missing_tool_call: "the model answered without calling the required tool",
  unexpected_finish_reason: "the model stopped for an unexpected reason",
  content_not_text: "the response contained no text",
  text_with_tool_calls: "the response mixed text and tool calls",
  invalid_tool_calls: "the tool calls were missing or malformed",
  tool_arguments_invalid: "the tool-call arguments were not valid",
  response_unreadable: "the provider's response could not be read",
  response_too_large: "the response was too large",
  timeout: "the provider request timed out",
  transport_error: "the provider could not be reached",
  deadline_exceeded: "the job ran out of time before the request",
  missing_api_key: "no model API key is configured",
  invalid_endpoint: "the model endpoint is not allowed",
  endpoint_changed: "the model provider changed after this request was queued; start a new request",
  invalid_request_options: "the request used unsupported options",
};

export function failureReasonLabel(code?: string | null) {
  if (!code) return null;
  if (LABELS[code]) return LABELS[code];
  const http = /^http_(\d{3})$/.exec(code);
  return http ? `the provider returned HTTP ${http[1]}` : code.replaceAll("_", " ");
}
