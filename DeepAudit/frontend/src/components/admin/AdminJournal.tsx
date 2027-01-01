import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { uiLocale } from "@/i18n";
import { getAdminEvents, type AdminEvent } from "@/shared/api/administration";

const pageSize = 25;

export function AdminJournal() {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<{ items: AdminEvent[]; total: number } | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setFailed(false);
    getAdminEvents({ skip: (page - 1) * pageSize, limit: pageSize })
      .then(data => { if (active) setResult(data); }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [page, attempt]);

  if (failed) return <div role="alert" className="cyber-card flex items-center justify-center gap-3 p-6">
    {t("auth:journalLoadFailed")}<Button variant="outline" onClick={() => setAttempt(value => value + 1)}>{t("common:retry")}</Button>
  </div>;
  if (!result?.items.length) return <p role="status" className="cyber-card p-8 text-center text-muted-foreground">
    {t(result ? "auth:journalEmpty" : "common:loading")}
  </p>;

  const totalPages = Math.ceil(result.total / pageSize);
  const fields = (detail: string) => detail.split(", ").map(field => t(`auth:field_${field}`, { defaultValue: field })).join(", ");
  return <section className="cyber-card">
    <div className="overflow-x-auto"><table className="cyber-table">
      <thead><tr>{["auth:journalDate", "auth:journalActor", "auth:journalAction", "auth:journalTarget", "auth:journalDetail"].map(key => <th key={key} scope="col">{t(key)}</th>)}</tr></thead>
      <tbody>{result.items.map(item => <tr key={item.id}>
        <td className="whitespace-nowrap tabular-nums text-muted-foreground">{new Date(item.created_at).toLocaleString(uiLocale(), { dateStyle: "short", timeStyle: "medium" })}</td>
        <td className="break-words">{item.actor}</td>
        <td className="font-semibold">{t(`auth:event_${item.action.replace(".", "_")}`, { defaultValue: item.action })}</td>
        <td className="break-words">{item.target ?? "—"}</td>
        <td className="text-muted-foreground">{item.detail && item.action === "user.update" ? fields(item.detail) : item.action === "user.create" && item.detail ? t(item.detail === "admin" ? "auth:administrator" : "auth:member") : item.detail && /^(model|load)\./.test(item.action) ? item.detail : "—"}</td>
      </tr>)}</tbody>
    </table></div>
    {totalPages > 1 && <nav aria-label={t("common:uiPagination")} className="flex items-center justify-end gap-3 border-t border-border p-3 text-sm">
      <Button variant="outline" size="sm" disabled={page === 1} onClick={() => setPage(page - 1)}>{t("common:uiPrevious")}</Button>
      {t("projects:pageIndicator", { page, totalPages })}
      <Button variant="outline" size="sm" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>{t("common:uiNext")}</Button>
    </nav>}
  </section>;
}
