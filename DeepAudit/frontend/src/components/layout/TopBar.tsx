import { useTranslation } from "react-i18next";
import { Link, matchPath, useLocation } from "react-router-dom";
import { Menu, UserCircle } from "lucide-react";
import { routeMetadata } from "@/app/navigation";
import { LanguageToggle } from "@/components/ui/language-toggle";
import { ThemeToggleCompact } from "@/components/ui/theme-toggle";
import { useBranding } from "@/shared/context/BrandingContext";
import PlanningLink from "./PlanningLink";
import { useAuth } from "@/shared/context/AuthContext";

export default function TopBar({ onMenu }: { onMenu: () => void }) {
  const { t: translate } = useTranslation();
  const { user } = useAuth();
  const { branding } = useBranding();
  const { pathname } = useLocation();
  const route = routeMetadata.find(item => matchPath(item.path, pathname));
  // L'atelier d'audit affiche déjà le nom de la tâche comme titre principal.
  const Title = /^\/agent-audit\/./.test(pathname) ? "p" : "h1";

  return <header className="sticky top-0 z-30 flex h-12 items-center gap-2 border-b border-border bg-card px-3 md:px-4">
    <button type="button" onClick={onMenu} aria-label={translate("common:openMenu")} className="grid size-9 place-items-center text-muted-foreground hover:text-foreground md:hidden">
      <Menu aria-hidden="true" className="size-5" />
    </button>
    <Title className="mr-auto min-w-0 truncate text-lg font-semibold">{route ? translate(route.titleKey) : branding.name}</Title>
    <LanguageToggle compact />
    <PlanningLink />
    <ThemeToggleCompact />
    <Link to="/account" title={translate("common:account")} aria-label={translate("common:account")}
      className="flex h-9 items-center gap-2 px-2 text-sm hover:bg-muted">
      <UserCircle aria-hidden="true" className="size-5 text-muted-foreground" />
      <span className="hidden max-w-48 truncate lg:inline">{user?.full_name || user?.email || translate("common:account")}</span>
    </Link>
  </header>;
}
