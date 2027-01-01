import { useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertCircle, Eye, EyeOff } from "lucide-react";
import { FormSection, Panel } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import type { ModelProvider, ReasoningEffort, SharedModel } from "@/shared/api/aiModel";
import { changeProvider, headersValid, samePlace, type Draft, type NumberField } from "./draft";

const categories = ["custom", "local", "international", "aggregator", "china"] as const;
const efforts = ["default", "none", "low", "medium", "high", "xhigh", "max"] as const;
const limits: { title: string; fields: [NumberField, number, number, number?][] }[] = [
  { title: "answers", fields: [["llmTemperature", 0, 2, 0.1], ["llmMaxTokens", 1, 1_000_000]] },
  { title: "delays", fields: [
    ["llmTimeout", 1_000, 3_600_000, 1_000], ["llmFirstTokenTimeout", 1, 3_600], ["llmStreamTimeout", 1, 3_600],
    ["toolTimeout", 1, 3_600], ["subAgentTimeout", 1, 86_400], ["agentTimeout", 1, 86_400],
  ] },
];

export function ModelForm({ draft, model, providers, onChange }: {
  draft: Draft; model: SharedModel; providers: ModelProvider[]; onChange: (draft: Draft) => void;
}) {
  const { t } = useTranslation("aiModel");
  const [keyVisible, setKeyVisible] = useState(false);
  const provider = providers.find(item => item.id === draft.llmProvider);
  const here = samePlace(draft, model);
  const set = (values: Partial<Draft>) => onChange({ ...draft, ...values });
  const keyHint = here && model.has_key ? "keySaved" : here && model.server_key ? "keyFromServer" : draft.llmProvider === "baidu" ? "keyPair" : "keyNeeded";
  const badHeaders = !headersValid(draft.llmCustomHeaders);

  return <Panel>
    <FormSection title={t("service")} hint={t("serviceHint")}>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
        <div className="grid min-w-0 gap-2">
          <Label htmlFor="model-provider">{t("provider")}</Label>
          <Select value={draft.llmProvider} onValueChange={id => onChange(changeProvider(draft, id, model))}>
            <SelectTrigger id="model-provider"><SelectValue /></SelectTrigger>
            <SelectContent className="max-h-80">
              {categories.map(category => <SelectGroup key={category}>
                <SelectLabel>{t(`category_${category}`)}</SelectLabel>
                {providers.filter(item => item.category === category).map(item =>
                  <SelectItem key={item.id} value={item.id}>{t(`provider_${item.id}`, { defaultValue: item.name })}</SelectItem>)}
              </SelectGroup>)}
            </SelectContent>
          </Select>
        </div>
        <div className="grid min-w-0 gap-2">
          <Label htmlFor="model-address">{t(provider?.requiresBaseUrl ? "address" : "addressOptional")}</Label>
          <Input id="model-address" value={draft.llmBaseUrl} inputMode="url" autoComplete="off" spellCheck={false}
            placeholder={provider?.defaultBaseUrl || "https://ia.exemple.fr/v1"} onChange={event => set({ llmBaseUrl: event.target.value })} />
          <p className="text-sm text-muted-foreground">{t(model.allow_custom_addresses ? "addressHelp" : "addressRestricted")}</p>
        </div>
        <div className="grid min-w-0 gap-2">
          <Label htmlFor="model-name">{t("model")}</Label>
          <Input id="model-name" value={draft.llmModel} autoComplete="off" spellCheck={false} list="model-names"
            placeholder={t("modelDefault", { model: provider?.defaultModel ?? "" })} onChange={event => set({ llmModel: event.target.value })} />
          <datalist id="model-names">{provider?.models.map(name => <option key={name} value={name} />)}</datalist>
        </div>
        {draft.llmProvider === "openai_compatible" && <div className="grid min-w-0 gap-2">
          <div className="flex items-center gap-2">
            <Checkbox id="model-tls" checked={draft.llmVerifyTls} disabled={model.tls_check_off_by_server} aria-describedby={draft.llmVerifyTls ? undefined : "model-tls-warning"}
              onCheckedChange={value => set({ llmVerifyTls: value === true })} />
            <Label htmlFor="model-tls" className="font-normal">{t("verifyTls")}</Label>
          </div>
          {!draft.llmVerifyTls && <p role="alert" id="model-tls-warning" className="flex items-start gap-2 text-sm text-destructive">
            <AlertCircle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />{t(model.tls_check_off_by_server ? "verifyTlsServerOff" : "verifyTlsWarning")}
          </p>}
        </div>}
      </div>
    </FormSection>

    <FormSection title={t("access")} hint={t("accessHint")}>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
        {provider?.requiresApiKey && <div className="grid min-w-0 gap-2">
          <Label htmlFor="model-key">{t("key")}</Label>
          <div className="flex gap-2">
            <Input id="model-key" type={keyVisible ? "text" : "password"} value={draft.llmApiKey ?? ""} autoComplete="new-password" spellCheck={false}
              placeholder={t(keyHint)} onChange={event => set({ llmApiKey: event.target.value || null })} />
            <Button type="button" variant="outline" size="icon" className="shrink-0" disabled={!draft.llmApiKey}
              aria-label={t(keyVisible ? "hideKey" : "showKey")} onClick={() => setKeyVisible(!keyVisible)}>
              {keyVisible ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
            </Button>
          </div>
        </div>}
        <div className="grid min-w-0 gap-2">
          <Label htmlFor="model-headers">{t("headers")}</Label>
          <Textarea id="model-headers" rows={1} className="min-h-10 font-mono text-sm" value={draft.llmCustomHeaders ?? ""} spellCheck={false}
            aria-invalid={badHeaders} aria-describedby={badHeaders ? "model-headers-error" : undefined}
            placeholder={here && model.has_headers && draft.llmCustomHeaders === null ? t("headersSaved") : '{"X-Equipe": "audit"}'}
            onChange={event => set({ llmCustomHeaders: event.target.value || (model.has_headers ? "" : null) })} />
          {badHeaders && <p role="alert" id="model-headers-error" className="text-sm text-destructive">{t("problem_headersInvalid")}</p>}
          {here && model.has_headers && draft.llmCustomHeaders === null &&
            <Button type="button" variant="outline" size="sm" className="justify-self-start" onClick={() => set({ llmCustomHeaders: "" })}>{t("removeHeaders")}</Button>}
        </div>
      </div>
    </FormSection>

    <details className="group">
      <summary className="cursor-pointer px-4 py-4 text-sm font-semibold md:px-5">{t("advanced")}</summary>
      <div className="grid gap-6 border-t border-border px-4 py-5 md:px-5">
        {limits.map(({ title, fields }) => <fieldset key={title}>
          <legend className="mb-3 text-sm font-semibold">{t(title)}</legend>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {title === "answers" && <>
              <div className="grid content-start gap-2">
                <Label htmlFor="model-effort" className="font-normal">{t("effort")}</Label>
                <Select value={draft.llmReasoningEffort || "default"} disabled={!provider?.supportsReasoningEffort}
                  onValueChange={value => set({ llmReasoningEffort: value === "default" ? "" : value as ReasoningEffort })}>
                  <SelectTrigger id="model-effort"><SelectValue /></SelectTrigger>
                  <SelectContent>{efforts.map(value => <SelectItem key={value} value={value}>{t(`effort_${value}`)}</SelectItem>)}</SelectContent>
                </Select>
              </div>
              <div className="grid content-start gap-2">
                <Label htmlFor="model-top-p" className="font-normal">{t("topP")}</Label>
                <Input id="model-top-p" type="number" min="0" max="1" step="0.05" value={draft.llmTopP ?? ""} placeholder={t("topPDefault")}
                  onChange={event => set({ llmTopP: event.target.value === "" ? null : event.target.valueAsNumber })} />
              </div>
            </>}
            {fields.map(([field, min, max, step]) => <div key={field} className="grid content-start gap-2">
              <Label htmlFor={`model-${field}`} className="font-normal">{t(`field_${field}`)}</Label>
              <Input id={`model-${field}`} type="number" required min={min} max={max} step={step ?? 1} value={Number.isNaN(draft[field]) ? "" : draft[field]}
                onChange={event => set({ [field]: event.target.valueAsNumber })} />
            </div>)}
          </div>
        </fieldset>)}
      </div>
    </details>
  </Panel>;
}
