import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router-dom";
import { CalendarDays } from "lucide-react";
import { PLANNING_CHANGED } from "@/components/planning/shared";
import { getPlanningBadge } from "@/shared/api/schedules";

const SEEN = "deepaudit_planning_seen";

function seenAt() {
  try { return localStorage.getItem(SEEN) ?? ""; } catch { return ""; }
}

/** Accès rapide au calendrier : combien d'audits aujourd'hui, et un point rouge en cas de problème. */
export default function PlanningLink() {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const [badge, setBadge] = useState<{ today: number; problem_at: string | null }>({ today: 0, problem_at: null });

  useEffect(() => {
    let active = true;
    const load = () => { if (!document.hidden) void getPlanningBadge().then(value => { if (active) setBadge(value); }).catch(() => undefined); };
    load();
    const timer = setInterval(load, 60_000);
    window.addEventListener(PLANNING_CHANGED, load);
    return () => { active = false; clearInterval(timer); window.removeEventListener(PLANNING_CHANGED, load); };
  }, []);

  const problem = pathname !== "/planning" && !!badge.problem_at && new Date(badge.problem_at) > new Date(seenAt() || 0);
  const label = [t("common:planning"), badge.today ? t("planning:todayCount", { value: badge.today }) : "", problem ? t("planning:problem") : ""].filter(Boolean).join(", ");
  return <Link to="/planning" title={label} aria-label={label} className="relative grid size-9 place-items-center text-muted-foreground hover:bg-muted hover:text-foreground">
    <CalendarDays aria-hidden="true" className="size-5" />
    {badge.today > 0 && <span aria-hidden="true" className="absolute right-0 top-0 grid h-4 min-w-4 place-items-center rounded-full bg-primary px-1 text-[11px] font-semibold leading-none text-primary-foreground">{badge.today > 99 ? "99+" : badge.today}</span>}
    {problem && <span aria-hidden="true" data-testid="planning-problem" className="absolute bottom-1 right-1 size-2.5 rounded-full border-2 border-card bg-rose-600" />}
  </Link>;
}
