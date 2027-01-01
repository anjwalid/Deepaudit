import { useTranslation } from "react-i18next";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import type { ModelTest } from "@/shared/api/aiModel";

const details = [
  ["model_used", "usedModel"], ["base_url_used", "usedAddress"], ["elapsed_time_ms", "elapsed"],
  ["status_code", "httpStatus"], ["api_response", "providerAnswer"], ["error_message", "fullError"],
] as const;

export function TestResult({ result }: { result: ModelTest }) {
  const { t } = useTranslation("aiModel");
  const Icon = result.success ? CheckCircle2 : AlertCircle;
  const known = details.filter(([key]) => result.debug?.[key] != null);
  return <div role={result.success ? "status" : "alert"} className={`border p-3 text-sm ${result.success ? "border-emerald-600/40 bg-emerald-500/10" : "border-destructive/40 bg-destructive/10"}`}>
    <p className="flex items-start gap-2"><Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />{result.message}</p>
    {known.length > 0 && <details className="mt-2">
      <summary className="cursor-pointer text-muted-foreground">{t("testDetails")}</summary>
      <dl className="mt-2 grid gap-x-4 gap-y-1 sm:grid-cols-[max-content_minmax(0,1fr)]">
        {known.map(([key, label]) => <div key={key} className="contents">
          <dt className="text-muted-foreground">{t(label)}</dt>
          <dd className="break-words">{String(result.debug?.[key])}{key === "elapsed_time_ms" ? " ms" : ""}</dd>
        </div>)}
      </dl>
    </details>}
  </div>;
}
