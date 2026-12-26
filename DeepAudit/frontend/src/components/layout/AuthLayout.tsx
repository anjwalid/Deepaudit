import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { LanguageToggle } from "@/components/ui/language-toggle";
import { version } from "../../../package.json";

export default function AuthLayout({ title, children }: { title: string; children: ReactNode }) {
  const { t: translate } = useTranslation();
  return <div className="flex min-h-dvh flex-col bg-background">
    <header className="flex h-12 items-center gap-2.5 bg-[#bf3a1c] px-4 text-white">
      <span className="grid size-8 place-items-center bg-white"><img src="/logo_deepaudit.png" alt="" className="size-6 object-contain" /></span>
      <span className="mr-auto text-lg font-semibold">DeepAudit</span>
      <LanguageToggle compact />
    </header>
    <main className="flex flex-1 items-start justify-center px-4 pt-[12vh]">
      <div className="w-full max-w-sm border border-border border-t-4 border-t-[#f8b818] bg-card p-6">
        <h1 className="mb-5 text-xl font-semibold">{title}</h1>
        {children}
      </div>
    </main>
    <footer className="p-4 text-center text-xs text-muted-foreground">{translate("common:uiVersion")} {version}</footer>
  </div>;
}
