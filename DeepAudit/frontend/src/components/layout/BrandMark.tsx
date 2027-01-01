import { defaultLogo } from "@/shared/context/BrandingContext";
import type { Branding, LogoAlign } from "@/shared/api/administration";
import { cn } from "@/shared/utils/utils";

export const alignClass: Record<LogoAlign, string> = { left: "justify-start", center: "justify-center", right: "justify-end" };

// Barre du haut du menu : 48 px de haut.
const menu = { small: ["h-7", "h-5"], medium: ["h-8", "h-6"], large: ["h-11", "h-9"] } as const;
const login = { small: "h-8", medium: "h-12", large: "h-[4.5rem]" } as const;

/** Logo du menu. Replié, le menu montre l'icône de l'onglet si elle existe. */
export default function BrandMark({ branding, compact = false }: { branding: Branding; compact?: boolean }) {
  const showName = branding.show_name || !branding.logo;
  const white = branding.logo_white_background || !branding.logo;
  const [box, image] = menu[branding.logo_size];
  return <>
    <span className={cn("grid min-w-8 shrink-0 place-items-center", box, white && "bg-white p-1", compact && "md:h-8 md:w-8")}>
      <img src={branding.logo ?? defaultLogo} alt="" className={cn("w-auto object-contain", image, showName ? "max-w-24" : "max-w-44", compact && (branding.icon ? "md:hidden" : "md:h-6 md:max-w-6"))} />
      {compact && branding.icon && <img src={branding.icon} alt="" className="hidden size-6 object-contain md:block" />}
    </span>
    <span className={cn("min-w-0 truncate text-lg font-semibold", compact && "md:hidden", !showName && "sr-only")}>{branding.name}</span>
  </>;
}

/** Logo de la page de connexion, en haut de la carte. */
export function LoginBrand({ branding }: { branding: Branding }) {
  const showName = branding.show_name || !branding.logo;
  return <div className={cn("flex items-center gap-3", alignClass[branding.login_align])}>
    <img src={branding.logo ?? defaultLogo} alt={showName ? "" : branding.name}
      className={cn("w-auto max-w-full object-contain", login[branding.logo_size], (branding.logo_white_background || !branding.logo) && "bg-white dark:p-1")} />
    {showName && <span className="min-w-0 truncate text-2xl font-semibold">{branding.name}</span>}
  </div>;
}
