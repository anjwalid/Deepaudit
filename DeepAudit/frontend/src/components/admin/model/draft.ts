import type { ModelProvider, ModelSettings, ModelUpdate, SharedModel } from "@/shared/api/aiModel";

/** Ce que l'administrateur est en train de saisir. Une clé ou des en-têtes à `null` n'ont pas été touchés. */
export type Draft = ModelUpdate;
export type NumberField = { [K in keyof ModelSettings]: ModelSettings[K] extends number ? K : never }[keyof ModelSettings];

const address = (url: string) => url.trim().replace(/\/+$/, "");

export function startDraft(model: SharedModel): Draft {
  return { ...model.settings, llmApiKey: null, llmCustomHeaders: null };
}

/** Un autre fournisseur a son adresse, son modèle et sa clé à lui. Revenir au premier rend ce qui était enregistré. */
export function changeProvider(draft: Draft, id: string, model: SharedModel): Draft {
  const saved = id === model.settings.llmProvider;
  return {
    ...draft, llmProvider: id, llmApiKey: null, llmCustomHeaders: null,
    llmModel: saved ? model.settings.llmModel : "", llmBaseUrl: saved ? model.settings.llmBaseUrl : "",
    llmVerifyTls: saved ? model.settings.llmVerifyTls : true, llmReasoningEffort: saved ? model.settings.llmReasoningEffort : "",
  };
}

/** La clé enregistrée n'est réutilisée que pour le même service : le serveur applique la même règle. */
export function samePlace(draft: Draft, model: SharedModel) {
  return draft.llmProvider === model.settings.llmProvider && address(draft.llmBaseUrl) === address(model.settings.llmBaseUrl);
}

export function headersValid(value: string | null) {
  if (!value?.trim()) return true;
  try {
    const headers: unknown = JSON.parse(value);
    return headers !== null && typeof headers === "object" && !Array.isArray(headers)
      && Object.values(headers).every(header => typeof header === "string");
  } catch {
    return false;
  }
}

export type Problem = "addressMissing" | "keyMissing" | "keyAgain" | "headersInvalid" | "topPInvalid";

/** La première chose à corriger avant de pouvoir tester, ou `null`. */
export function problemWith(draft: Draft, model: SharedModel, provider?: ModelProvider): Problem | null {
  const here = samePlace(draft, model);
  if (provider?.requiresBaseUrl && !draft.llmBaseUrl.trim()) return "addressMissing";
  if (!here && ((model.has_key && draft.llmApiKey === null) || (model.has_headers && draft.llmCustomHeaders === null))
    && draft.llmProvider === model.settings.llmProvider) return "keyAgain";
  if (provider?.requiresApiKey && !draft.llmApiKey?.trim() && !(here && (model.has_key || model.server_key))) return "keyMissing";
  if (!headersValid(draft.llmCustomHeaders)) return "headersInvalid";
  if (draft.llmTopP !== null && !(draft.llmTopP >= 0 && draft.llmTopP <= 1)) return "topPInvalid";
  return null;
}
