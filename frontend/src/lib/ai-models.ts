import { adminRequest as request } from "@/lib/admin-api";

export type ModelOptions = { temperature: number; max_tokens: number };

/** Tools → Models. models is null when the AI endpoint's list can't be read; chosen null follows the server setting.
 * options holds each model's saved settings (missing values use defaults, the server's LLM_TEMPERATURE / LLM_MAX_TOKENS). */
export type ModelsView = {
  configured: boolean; models: string[] | null; chosen: string | null; default: string; default_model: string | null;
  in_use: string | null; chosen_missing: boolean; options: Record<string, Partial<ModelOptions>>; defaults: ModelOptions;
  can_change: boolean; changed_by: string | null; changed_at: string | null;
};

export const modelsApi = {
  view: (fresh = false) => request<ModelsView>(`/staff/ai-models${fresh ? "?fresh=true" : ""}`),
  choose: (model: string | null) => request<ModelsView>("/staff/ai-models", "PUT", { model }),
  /** Both null goes back to the server defaults. */
  tune: (model: string, body: { temperature: number | null; max_tokens: number | null }) =>
    request<ModelsView>("/staff/ai-models/options", "PUT", { model, ...body }),
};
