import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { Panel } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { uiLocale } from "@/i18n";
import { getQueue, moveFirst, type Queue } from "@/shared/api/load";
import { serverReason } from "@/shared/api/serverClient";

const REFRESH_MS = 10_000;
const time = (value: string) => new Date(value).toLocaleString(uiLocale(), { dateStyle: "short", timeStyle: "short" });

/** Les audits en cours et la file, avec la raison si le modèle bloque tout le monde. `version` change : on relit tout de suite. */
export function QueuePanel({ version, onModelDown }: { version: number; onModelDown?: (down: boolean) => void }) {
  const { t } = useTranslation("load");
  const [queue, setQueue] = useState<Queue | null>(null);
  const [busy, setBusy] = useState(false);
  const refresh = useCallback(() => getQueue().then(setQueue).catch(() => { /* la prochaine lecture réessaie */ }), []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [refresh, version]);

  const down = !!queue?.model_down_since;
  useEffect(() => onModelDown?.(down), [down, onModelDown]);

  if (!queue) return null;
  const waiting = queue.items.filter(item => !item.started_at).length;

  async function first(id: string) {
    setBusy(true);
    try {
      setQueue(await moveFirst(id));
    } catch (error) {
      toast.error(serverReason(error) ?? t("saveFailed"));
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  let place = 0;
  return <Panel title={t("queue")} note={t("queueNote", { running: queue.items.length - waiting, waiting })}>
    {queue.model_down_since && <p role="alert" className="border-b border-border bg-destructive/10 px-4 py-3 text-sm">
      <strong>{t("modelDown", { since: time(queue.model_down_since), count: waiting })}</strong> {queue.model_problem}
      <span className="block text-muted-foreground">{t("modelDownHint")}</span>
    </p>}
    {queue.items.length === 0 ? <p className="px-4 py-6 text-center text-sm text-muted-foreground">{t("empty")}</p>
      : <ol>{queue.items.map(item => {
        const position = item.started_at ? 0 : ++place;
        return <li key={item.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-border px-4 py-2.5 text-sm last:border-b-0">
          <span className={item.started_at ? "cyber-badge-info" : "cyber-badge-muted"}>{item.started_at ? t("running") : t("position", { position })}</span>
          <div className="mr-auto min-w-0">
            <p className="break-words font-semibold">{item.project}</p>
            <p className="text-muted-foreground">{t(`kind_${item.kind}`)}, {item.person}, {t(item.started_at ? "since" : "asked", { time: time(item.started_at ?? item.queued_at) })}</p>
          </div>
          {position > 1 && <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => void first(item.id)}>{t("moveFirst")}</Button>}
        </li>;
      })}</ol>}
  </Panel>;
}
