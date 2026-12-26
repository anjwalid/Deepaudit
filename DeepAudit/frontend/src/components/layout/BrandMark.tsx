import { defaultLogo } from "@/shared/context/BrandingContext";
import type { Branding } from "@/shared/api/administration";
import { cn } from "@/shared/utils/utils";

export default function BrandMark({ branding, compact = false }: { branding: Branding; compact?: boolean }) {
  const showName = branding.show_name || !branding.logo;
  return <>
    <span className={cn("grid h-8 min-w-8 shrink-0 place-items-center bg-white p-1", compact && "md:w-8")}>
      <img src={branding.logo ?? defaultLogo} alt="" className={cn("h-6 w-auto object-contain", showName ? "max-w-24" : "max-w-44", compact && "md:max-w-6")} />
    </span>
    <span className={cn("min-w-0 truncate text-lg font-semibold", compact && "md:hidden", !showName && "sr-only")}>{branding.name}</span>
  </>;
}
