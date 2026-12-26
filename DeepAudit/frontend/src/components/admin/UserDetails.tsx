import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { KeyRound, Pencil, Power, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { uiLocale } from "@/i18n";
import { getUserActivity, type UserActivity } from "@/shared/api/administration";
import type { UserRecord } from "@/shared/types";

export function UserDetails({ target, self, onAction, onClose }: {
  target: UserRecord; self: boolean; onAction: (kind: "edit" | "password" | "toggle" | "delete") => void; onClose: () => void;
}) {
  const { t } = useTranslation();
  const panel = useRef<HTMLElement>(null);
  const [activity, setActivity] = useState<UserActivity | null>(null);
  useEffect(() => {
    let active = true;
    setActivity(null);
    // Sur écran étroit le panneau est sous le tableau.
    panel.current?.scrollIntoView?.({ block: "nearest" });
    getUserActivity(target.id).then(value => { if (active) setActivity(value); }).catch(() => {});
    return () => { active = false; };
  }, [target.id]);

  const date = (value?: string | null) => value ? new Date(value).toLocaleString(uiLocale(), { dateStyle: "medium", timeStyle: "short" }) : null;
  const meter = (value?: { used: number; limit: number | null }) => !value ? "—" : value.limit === null ? `${value.used}` : `${value.used} / ${value.limit}`;
  const Row = ({ label, children }: { label: string; children: ReactNode }) => <div className="flex items-baseline justify-between gap-4 px-4 py-2">
    <dt className="text-muted-foreground">{t(label)}</dt><dd className="min-w-0 break-words text-right">{children}</dd>
  </div>;

  return <aside ref={panel} aria-label={t("auth:accountDetails")} className="cyber-card scroll-mt-14 self-start text-sm">
    <header className="flex items-start gap-2 border-b border-border px-4 py-2.5">
      <h2 className="min-w-0 flex-1 break-words text-base">{target.full_name || target.email}</h2>
      <button type="button" onClick={onClose} aria-label={t("common:uiClose")} className="grid size-6 place-items-center text-muted-foreground hover:text-foreground"><X className="size-4" /></button>
    </header>
    <dl className="divide-y divide-border">
      <Row label="auth:email">{target.email}</Row>
      <Row label="auth:lastLogin">{date(target.last_login_at) ?? t("auth:neverConnected")}</Row>
      <Row label="common:created">{date(target.created_at)}</Row>
      <Row label="common:projects">{activity?.projects ?? "—"}</Row>
      <Row label="auth:totalAudits">{activity?.audits ?? "—"}</Row>
      <Row label="auth:monthlyQuota">{activity && activity.usage.audits.limit === null ? t("auth:unlimited") : meter(activity?.usage.audits)}</Row>
      <Row label="auth:runningAudits">{meter(activity?.usage.concurrent_audits)}</Row>
    </dl>
    <div className="grid gap-2 border-t border-border p-4">
      <Button variant="outline" onClick={() => onAction("edit")}><Pencil />{t("auth:editUser")}</Button>
      <Button variant="outline" onClick={() => onAction("password")}><KeyRound />{t("auth:resetPassword")}</Button>
      <Button variant="outline" disabled={self} onClick={() => onAction("toggle")}><Power />{t(target.is_active ? "auth:disableUser" : "auth:enableUser")}</Button>
      <Button variant="ghost" className="text-destructive" disabled={self} onClick={() => onAction("delete")}><Trash2 />{t("auth:deleteUser")}</Button>
    </div>
  </aside>;
}
