import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { severityClass } from "./severity";

export interface IssueExplanation { what?: string; why?: string; how?: string; learn_more?: string }

const labels: Record<string, string> = { critical: "common:critical", high: "common:high", medium: "common:medium", low: "common:low" };

export function SeverityLabel({ value = "low" }: { value?: string }) {
  const { t } = useTranslation();
  return <span className={`sev-count mt-0.5 w-20 shrink-0 text-center text-xs ${severityClass(value)}`}>{t(labels[value] ?? "common:low")}</span>;
}

/** Un problème : gravité, titre et emplacement d'abord ; code, correctif et explication à la demande. */
export function IssueItem({ severity, title, location, type, description, code, suggestion, explanation, status }: {
  severity?: string; title: string; location: string; type?: string; description?: string | null; code?: string | null;
  suggestion?: string | null; explanation?: string | IssueExplanation | null; status?: ReactNode;
}) {
  const { t } = useTranslation();
  const parts = explanation && typeof explanation !== "string" ? ([
    ["audit:issue", explanation.what], ["audit:cause", explanation.why], ["audit:solution", explanation.how],
  ] as const).filter(([, text]) => text) : [];
  return <article className="px-4 py-3">
    <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
      <SeverityLabel value={severity} />
      <div className="min-w-0 flex-[1_1_16rem]">
        <h4 className="text-sm font-semibold">{title}</h4>
        <p className="break-all text-xs text-muted-foreground">{location}{type && <span className="ml-3">{type}</span>}</p>
      </div>
      {status}
    </div>
    <div className="mt-2 max-w-[90ch] space-y-3 text-sm sm:pl-24">
      {description && <p>{description}</p>}
      {(code || suggestion || explanation) && <details>
        <summary className="w-fit cursor-pointer font-semibold underline-offset-2 hover:underline">{t("audit:showIssue")}</summary>
        <div className="mt-2 space-y-3">
          {code && <pre className="overflow-x-auto border border-l-[3px] border-border border-l-[#c8401f] bg-muted px-3 py-2 text-xs leading-6"><code>{code}</code></pre>}
          {suggestion && <div><h5 className="text-sm font-semibold">{t("common:remediation")}</h5><p>{suggestion}</p></div>}
          {explanation && <div><h5 className="text-sm font-semibold">{t("audit:aiExplanation")}</h5>
            {typeof explanation === "string" ? <p>{explanation}</p> : <>
              <dl className="space-y-1">{parts.map(([label, text]) => <div key={label}><dt className="inline text-muted-foreground">{t(label)}</dt> <dd className="inline">{text}</dd></div>)}</dl>
              {explanation.learn_more && <a href={explanation.learn_more} target="_blank" rel="noopener noreferrer" className="break-all underline underline-offset-2">{explanation.learn_more}</a>}
            </>}
          </div>}
        </div>
      </details>}
    </div>
  </article>;
}
