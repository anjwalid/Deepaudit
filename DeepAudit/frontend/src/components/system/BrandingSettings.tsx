import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { AxiosError } from "axios";
import { AlignCenter, AlignLeft, AlignRight, X } from "lucide-react";
import { toast } from "sonner";
import { Panel } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import BrandMark, { LoginBrand, alignClass } from "@/components/layout/BrandMark";
import {
  getBranding, removeBrandImage, updateBranding, uploadBrandImage, type Branding, type BrandLayout, type LogoAlign, type LogoSize,
} from "@/shared/api/administration";
import { defaultBranding, defaultLayout, defaultLogo, useBranding } from "@/shared/context/BrandingContext";
import { isSvg, svgToPng } from "@/shared/utils/svg";
import { cn } from "@/shared/utils/utils";

type Kind = "logo" | "icon";
/** Image choisie mais pas encore enregistrée. `file` absent : retour à l'image d'origine. */
type Draft = { file?: Blob; url: string | null };

const limits: Record<Kind, [number, number]> = { logo: [960, 480], icon: [256, 256] };
const aligns: [LogoAlign, typeof AlignLeft][] = [["left", AlignLeft], ["center", AlignCenter], ["right", AlignRight]];
const reportWidth: Record<LogoSize, string> = { small: "w-14", medium: "w-[4.5rem]", large: "w-24" };

