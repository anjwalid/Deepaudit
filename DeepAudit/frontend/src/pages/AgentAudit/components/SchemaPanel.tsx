import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { getAgentHandoffs, type AgentHandoffs, type AgentTask, type FindingHandoff } from "@/shared/api/agentTasks";
import { cn } from "@/shared/utils/utils";
import type { AgentAuditStateHook } from "../hooks/useAgentAuditState";
import { buildSchema, lanes, type Lane, type SchemaAgent, type SchemaLink } from "../schema";
import { formatTitle } from "../utils";
import { severityLabels, statusLabels, tierLabel, verdictLabel } from "../workbench";
import { SEVERITY_COLORS } from "../constants";

const laneLabels: Record<Lane, [string, string]> = {
  architect: ["agent:laneArchitect", "agent:laneArchitectHint"],
  hunter: ["agent:laneHunter", "agent:laneHunterHint"],
  critic: ["agent:laneCritic", "agent:laneCriticHint"],
  verifier: ["agent:laneVerifier", "agent:laneVerifierHint"],
};

const strokes: Record<string, string> = { critical: "#9c212d", high: "#d64a2b", medium: "#dc9c08", low: "#6f8797" };

function useHandoffs(taskId: string, changed: unknown[]) {
  const { t } = useTranslation();
  const [state, setState] = useState<{ data: AgentHandoffs | null; error: string | null }>({ data: null, error: null });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    getAgentHandoffs(taskId).then(data => { if (active) setState({ data, error: null }); })
      .catch(() => { if (active) setState(last => ({ ...last, error: t("agent:requestFailed") })); });
    return () => { active = false; };
    // Les constats et l'arbre sont déjà rafraîchis par le flux de l'audit.
  }, [taskId, attempt, ...changed]);
  return { ...state, retry: () => setAttempt(value => value + 1) };
}

