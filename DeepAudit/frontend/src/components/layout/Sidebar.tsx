import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router-dom";
import {
  Bot, CalendarDays, FolderGit2, LayoutDashboard, ListTodo, MessageSquare, PanelLeftClose, PanelLeftOpen,
  Settings, Shield, Trash2, Users, Zap, type LucideIcon,
} from "lucide-react";
import { routeMetadata } from "@/app/navigation";
import { useBranding } from "@/shared/context/BrandingContext";
import { useAuth } from "@/shared/context/AuthContext";
import { cn } from "@/shared/utils/utils";
import BrandMark, { alignClass } from "./BrandMark";
import { version } from "../../../package.json";

const icons: Record<string, LucideIcon> = {
  "/": Bot,
  "/dashboard": LayoutDashboard,
  "/projects": FolderGit2,
  "/instant-analysis": Zap,
  "/audit-tasks": ListTodo,
  "/planning": CalendarDays,
  "/audit-rules": Shield,
  "/prompts": MessageSquare,
  "/settings": Settings,
  "/admin": Users,
  "/recycle-bin": Trash2,
};

export const navigationGroups = [
  { titleKey: "common:navMonitoring", paths: ["/dashboard"] },
  { titleKey: "common:navAudits", paths: ["/", "/audit-tasks", "/planning", "/instant-analysis"] },
  { titleKey: "common:navCode", paths: ["/projects", "/recycle-bin"] },
  { titleKey: "common:navPolicies", paths: ["/audit-rules", "/prompts"] },
  { titleKey: "common:navAdministration", paths: ["/settings", "/admin"] },
];

interface SidebarProps {
  collapsed: boolean;
  setCollapsed: (collapsed: boolean) => void;
  mobileOpen?: boolean;
  onNavigate?: () => void;
}

export default function Sidebar({ collapsed, setCollapsed, mobileOpen = false, onNavigate }: SidebarProps) {
  const { t: translate } = useTranslation();
  const { isAdmin } = useAuth();
  const { branding } = useBranding();
  const { pathname } = useLocation();
  const ToggleIcon = collapsed ? PanelLeftOpen : PanelLeftClose;
  const toggleLabel = translate(collapsed ? "common:expandMenu" : "common:collapseMenu");

  return <>
    {mobileOpen && <div aria-hidden="true" className="fixed inset-0 z-40 bg-black/45 md:hidden" onClick={onNavigate} />}
    <aside className={cn(
      "fixed inset-y-0 left-0 z-50 flex w-60 flex-col bg-[var(--nav)] text-[var(--nav-text)] motion-safe:transition-[transform,width] motion-safe:duration-150",
      collapsed && "md:w-14",
      mobileOpen ? "visible translate-x-0" : "max-md:invisible max-md:-translate-x-full",
    )}>
      <Link to="/dashboard" onClick={onNavigate} aria-label={branding.name}
        className={cn("flex h-12 shrink-0 items-center gap-2.5 bg-[#bf3a1c] px-3 text-white", alignClass[branding.menu_align], collapsed && "md:justify-center md:px-0")}>
        <BrandMark branding={branding} compact={collapsed} />
      </Link>

      <nav aria-label={translate("common:mainNavigation")} className="custom-scrollbar min-h-0 flex-1 overflow-y-auto overflow-x-hidden py-2">
        {navigationGroups.map(({ titleKey, paths }) => {
          const items = paths.flatMap(path => routeMetadata.filter(route => route.path === path && route.visible && (!route.adminOnly || isAdmin)));
          if (!items.length) return null;
          return <div key={titleKey} className="mb-1 border-b border-[var(--nav-line)] pb-1 last:border-0">
            <p className={cn("px-4 pb-1 pt-2 text-xs text-[#98a2aa]", collapsed && "md:sr-only")}>{translate(titleKey)}</p>
            {items.map(route => {
              const Icon = icons[route.path] ?? LayoutDashboard;
              const active = pathname === route.path || (route.path === "/projects" && pathname.startsWith("/projects/"))
                || (route.path === "/audit-tasks" && /^\/(tasks|agent-audit)\/./.test(pathname));
              return <Link key={route.path} to={route.path} onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                aria-label={collapsed ? translate(route.titleKey) : undefined}
                title={collapsed ? translate(route.titleKey) : undefined}
                className={cn(
                  "flex h-9 items-center gap-3 border-l-4 border-transparent pl-3 pr-4 text-sm hover:bg-[var(--nav-raised)] hover:text-white",
                  "focus-visible:!shadow-none focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-[#f8b818]",
                  active && "border-[#f8b818] bg-[var(--nav-raised)] font-semibold text-white",
                )}>
                <Icon aria-hidden="true" className="size-4 shrink-0" />
                <span className={cn("truncate", collapsed && "md:hidden")}>{translate(route.titleKey)}</span>
              </Link>;
            })}
          </div>;
        })}
      </nav>

      <div className={cn("flex h-10 shrink-0 items-center justify-between border-t border-[var(--nav-line)] px-4 text-xs text-[#98a2aa]", collapsed && "md:justify-center md:px-0")}>
        <a href="https://github.com/lintsinghua/DeepAudit" target="_blank" rel="noopener noreferrer" className={cn("hover:text-white", collapsed && "md:hidden")}>
          {translate("common:uiVersion")} {version}
        </a>
        <button type="button" onClick={() => setCollapsed(!collapsed)} aria-label={toggleLabel} title={toggleLabel}
          className="hidden size-8 place-items-center hover:text-white md:grid">
          <ToggleIcon aria-hidden="true" className="size-4" />
        </button>
      </div>
    </aside>
  </>;
}
