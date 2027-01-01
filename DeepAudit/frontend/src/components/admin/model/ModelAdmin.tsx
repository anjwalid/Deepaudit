import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { Panel } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { uiLocale } from "@/i18n";
import {
  adoptModel, erasePersonalKeys, getModel, getModelProviders, resetModel, testModel, updateModel,
  type ModelProvider, type ModelTest, type SharedModel,
} from "@/shared/api/aiModel";
import { serverReason } from "@/shared/api/serverClient";
import { LoadPanel } from "./LoadPanel";
import { ModelForm } from "./ModelForm";
import { QueuePanel } from "./QueuePanel";
import { TestResult } from "./TestResult";
import { problemWith, startDraft, type Draft } from "./draft";

type Busy = "test" | "save" | "other" | null;

/** Le modèle d'IA de tout le monde. Seul un administrateur ouvre cet écran ; le serveur le vérifie aussi. */
export function ModelAdmin() {
  const { t } = useTranslation("aiModel");
  const [model, setModel] = useState<SharedModel | null>(null);
  const [providers, setProviders] = useState<ModelProvider[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<Busy>(null);
  const [result, setResult] = useState<ModelTest | null>(null);
  const [down, setDown] = useState(false);
  const [version, setVersion] = useState(0);  // change quand la file a pu bouger

  function show(next: SharedModel) {
    setModel(next);
    setDraft(startDraft(next));
  }
  function load() {
    setFailed(false);
    Promise.all([getModel(), getModelProviders()]).then(([next, list]) => { setProviders(list); show(next); }).catch(() => setFailed(true));
  }
  useEffect(load, []);

  if (!model || !draft) return <p role={failed ? "alert" : "status"} className="border border-border bg-card px-4 py-10 text-center text-sm">
    {failed ? t("loadFailed") : t("common:loading")}
    {failed && <Button type="button" variant="outline" size="sm" className="ml-3" onClick={load}>{t("common:retry")}</Button>}
  </p>;

  const names = (id: string) => t(`provider_${id}`, { defaultValue: providers.find(item => item.id === id)?.name ?? id });
  const problem = problemWith(draft, model, providers.find(item => item.id === draft.llmProvider));
  const changed = JSON.stringify(draft) !== JSON.stringify(startDraft(model));

  async function run(kind: Busy, work: () => Promise<SharedModel>, done: string) {
    setBusy(kind);
    setResult(null);
    try {
      show(await work());
      setVersion(value => value + 1);
      toast.success(t(done));
    } catch (error) {
      setResult({ success: false, message: serverReason(error) ?? t("failed") });
    } finally {
      setBusy(null);
    }
  }

  async function test(input: Draft) {
    setBusy("test");
    setResult(null);
    try {
      setResult(await testModel(input));
    } catch (error) {
      setResult({ success: false, message: serverReason(error) ?? t("failed") });
    } finally {
      setBusy(null);
    }
  }

  const save = (event: FormEvent) => {
    event.preventDefault();
    if (!problem && !busy) void run("save", () => updateModel(draft), "saved");
  };
  const confirmed = (question: string, work: () => Promise<SharedModel>, done: string) => {
    if (window.confirm(question)) void run("other", work, done);
  };

  const form = <form onSubmit={save}><fieldset disabled={busy !== null} aria-busy={busy !== null} className="grid min-w-0 gap-4">
    <ModelForm draft={draft} model={model} providers={providers} onChange={next => { setDraft(next); setResult(null); }} />
    {result && <TestResult result={result} />}
    <div className="flex flex-wrap items-center gap-3">
      <Button type="submit" disabled={!!problem || !changed}>{t(busy === "save" ? "saving" : "save")}</Button>
      <Button type="button" variant="outline" disabled={!!problem} onClick={() => void test(draft)}>{t(busy === "test" ? "testing" : "test")}</Button>
      <p role="status" className="text-sm text-muted-foreground">{problem ? t(`problem_${problem}`) : changed ? t("saveHint") : ""}</p>
    </div>
  </fieldset></form>;

  // Une fois le modèle choisi, on vient surtout ici pour la file et la charge.
  return <div className="grid max-w-5xl gap-4">
    <Status model={model} down={down} provider={names(model.settings.llmProvider)} defaultModel={providers.find(item => item.id === model.settings.llmProvider)?.defaultModel} />

    {model.candidates.length > 0 && <Panel title={t("candidates")} note={t("candidatesNote")}>
      <ul>{model.candidates.map(row => <li key={row.user_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border px-4 py-3 text-sm last:border-b-0">
        <div className="mr-auto min-w-0">
          <p className="font-semibold">{row.model || names(row.provider)}</p>
          <p className="break-all text-muted-foreground">{[names(row.provider), row.address].filter(Boolean).join(", ")}. {t("savedBy", { name: row.name })}</p>
        </div>
        <Button type="button" variant="outline" size="sm" disabled={busy !== null} onClick={() => void run("other", () => adoptModel(row.user_id), "saved")}>{t("useForAll")}</Button>
      </li>)}</ul>
    </Panel>}

    {!model.ready && form}
    <QueuePanel version={version} onModelDown={setDown} />
    <LoadPanel onChange={() => setVersion(value => value + 1)} />
    {model.ready && form}

    {(model.source === "screen" || model.personal_keys > 0) && <Panel title={t("cleanup")}>
      {model.source === "screen" && <Action text={t("resetText")} button={t("reset")} disabled={busy !== null}
        onClick={() => confirmed(t("resetConfirm"), resetModel, "resetDone")} />}
      {model.personal_keys > 0 && <Action text={t("eraseText", { count: model.personal_keys }) + (model.candidates.length ? ` ${t("eraseLater")}` : "")} button={t("erase")} disabled={busy !== null || model.candidates.length > 0}
        onClick={() => confirmed(t("eraseConfirm", { count: model.personal_keys }), erasePersonalKeys, "eraseDone")} />}
    </Panel>}
  </div>;
}

function Action({ text, button, disabled, onClick }: { text: string; button: string; disabled: boolean; onClick: () => void }) {
  return <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border px-4 py-3 text-sm last:border-b-0">
    <p className="mr-auto min-w-0 max-w-2xl">{text}</p>
    <Button type="button" variant="outline" size="sm" disabled={disabled} onClick={onClick}>{button}</Button>
  </div>;
}

function Status({ model, down, provider, defaultModel }: { model: SharedModel; down: boolean; provider: string; defaultModel?: string }) {
  const { t } = useTranslation("aiModel");
  const name = model.settings.llmModel || defaultModel || "";
  const tone = model.ready && !down ? "border-l-emerald-600" : "border-l-destructive";
  return <section role={model.ready ? "status" : "alert"} className={`border border-l-4 border-border bg-card px-4 py-3 text-sm ${tone}`}>
    {model.ready ? <>
      <p><strong>{name}</strong>, {provider}{down && <strong className="text-destructive">. {t("down")}</strong>}</p>
      <p className="text-muted-foreground">{model.source === "server" ? t("fromServer") : model.updated_by && model.updated_at
        ? t("chosenBy", { name: model.updated_by, date: new Date(model.updated_at).toLocaleString(uiLocale(), { dateStyle: "long", timeStyle: "short" }) }) : t("forEveryone")}</p>
    </> : <p>{t(model.key_unreadable ? "keyUnreadable" : "notReady")}</p>}
  </section>;
}