function readUrl(file: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

function Choices<T extends string>({ label, value, options, onChange }: {
  label: string; value: T; options: { value: T; label: string; icon?: typeof AlignLeft }[]; onChange: (value: T) => void;
}) {
  return <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-b border-border px-4 py-2.5 last:border-b-0">
    <span className="text-sm">{label}</span>
    <div role="radiogroup" aria-label={label} className="flex border border-input">
      {options.map(option => <button key={option.value} type="button" role="radio" aria-checked={value === option.value} onClick={() => onChange(option.value)}
        className={cn("flex h-9 items-center gap-1.5 border-r border-input px-3 text-sm last:border-r-0", value === option.value ? "bg-primary text-primary-foreground" : "bg-card hover:bg-muted")}>
        {option.icon && <option.icon aria-hidden="true" className="size-4" />}{option.label}</button>)}
    </div>
  </div>;
}

function Figure({ caption, children }: { caption: string; children: ReactNode }) {
  return <figure className="grid gap-1.5">{children}<figcaption className="text-muted-foreground">{caption}</figcaption></figure>;
}

/** Repart toujours des réglages du serveur : une copie ancienne du navigateur pourrait écraser ceux d'un autre administrateur. */
export function BrandingSettings() {
  const { t } = useTranslation();
  const { setBranding } = useBranding();
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const load = () => {
    setState("loading");
    void getBranding().then(value => { setBranding(value); setState("ready"); }).catch(() => setState("failed"));
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(load, []);
  if (state === "ready") return <BrandingForm />;
  return <p role={state === "failed" ? "alert" : "status"} className="border border-border bg-card px-4 py-10 text-center text-sm">
    {t(state === "failed" ? "system:brandingLoadFailed" : "common:loading")}
    {state === "failed" && <Button type="button" variant="outline" size="sm" className="ml-3" onClick={load}>{t("system:tryAgain")}</Button>}
  </p>;
}

function BrandingForm() {
  const { t } = useTranslation();
  const { branding, setBranding } = useBranding();
  const [name, setName] = useState(branding.name);
  const [tabName, setTabName] = useState(branding.tab_name ?? "");
  const [showName, setShowName] = useState(branding.show_name);
  const [layout, setLayout] = useState<BrandLayout>(() => Object.fromEntries(
    Object.keys(defaultLayout).map(key => [key, branding[key as keyof BrandLayout]])) as unknown as BrandLayout);
  const [drafts, setDrafts] = useState<Partial<Record<Kind, Draft>>>({});
  const [busy, setBusy] = useState(false);
  const pickers = { logo: useRef<HTMLInputElement>(null), icon: useRef<HTMLInputElement>(null) };
  const preview: Branding = {
    ...branding, ...layout, name: name.trim() || defaultBranding.name, tab_name: tabName.trim() || null, show_name: showName,
    logo: drafts.logo ? drafts.logo.url : branding.logo, icon: drafts.icon ? drafts.icon.url : branding.icon,
  };
  const tabIcon = preview.icon ?? preview.logo ?? defaultLogo;
  const changed = JSON.stringify(preview) !== JSON.stringify({ ...branding, tab_name: branding.tab_name || null });
  const set = (values: Partial<BrandLayout>) => setLayout(current => ({ ...current, ...values }));

  async function choose(kind: Kind, file: File) {
    try {
      const image = isSvg(file) ? await svgToPng(file, ...limits[kind]) : file;
      setDrafts(current => ({ ...current, [kind]: undefined }));
      const url = await readUrl(image);
      setDrafts(current => ({ ...current, [kind]: { file: image, url } }));
    } catch {
      toast.error(t("system:imageUnreadable"));
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      for (const kind of ["logo", "icon"] as const) {
        const draft = drafts[kind];
        if (!draft) continue;
        setBranding(draft.file ? await uploadBrandImage(kind, draft.file) : await removeBrandImage(kind));
        setDrafts(current => ({ ...current, [kind]: undefined }));
      }
      setBranding(await updateBranding({ name: name.trim(), tab_name: tabName.trim() || null, show_name: showName, ...layout }));
      toast.success(t("system:brandingSaved"));
    } catch (error) {
      const detail = (error as AxiosError<{ detail?: string }>).response?.data?.detail;
      toast.error(typeof detail === "string" ? detail : t("system:brandingFailed"));
    } finally {
      setBusy(false);
    }
  }

  const picker = (kind: Kind, source: string, box: string) => <div className="grid gap-2">
    <Label htmlFor={`brand-${kind}`}>{t(`system:${kind}`)}</Label>
    <div className="flex flex-wrap items-center gap-4">
      <span className={cn("grid place-items-center border border-border bg-white p-2", box)}>
        <img src={source} alt={t(kind === "logo" ? "system:currentLogo" : "system:currentIcon")} className="max-h-full max-w-full object-contain" />
      </span>
      <div className="flex flex-wrap gap-2">
        <input ref={pickers[kind]} id={`brand-${kind}`} type="file" className="sr-only" disabled={busy}
          accept={`.svg,image/svg+xml,image/png,image/jpeg,image/webp${kind === "icon" ? ",.ico,image/x-icon" : ""}`} onChange={event => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) void choose(kind, file);
          }} />
        <Button type="button" variant="outline" disabled={busy} onClick={() => pickers[kind].current?.click()}>{t("system:changeImage")}</Button>
        {preview[kind] && <Button type="button" variant="ghost" disabled={busy} onClick={() => setDrafts(current => ({ ...current, [kind]: branding[kind] ? { url: null } : undefined }))}>
          {t(kind === "logo" ? "system:removeLogo" : "system:removeIcon")}</Button>}
      </div>
    </div>
    <p className="text-sm text-muted-foreground">{t(`system:${kind}Help`)}</p>
  </div>;

  const places = aligns.map(([value, icon]) => ({ value, icon, label: t(`system:align_${value}`) }));
  return <form onSubmit={event => void submit(event)} className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_24rem]">
    <div className="grid min-w-0 gap-4">
      <Panel title={t("system:application")}><div className="grid gap-5 p-4">
        {picker("logo", preview.logo ?? defaultLogo, "h-20 w-40")}
        <div className="grid max-w-sm gap-2">
          <Label htmlFor="brand-name">{t("system:appName")}</Label>
          <Input id="brand-name" value={name} maxLength={40} required onChange={event => setName(event.target.value)} />
        </div>
        <div className="flex items-center gap-3">
          <Switch id="brand-show-name" checked={showName} onCheckedChange={setShowName} />
          <Label htmlFor="brand-show-name" className="font-normal">{t("system:showName")}</Label>
        </div>
      </div></Panel>

      <Panel title={t("system:previewTab")}><div className="grid gap-5 p-4">
        {picker("icon", tabIcon, "size-20")}
        <div className="grid max-w-sm gap-2">
          <Label htmlFor="brand-tab">{t("system:tabName")}</Label>
          <Input id="brand-tab" value={tabName} maxLength={40} placeholder={preview.name} onChange={event => setTabName(event.target.value)} />
        </div>
      </div></Panel>

      <Panel title={t("system:logoDisplay")} tools={<Button type="button" size="sm" variant="ghost" onClick={() => setLayout(defaultLayout)}>{t("system:resetLayout")}</Button>}>
        {(["menu_align", "login_align", "report_align"] as const).map(key =>
          <Choices key={key} label={t(`system:${key}`)} value={layout[key]} options={places} onChange={value => set({ [key]: value })} />)}
        <Choices label={t("system:logoSize")} value={layout.logo_size} onChange={value => set({ logo_size: value })}
          options={(["small", "medium", "large"] as const).map(value => ({ value, label: t(`system:size_${value}`) }))} />
        <Choices label={t("system:logoBackground")} value={layout.logo_white_background ? "white" : "none"} onChange={value => set({ logo_white_background: value === "white" })}
          options={(["white", "none"] as const).map(value => ({ value, label: t(`system:background_${value}`) }))} />
      </Panel>
    </div>

    <section aria-label={t("system:preview")} className="border border-border bg-card lg:sticky lg:top-16">
      <h2 className="border-b border-border px-4 py-2.5 text-base">{t("system:preview")}</h2>
      <div className="grid gap-4 p-4 text-sm">
        <Figure caption={t("system:previewMenu")}>
          <div className={cn("flex h-12 w-60 max-w-full items-center gap-2.5 overflow-hidden bg-[#bf3a1c] px-3 text-white", alignClass[preview.menu_align])}><BrandMark branding={preview} /></div>
        </Figure>
        <Figure caption={t("system:previewTab")}>
          <div className="grid gap-1.5">{["bg-[#f1f3f4] text-[#1f2429]", "bg-[#35363a] text-[#e8eaed]"].map(tone => <div key={tone} className={cn("flex h-9 w-60 max-w-full items-center gap-2 rounded-t-lg px-3 text-xs", tone)}>
            <img src={tabIcon} alt="" className="size-4 shrink-0 object-contain" />
            <span className="min-w-0 flex-1 truncate">{t("common:dashboard")} - {preview.tab_name ?? preview.name}</span><X aria-hidden="true" className="size-3.5 shrink-0" />
          </div>)}</div>
        </Figure>
        <Figure caption={t("system:previewLogin")}>
          <div className="border border-border border-t-4 border-t-[#f8b818] bg-card p-4">
            <LoginBrand branding={preview} />
            <div aria-hidden="true" className="mt-4 grid gap-2"><span className="h-6 border border-input" /><span className="h-6 border border-input" /><span className="h-6 bg-primary" /></div>
          </div>
        </Figure>
        <Figure caption={t("system:previewReport")}>
          <div className="border border-border bg-white p-4 text-[#1f2429]">
            <div className={cn("flex", alignClass[preview.report_align])}>
              <img src={preview.logo ?? defaultLogo} alt="" className={cn("object-contain", reportWidth[preview.logo_size])} /></div>
            <p className="pt-3 font-semibold">{t("system:previewReportTitle")}</p>
          </div>
        </Figure>
        <Button type="submit" disabled={busy || !name.trim() || !changed}>{t("common:saveChanges")}</Button>
        {changed && <p role="status" className="-mt-2 text-center text-muted-foreground">{t("system:notSaved")}</p>}
      </div>
    </section>
  </form>;
}
