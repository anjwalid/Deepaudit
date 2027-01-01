import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { LanguageToggle } from "@/components/ui/language-toggle";
import { useBranding } from "@/shared/context/BrandingContext";
import { LoginBrand } from "./BrandMark";
import { version } from "../../../package.json";

export default function AuthLayout({ title, children }: { title: string; children: ReactNode }) {
  const { t: translate } = useTranslation();
  const { branding } = useBranding();
  return <div className="flex min-h-dvh flex-col bg-background">
    <header className="flex h-12 items-center gap-2.5 bg-[#bf3a1c] px-4 text-white">
      <span className="ml-auto" />
      <span className="[&_button:hover]:bg-white/15 [&_button:hover]:text-white [&_button]:text-white"><LanguageToggle compact /></span>
    </header>
    <main className="flex flex-1 items-start justify-center px-4 pt-[12vh]">
      <div className="w-full max-w-sm border border-border border-t-4 border-t-[#f8b818] bg-card p-6">
        <div className="mb-6"><LoginBrand branding={branding} /></div>
        <h1 className="mb-5 text-xl font-semibold">{title}</h1>
        {children}
      </div>
    </main>
    <footer className="p-4 text-center text-xs text-muted-foreground">{translate("common:uiVersion")} {version}</footer>
  </div>;
}
