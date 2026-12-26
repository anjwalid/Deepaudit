import { useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import type { AxiosError } from "axios";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import BrandMark from "@/components/layout/BrandMark";
import { removeLogo, updateBranding, uploadLogo, type Branding } from "@/shared/api/administration";
import { defaultBranding, defaultLogo, useBranding } from "@/shared/context/BrandingContext";

export function BrandingSettings() {
  const { t } = useTranslation();
  const { branding, setBranding } = useBranding();
  const [name, setName] = useState(branding.name);
  const [showName, setShowName] = useState(branding.show_name);
  const [busy, setBusy] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const preview = { ...branding, name: name.trim() || defaultBranding.name, show_name: showName };

  async function run(request: () => Promise<Branding>, message: string) {
    if (busy) return;
    setBusy(true);
    try {
      setBranding(await request());
      toast.success(t(message));
    } catch (error) {
      const detail = (error as AxiosError<{ detail?: string }>).response?.data?.detail;
      toast.error(typeof detail === "string" ? detail : t("system:brandingFailed"));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(() => updateBranding({ name: name.trim(), show_name: showName }), "system:brandingSaved");
  }

  return <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_24rem]">
    <section className="cyber-card">
      <h2 className="border-b border-border px-4 py-2.5 text-base">{t("system:branding")}</h2>
      <div className="grid gap-5 p-4">
        <div className="grid gap-2">
          <Label htmlFor="brand-logo">{t("system:logo")}</Label>
          <div className="flex flex-wrap items-center gap-4">
            <span className="grid h-20 w-40 place-items-center border border-border bg-white p-2">
              <img src={branding.logo ?? defaultLogo} alt={t("system:currentLogo")} className="max-h-16 max-w-36 object-contain" />
            </span>
            <div className="flex flex-wrap gap-2">
              <input ref={picker} id="brand-logo" type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" onChange={event => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) void run(() => uploadLogo(file), "system:logoSaved");
              }} />
              <Button type="button" variant="outline" disabled={busy} onClick={() => picker.current?.click()}>{t("system:changeLogo")}</Button>
              {branding.logo && <Button type="button" variant="ghost" disabled={busy} onClick={() => void run(removeLogo, "system:logoRemoved")}>{t("system:removeLogo")}</Button>}
            </div>
          </div>
          <p className="text-sm text-muted-foreground">{t("system:logoHelp")}</p>
        </div>
        <form onSubmit={submit} className="grid gap-5 border-t border-border pt-5">
          <div className="grid max-w-sm gap-2">
            <Label htmlFor="brand-name">{t("system:appName")}</Label>
            <Input id="brand-name" value={name} maxLength={40} required onChange={event => setName(event.target.value)} />
          </div>
          <div className="flex items-center gap-3">
            <Switch id="brand-show-name" checked={showName} onCheckedChange={setShowName} />
            <Label htmlFor="brand-show-name" className="font-normal">{t("system:showName")}</Label>
          </div>
          <Button type="submit" className="justify-self-start" disabled={busy || !name.trim()}>{t("common:saveChanges")}</Button>
        </form>
      </div>
    </section>

    <section aria-label={t("system:preview")} className="cyber-card">
      <h2 className="border-b border-border px-4 py-2.5 text-base">{t("system:preview")}</h2>
      <div className="grid gap-4 p-4 text-sm">
        <figure className="grid gap-1.5">
          <div className="flex h-12 items-center gap-2.5 bg-[#bf3a1c] px-3 text-white"><BrandMark branding={preview} /></div>
          <figcaption className="text-muted-foreground">{t("system:previewMenu")}</figcaption>
        </figure>
        <figure className="grid gap-1.5">
          <div className="flex items-center gap-2 border border-border bg-muted px-3 py-2">
            <img src={preview.logo ?? defaultLogo} alt="" className="size-4 object-contain" />
            <span className="truncate">{t("common:dashboard")} - {preview.name}</span>
          </div>
          <figcaption className="text-muted-foreground">{t("system:previewTab")}</figcaption>
        </figure>
        <figure className="grid gap-1.5">
          <div className="border border-border bg-white p-4 text-[#1f2429]">
            <div className="flex items-center justify-between gap-3 border-b border-[#d5dade] pb-2 text-xs">
              <img src={preview.logo ?? defaultLogo} alt="" className="h-6 max-w-28 object-contain" /><span className="truncate">{preview.name}</span>
            </div>
            <p className="pt-3 font-semibold">{t("system:previewReportTitle")}</p>
          </div>
          <figcaption className="text-muted-foreground">{t("system:previewReport")}</figcaption>
        </figure>
      </div>
    </section>
  </div>;
}
