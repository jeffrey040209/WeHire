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

/** One value-free validation finding recorded on an AI call: a code and where in the reply it applies. */
export type ValidationFinding = { type: string; path?: (string | number)[] };

const COLLECTIONS: Record<string, string> = { criteria: "Criterion", mandatory_rules: "Mandatory rule", anchors: "Rating",
  level_plans: "Level plan", expectations: "Expectation", questions: "Question", assumptions: "Review note", unsupported_requirements: "Review note" };
const LEVEL_NAMES = new Set(["intern", "junior", "senior", "lead", "manager"]);
const capital = (value: string) => value[0].toUpperCase() + value.slice(1);

/** "criteria.3.name" → "Criterion 4 name"; "criteria.senior" → "Senior criteria". */
function placeLabel(path: (string | number)[] = []) {
  const words: string[] = [];
  path.forEach((part, index) => {
    if (typeof part === "number") return;
    const next = path[index + 1];
    if (typeof next === "number" && COLLECTIONS[part]) words.push(`${COLLECTIONS[part]} ${next + 1}`);
    else if (LEVEL_NAMES.has(part)) words.unshift(capital(part));
    else words.push(part === "unknown_field" ? "a field" : part.replaceAll("_", " "));
  });
  return capital(words.join(" ") || "The reply");
}

/** A plain sentence for staff: which rule the AI reply broke and where. */
export function validationReason(finding: ValidationFinding) {
  const path = finding.path ?? [];
  const criterion = typeof path[1] === "number" ? `Criterion ${path[1] + 1}` : "A criterion";
  const level = path.find(part => typeof part === "string" && LEVEL_NAMES.has(part)) as string | undefined;
  switch (finding.type) {
    case "weights_not_100": return `${level ? `${capital(level)} criteria` : "Criteria"} weights don't total exactly 100.`;
    case "duplicate_name": return path[0] === "mandatory_rules" ? "Two mandatory rules share a name." : `${criterion} has the same name as another criterion in its level.`;
    case "missing_anchor": return `${criterion} is missing its description or one of its 0–4 rating descriptions.`;
    case "duplicate_anchor": return `${criterion} describes the same rating twice.`;
    case "invalid_review_note": return "A review note is empty or longer than 2000 characters.";
    case "level_mismatch": return "The reply didn't include one scorecard for every level.";
    case "json_invalid": return "The reply wasn't valid JSON.";
    case "missing": return `${placeLabel(path)} is missing.`;
    case "extra_forbidden": return `${placeLabel(path)} isn't an allowed field.`;
    case "string_too_long": case "too_long": return `${placeLabel(path)} is too long.`;
    case "string_too_short": case "too_short": return `${placeLabel(path)} is empty or too short.`;
    default: return `${placeLabel(path)}: ${finding.type.replaceAll("_", " ")}.`;
  }
}
