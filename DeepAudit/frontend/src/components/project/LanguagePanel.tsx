import { useTranslation } from "react-i18next";
import { Panel } from "@/components/layout/Panel";
import { uiLocale } from "@/i18n";
import type { Project } from "@/shared/types";
import { languageReport, projectLanguages } from "@/shared/utils/projectLanguages";

/** Où est passé chaque fichier du projet : par langage, non reconnu, ou laissé de côté. */
export function LanguagePanel({ project }: { project: Project }) {
  const { t: translate } = useTranslation();
  const report = languageReport(project);
  const count = (value: number) => value.toLocaleString(uiLocale());
  if (!report) return <Panel title={translate("projects:languages")}>
    <p className="px-4 py-3 text-sm text-muted-foreground">{projectLanguages(project).join(", ") || translate("projects:languagesPending")}</p>
  </Panel>;
  const code = report.languages.filter(item => item.type === "programming" || item.type === "markup");
  const other = report.languages.filter(item => !code.includes(item));
  const rows = (items: typeof code) => items.map(({ name, files }) => <div key={name} className="flex justify-between gap-4 px-4 py-1.5">
    <dt>{name}</dt><dd className="tabular-nums">{count(files)}</dd>
  </div>);
  const aside = ([["projects:binaryFiles", report.binary], ["projects:emptyFiles", report.empty], ["projects:ignoredFiles", report.ignored]] as const).filter(([, value]) => value > 0);
  return <Panel title={translate("projects:languages")} note={translate("projects:filesRead", { total: count(report.total) })}>
    {project.languages_manual && <p className="border-b border-border px-4 py-2 text-sm">{translate("projects:chosenByHand", { names: projectLanguages(project).join(", ") || "—" })}</p>}
    <dl className="divide-y divide-border text-sm">{rows(code)}</dl>
    {other.length > 0 && <details className="border-t border-border text-sm">
      <summary className="cursor-pointer px-4 py-2 text-muted-foreground hover:text-foreground">{translate("projects:dataAndDocs", { total: count(other.reduce((sum, item) => sum + item.files, 0)) })}</summary>
      <dl className="divide-y divide-border border-t border-border">{rows(other)}</dl>
    </details>}
    {report.unrecognized_count > 0 && <details className="border-t border-border text-sm">
      <summary className="cursor-pointer px-4 py-2 font-semibold">{translate("projects:unrecognizedFiles", { total: count(report.unrecognized_count) })}</summary>
      <ul className="max-h-60 overflow-y-auto border-t border-border px-4 py-2 font-mono text-xs leading-6">
        {report.unrecognized.map(path => <li key={path} className="break-all">{path}</li>)}
        {report.unrecognized_count > report.unrecognized.length && <li className="font-sans text-muted-foreground">{translate("projects:moreFiles", { total: count(report.unrecognized_count - report.unrecognized.length) })}</li>}
      </ul>
    </details>}
    {aside.length > 0 && <p className="border-t border-border px-4 py-2 text-xs text-muted-foreground">
      {aside.map(([key, value]) => translate(key, { total: count(value) })).join(", ")}
    </p>}
  </Panel>;
}
