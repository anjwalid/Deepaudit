import { useTranslation } from "react-i18next";
import { Clock } from "lucide-react";
import type { QueuePlace } from "@/shared/api/load";

/** « En attente, 2 audits avant le vôtre », ou la raison si le modèle d'IA ne répond pas. */
export function useQueueText() {
  const { t } = useTranslation("load");
  return (place: QueuePlace) => place.model_down ? t("waitingForModel") : place.ahead ? t("waitingAhead", { count: place.ahead }) : t("waitingNext");
}

export function QueueNotice({ place }: { place?: QueuePlace | null }) {
  const text = useQueueText();
  if (!place) return null;
  return <p role="status" className="flex shrink-0 items-start gap-2.5 border border-border bg-muted/50 px-4 py-2.5 text-sm">
    <Clock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />{text(place)}
  </p>;
}