export function SchemaPanel({ audit, task, onAgent, onFinding, onBoard }: {
  audit: AgentAuditStateHook; task: AgentTask; onAgent: (id: string) => void; onFinding: (id: string) => void; onBoard: () => void;
}) {
  const { t } = useTranslation();
  const { data, error, retry } = useHandoffs(task.id, [audit.findings.data, audit.tree.data]);
  const schema = useMemo(() => buildSchema(audit.treeNodes, audit.slices.data ?? [], data), [audit.treeNodes, audit.slices.data, data]);
  const [chosen, setChosen] = useState<string | null>(null);
  const followed = data?.findings.find(item => item.finding_id === chosen);
  // Le parcours part de la zone confiée au chasseur, si l'architecte l'avait prévue.
  const origin = followed?.found_by && schema.links.some(link => link.to === `agent:${followed.found_by}`) ? `agent:${followed.found_by}` : null;
  const onPath = (link: SchemaLink) => link.findingId ? link.findingId === chosen : link.to === origin;
  const board = useRef<HTMLDivElement>(null);
  const [paths, setPaths] = useState<(SchemaLink & { d: string })[]>([]);

  useLayoutEffect(() => {
    const root = board.current;
    if (!root) return;
    const draw = () => {
      const origin = root.getBoundingClientRect();
      const ports = new Map([...root.querySelectorAll<HTMLElement>("[data-port]")].map(element => [element.dataset.port, element.getBoundingClientRect()]));
      setPaths(schema.links.flatMap(link => {
        const from = ports.get(link.from), to = ports.get(link.to);
        if (!from || !to) return [];
        const x1 = from.right - origin.left, x2 = to.left - origin.left;
        const y1 = from.top - origin.top + Math.min(from.height / 2, 20), y2 = to.top - origin.top + Math.min(to.height / 2, 20);
        const bend = (x2 - x1) / 2;
        if (!link.findingId) return [{ ...link, d: `M${x1} ${y1}H${x1 + bend}V${y2}H${x2}` }];
        return [{ ...link, d: `M${x1} ${y1}C${x1 + bend} ${y1} ${x2 - bend} ${y2} ${x2} ${y2}` }];
      }));
    };
    draw();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(draw);
    observer.observe(root);
    // Une colonne peut changer de hauteur (groupe déplié) sans changer celle du schéma.
    for (const lane of root.querySelectorAll("[data-lane]")) observer.observe(lane);
    return () => observer.disconnect();
  }, [schema]);

  const agentLabel = (lane: Lane, { node }: SchemaAgent) => lane === "critic" || lane === "verifier"
    ? `${t(lane === "critic" ? "agent:laneCritic" : "agent:laneVerifier")} ${node.agent_id.match(/\d+$/)?.[0] ?? ""}`.trim()
    : formatTitle(node.agent_name) || node.agent_id;

  const outcome = (lane: Lane, item: FindingHandoff) => {
    if (lane === "hunter") return formatTitle(item.title ?? "") || item.finding_id;
    if (lane === "critic") return item.verdict ? verdictLabel(item.verdict) : t("agent:schemaInReview");
    if (!item.verification_status) return t("agent:schemaInReview");
    return item.verification_status === "confirmed" ? tierLabel(item.verification_tier ?? undefined)
      : statusLabels[item.verification_status] ?? item.verification_status;
  };

  const card = (lane: Lane, agent: SchemaAgent) => {
    const { node, findings, startedBy, slice, planned } = agent;
    const name = agentLabel(lane, agent);
    const running = node.status === "running";
    const dimmed = !!followed && !findings.some(item => item.finding_id === chosen) && !(lane === "architect" && origin);
    return <li key={node.agent_id} className={cn("relative border border-l-4 border-border border-l-muted-foreground/40 bg-card text-sm motion-safe:transition-opacity",
      running && "border-l-[#f8b818]", node.status === "completed" && "border-l-emerald-500", node.status === "failed" && "border-l-rose-500", dimmed && "opacity-40")}>
      <button type="button" data-port={`agent:${node.agent_id}`} onClick={() => onAgent(node.agent_id)} aria-label={t("agent:schemaOpenAgent", { name })}
        className="block w-full px-2.5 py-2 text-left hover:bg-muted">
        <strong className="block break-words font-semibold">{name}</strong>
        <span className="flex flex-wrap gap-x-2 text-xs text-muted-foreground">
          <span className={cn(running && "bg-[#f8b818] px-1 font-semibold text-[#2b2410]", node.status === "failed" && "font-semibold text-destructive")}>{statusLabels[node.status] ?? node.status}</span>
          <span>{t("agent:schemaSteps", { turns: node.iterations ?? 0, tools: node.tool_calls ?? 0 })}</span>
        </span>
        {startedBy ? <span className="block text-xs text-muted-foreground">{t("agent:schemaStartedBy", { name: formatTitle(startedBy.agent_name) || startedBy.agent_id })}</span>
          : lane === "hunter" && data && slice && !planned && <span className="block text-xs text-muted-foreground">{t("agent:schemaAutoZone")}</span>}
      </button>
      {findings.length > 0 && <ul className="divide-y divide-border border-t border-border">
        {findings.map(item => {
          const rejected = item.verdict === "rejected_fp";
          const title = formatTitle(item.title ?? "") || item.finding_id;
          return <li key={item.finding_id}>
            <button type="button" data-port={`${lane}:${item.finding_id}`} aria-pressed={chosen === item.finding_id} title={title}
              aria-label={`${t("agent:schemaFollow", { title })}${lane === "hunter" ? "" : `, ${outcome(lane, item)}`}`}
              onClick={() => setChosen(chosen === item.finding_id ? null : item.finding_id)}
              className={cn("flex w-full items-start gap-2 px-2.5 py-1.5 text-left text-xs leading-snug hover:bg-muted", chosen === item.finding_id && "bg-muted font-semibold",
                followed && chosen !== item.finding_id && "opacity-40", rejected && "text-muted-foreground")}>
              <span aria-hidden="true" className="mt-1 size-2 shrink-0" style={{ background: rejected ? "hsl(var(--muted-foreground))" : strokes[item.severity ?? ""] ?? strokes.low }} />
              <span className={cn("line-clamp-3 min-w-0 break-words", rejected && lane === "hunter" && "line-through")}>{outcome(lane, item)}</span>
            </button>
          </li>;
        })}
      </ul>}
    </li>;
  };

  const notes = audit.blackboard.data?.length ?? 0;
  return <div className="space-y-4">
    {(error || audit.tree.error) && <div role="alert" className="flex flex-wrap items-center gap-3 border border-destructive/40 bg-card px-4 py-2 text-sm">
      <span className="mr-auto">{error ?? audit.tree.error}</span>
      <Button size="sm" variant="outline" onClick={() => { retry(); audit.tree.refresh(); }}>{t("common:retry")}</Button>
    </div>}

    <div className="flex min-h-11 flex-wrap items-center gap-x-4 gap-y-2 border border-border bg-card px-4 py-2 text-sm">
      {followed ? <>
        <span className={cn("px-2 py-0.5 text-xs", SEVERITY_COLORS[followed.severity ?? ""] ?? SEVERITY_COLORS.info)}>{severityLabels[followed.severity ?? ""] ?? followed.severity}</span>
        <strong role="status" className="mr-auto min-w-0 flex-[1_1_14rem] break-words font-semibold">{formatTitle(followed.title ?? "") || followed.finding_id}</strong>
        <Button size="sm" onClick={() => onFinding(followed.finding_id)}>{t("agent:viewEvidenceChain")}</Button>
        <Button size="sm" variant="outline" onClick={() => setChosen(null)}>{t("agent:schemaClearPath")}</Button>
      </> : <>
        <p className="mr-auto">{t("agent:schemaPick")}</p>
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {([["agent:schemaLegendZone", "hsl(var(--input))", false], ["agent:schemaLegendFinding", strokes.high, false], ["agent:schemaLegendPending", strokes.medium, true]] as const).map(([label, stroke, dashed]) =>
            <li key={label} className="flex items-center gap-1.5">
              <svg aria-hidden="true" width="24" height="4"><path d="M0 2h24" stroke={stroke} strokeWidth="2" strokeDasharray={dashed ? "5 5" : undefined} /></svg>{t(label)}
            </li>)}
        </ul>
      </>}
    </div>

    <div className="custom-scrollbar overflow-x-auto pb-2" tabIndex={0} role="region" aria-label={t("agent:schemaAgents")}>
      <div ref={board} className="schema-lanes">
        <svg aria-hidden="true" className="schema-links pointer-events-none absolute inset-0 size-full overflow-visible" fill="none">
          {paths.map(link => <path key={link.key} d={link.d} className={link.pending ? "is-pending" : undefined}
            stroke={link.findingId ? strokes[link.severity ?? ""] ?? strokes.low : "hsl(var(--input))"}
            strokeWidth={followed && onPath(link) ? 3 : 2} opacity={followed && !onPath(link) ? 0.15 : 1} />)}
        </svg>
        {lanes.map(lane => {
          const [label, hint] = laneLabels[lane];
          const { [lane]: active } = schema.agents;
          const { [lane]: quiet } = schema.quiet;
          const replaced = quiet.filter(item => item.node.status === "superseded");
          const empty = quiet.filter(item => item.node.status !== "superseded");
          return <section key={lane} data-lane={lane} aria-label={t(label)} className="relative min-w-0 space-y-2.5">
            <header className="border-b-2 border-foreground/70 pb-1.5">
              <h2 className="flex items-baseline justify-between gap-2 text-base">{t(label)}<span className="text-sm font-normal tabular-nums text-muted-foreground">{active.length + quiet.length}</span></h2>
              <p className="text-xs text-muted-foreground">{t(hint)}</p>
            </header>
            {active.length > 0 && <ul className="space-y-2.5">{active.map(agent => card(lane, agent))}</ul>}
            {!active.length && !quiet.length && <p className="border border-dashed border-input px-3 py-4 text-center text-xs text-muted-foreground">{t("agent:laneEmpty")}</p>}
            {([[empty, "agent:schemaQuiet"], [replaced, "agent:schemaReplaced"]] as const).map(([items, key]) => items.length > 0 &&
              <details key={key} className="border border-dashed border-input bg-card text-xs">
                <summary className="cursor-pointer px-2.5 py-2 text-muted-foreground hover:text-foreground">{t(key, { count: items.length })}</summary>
                <ul className="divide-y divide-border border-t border-border">{items.map(agent => <li key={agent.node.agent_id}>
                  <button type="button" onClick={() => onAgent(agent.node.agent_id)} className="w-full break-words px-2.5 py-1.5 text-left hover:bg-muted">{agentLabel(lane, agent)}</button>
                </li>)}</ul>
              </details>)}
          </section>;
        })}
      </div>
    </div>

    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border border-border border-t-[3px] border-t-[#f8b818] bg-card px-4 py-2.5 text-sm">
      <p className="mr-auto min-w-0 flex-[1_1_18rem]">{t("agent:schemaBoard")}</p>
      <span className="font-semibold">{t("agent:schemaBoardNotes", { count: notes })}</span>
      <Button size="sm" variant="outline" onClick={onBoard}>{t("agent:schemaOpenBoard")}</Button>
    </div>
  </div>;
}
