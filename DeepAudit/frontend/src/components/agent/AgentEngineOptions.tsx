import { useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { getLoad } from "@/shared/api/load";
import { uiLocale } from "@/i18n";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import type { EngineMode, SandboxLevel } from "@/shared/api/agentTasks";
import { cn } from "@/shared/utils/utils";

export interface AgentEngineConfigValues {
  engine: EngineMode;
  concurrency: string;
  budget: string;
  timeout: string;
  name?: string;
  description?: string;
  targets?: string;
}

interface AgentEngineOptionsProps {
  engine: EngineMode;
  onEngineChange: (value: EngineMode) => void;
  concurrency: string;
  onConcurrencyChange: (value: string) => void;
  budget: string;
  onBudgetChange: (value: string) => void;
  timeout: string;
  onTimeoutChange: (value: string) => void;
  sandbox?: SandboxLevel;
  onSandboxChange?: (value: SandboxLevel) => void;
  disabled?: boolean;
  /** Champs ajoutés dans les options avancées. */
  children?: ReactNode;
}

export function AgentEngineOptions({
  engine,
  onEngineChange,
  concurrency,
  onConcurrencyChange,
  budget,
  onBudgetChange,
  timeout,
  onTimeoutChange,
  sandbox = "sandbox",
  onSandboxChange,
  disabled = false,
  children,
}: AgentEngineOptionsProps) {
  const { t: translate } = useTranslation();
  const [advanced, setAdvanced] = useState(false);
  const [maxAgents, setMaxAgents] = useState(16);

  useEffect(() => {
    let active = true;
    getLoad().then(({ agents_per_audit: limit }) => {
      if (!active) return;
      setMaxAgents(limit);
      if (Number(concurrency) > limit) onConcurrencyChange(String(limit));
    }).catch(() => { /* Le serveur applique la limite de toute façon. */ });
    return () => { active = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const engines: { id: EngineMode; label: string; detail: string }[] = [
    {
      id: "standard",
      label: translate("agent:standardEngineRecommended"),
      detail: translate("agent:treeSitterOfflineSastAndOnDemandLspLayer"),
    },
    {
      id: "deep_joern",
      label: translate("agent:deepAnalysisJoern"),
      detail: translate("agent:layerAAndCrossFileTaintAnalysisWithJoern"),
    },
    {
      id: "deep_codeql",
      label: translate("agent:deepAnalysisCodeql"),
      detail: translate("agent:freeCodeqlRepositoryAnalysisIsAvailableForEligibleOpen"),
    },
  ];

  const numericFields = [
    {
      key: "concurrency",
      label: translate("agent:maximumConcurrency"),
      value: concurrency,
      set: onConcurrencyChange,
      min: 1,
      max: maxAgents,
    },
    {
      key: "tokens",
      label: translate("agent:tokenBudget"),
      value: budget,
      set: onBudgetChange,
      min: 0,
    },
    {
      key: "timeout",
      label: translate("agent:timeoutSeconds"),
      value: timeout,
      set: onTimeoutChange,
      min: 0,
      max: 86400,
    },
  ];

  const choice = (item: (typeof engines)[number]) => (
    <label
      key={item.id}
      className={cn(
        "flex cursor-pointer items-start gap-3 border border-border px-3 py-2.5 hover:border-foreground/40 focus-within:ring-2 focus-within:ring-primary",
        engine === item.id && "border-primary bg-primary/5"
      )}
    >
      <input
        type="radio"
        className="mt-1 accent-primary focus:outline-none"
        name="engine_mode"
        value={item.id}
        checked={engine === item.id}
        onChange={() => {
          onEngineChange(item.id);
          // L'analyse approfondie tourne dans la sandbox : on ne peut pas demander l'une sans l'autre.
          if (item.id !== "standard" && sandbox === "no_sandbox") onSandboxChange?.("analysis_only");
        }}
        disabled={disabled}
      />
      <span className="min-w-0">
        <strong className="block text-sm font-semibold text-foreground">{item.label}</strong>
        <span className="block text-sm text-muted-foreground">{item.detail}</span>
      </span>
    </label>
  );
  const budgetText = Number(budget) > 0
    ? translate("agent:tokenLimitOf", { limit: Number(budget).toLocaleString(uiLocale()) })
    : translate("agent:noTokenLimit");

  return (
    <div className="space-y-4">
      <fieldset className="space-y-2" disabled={disabled}>
        <legend className="mb-2 text-sm font-semibold">
          {translate("agent:analysisEngine")}
        </legend>
        {engines.filter((item) => item.id !== "deep_codeql" || engine === item.id).map(choice)}
        {engine === "deep_codeql" && (
          <p className="rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs leading-relaxed text-amber-700 dark:text-amber-300">
            {translate("agent:freeCodeqlRepositoryAnalysisIsAvailableForEligibleOpen")}{" "}
            <a
              className="underline underline-offset-2"
              href="https://github.com/github/codeql-cli-binaries/blob/main/LICENSE.md"
              target="_blank"
              rel="noreferrer"
            >
              {translate("agent:githubCodeqlLicenseTerms")}
            </a>
          </p>
        )}
      </fieldset>

      {onSandboxChange && <div className="space-y-1.5">
        <label htmlFor="sandbox-level" className="block text-sm font-semibold">{translate("agent:sandboxUse")}</label>
        <select id="sandbox-level" value={sandbox} disabled={disabled} onChange={event => onSandboxChange(event.target.value as SandboxLevel)}
          aria-describedby="sandbox-level-hint" className="h-9 w-full rounded-sm border border-input bg-card px-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
          {(["sandbox", "analysis_only", "no_sandbox"] as const).map(level => <option key={level} value={level} disabled={level === "no_sandbox" && engine !== "standard"}>
            {translate(`agent:sandboxLevel_${level}`)}</option>)}
        </select>
        <p id="sandbox-level-hint" className="text-sm text-muted-foreground">{translate(`agent:sandboxHint_${sandbox}`)}</p>
      </div>}

      {/* Un champ refusé dans une zone fermée bloquerait l'envoi sans explication : elle s'ouvre. */}
      <details
        className="border border-border"
        open={advanced}
        onToggle={(event) => setAdvanced(event.currentTarget.open)}
        onInvalidCapture={() => setAdvanced(true)}
      >
        <summary className="cursor-pointer px-3 py-2.5 text-sm">
          <span className="font-semibold">{translate("agent:advancedOptions")}</span>
          <span className="ml-2 text-muted-foreground">{translate("agent:limitsSummary", { agents: concurrency || "—", budget: budgetText })}</span>
        </summary>
        <div className="space-y-5 border-t border-border p-3">
          <fieldset disabled={disabled}>
            <legend className="mb-2 text-xs font-semibold text-muted-foreground">
              {translate("agent:concurrencyAndBudget")}
            </legend>
            <div className="grid items-end gap-3 sm:grid-cols-3">
              {numericFields.map((field) => (
                <label
                  key={field.key}
                  className="space-y-1 text-xs text-muted-foreground"
                >
                  <span className="block">{field.label}</span>
                  <Input
                    type="number"
                    required
                    min={field.min}
                    max={field.max}
                    step="1"
                    value={field.value}
                    onChange={(e) => field.set(e.target.value)}
                    disabled={disabled}
                    className="h-9 cyber-input px-2.5 text-sm text-foreground"
                  />
                </label>
              ))}
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
              {maxAgents < 16 && <>{translate("load:agentsLimit", { count: maxAgents })} </>}{translate("agent:tokenBudgetReferenceHint")}
            </p>
          </fieldset>
          {engine !== "deep_codeql" && choice(engines[2])}
          {children}
        </div>
      </details>
    </div>
  );
}

interface AgentMetadataFieldsProps {
  name: string;
  onNameChange: (value: string) => void;
  defaultNamePlaceholder: string;
  description: string;
  onDescriptionChange: (value: string) => void;
  targets: string;
  onTargetsChange: (value: string) => void;
  disabled?: boolean;
}

export function AgentMetadataFields({
  name,
  onNameChange,
  defaultNamePlaceholder,
  description,
  onDescriptionChange,
  targets,
  onTargetsChange,
  disabled = false,
}: AgentMetadataFieldsProps) {
  const { t: translate } = useTranslation();

  return (
    <div className="space-y-3">
      <label className="block space-y-1 text-xs text-muted-foreground">
        <span>{translate("agent:taskName")}</span>
        <Input
          value={name}
          maxLength={255}
          disabled={disabled}
          onChange={(e) => onNameChange(e.target.value)}
          placeholder={defaultNamePlaceholder}
          className="h-9 cyber-input text-sm"
        />
      </label>
      <label className="block space-y-1 text-xs text-muted-foreground">
        <span>{translate("agent:taskDescription")}</span>
        <Textarea
          value={description}
          disabled={disabled}
          onChange={(e) => onDescriptionChange(e.target.value)}
          rows={2}
          className="cyber-input text-sm"
        />
      </label>
      <label className="block space-y-1 text-xs text-muted-foreground">
        <span>{translate("agent:targetVulnerabilityTypesOnePerLine")}</span>
        <Textarea
          value={targets}
          disabled={disabled}
          onChange={(e) => onTargetsChange(e.target.value)}
          placeholder={translate("agent:useDefaultTypes")}
          rows={2}
          className="cyber-input text-sm"
        />
      </label>
    </div>
  );
}
