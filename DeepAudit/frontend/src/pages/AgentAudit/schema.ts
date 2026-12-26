import type { AgentHandoffs, AgentTreeNode, AuditSlice, FindingHandoff } from "@/shared/api/agentTasks";

export const lanes = ["architect", "hunter", "critic", "verifier"] as const;
export type Lane = typeof lanes[number];

export interface SchemaAgent {
  node: AgentTreeNode;
  findings: FindingHandoff[];
  slice?: AuditSlice;
  /** Zone prévue par l'architecte, par opposition à une zone ajoutée par le moteur. */
  planned: boolean;
  startedBy?: AgentTreeNode;
}

export interface SchemaLink {
  key: string;
  from: string;
  to: string;
  findingId?: string;
  severity?: string | null;
  pending: boolean;
}

export interface Schema {
  agents: Record<Lane, SchemaAgent[]>;
  /** Agents terminés qui n'ont rien transmis : repliés pour garder le schéma lisible. */
  quiet: Record<Lane, SchemaAgent[]>;
  links: SchemaLink[];
}

const holder: Record<Lane, "found_by" | "reviewed_by" | "verified_by" | null> = {
  architect: null, hunter: "found_by", critic: "reviewed_by", verifier: "verified_by",
};

function flatten(nodes: AgentTreeNode[]): AgentTreeNode[] {
  return nodes.flatMap(node => [node, ...flatten(node.children ?? [])]);
}

export function buildSchema(tree: AgentTreeNode[], slices: AuditSlice[], handoffs: AgentHandoffs | null): Schema {
  const nodes = flatten(tree);
  const byId = new Map(nodes.map(node => [node.agent_id, node]));
  const sliceById = new Map(slices.map(slice => [slice.id, slice]));
  const planned = new Set(handoffs?.planned_slices);
  const findings = handoffs?.findings ?? [];
  const agents = { architect: [], hunter: [], critic: [], verifier: [] } as Schema["agents"];
  const quiet = { architect: [], hunter: [], critic: [], verifier: [] } as Schema["quiet"];
  // Chaque colonne suit l'ordre de la précédente, ce qui limite les croisements.
  let order = new Map<string, number>();

  for (const lane of lanes) {
    const field = holder[lane];
    const items = nodes.filter(node => (node.role ?? node.agent_type) === lane).map(node => {
      const slice = node.slice_id ? sliceById.get(node.slice_id) : undefined;
      const parent = node.parent_agent_id ? byId.get(node.parent_agent_id) : undefined;
      return {
        node, slice,
        findings: field ? findings.filter(item => item[field] === node.agent_id) : [],
        planned: !!slice && planned.has(slice.slice_key),
        startedBy: parent && lanes.includes((parent.role ?? parent.agent_type) as Lane) ? parent : undefined,
      };
    });
    const rank = (item: SchemaAgent) => Math.min(...item.findings.map(finding => order.get(finding.finding_id) ?? Infinity), Infinity);
    for (const item of items) {
      item.findings.sort((a, b) => (order.get(a.finding_id) ?? 0) - (order.get(b.finding_id) ?? 0));
      const idle = item.node.status === "superseded" || (item.node.status === "completed" && !item.findings.length);
      (lane !== "architect" && idle && !item.findings.length ? quiet : agents)[lane].push(item);
    }
    if (order.size) agents[lane].sort((a, b) => { const left = rank(a), right = rank(b); return left === right ? 0 : left - right; });
    if (field) order = new Map(agents[lane].flatMap(item => item.findings).map((finding, index) => [finding.finding_id, index]));
  }

  const links: SchemaLink[] = [];
  const architect = agents.architect[agents.architect.length - 1];
  if (architect) for (const { node, planned: assigned } of agents.hunter) {
    if (assigned) links.push({ key: `zone:${node.agent_id}`, from: `agent:${architect.node.agent_id}`, to: `agent:${node.agent_id}`, pending: node.status === "running" });
  }
  for (const item of findings) {
    const step = (from: Lane, to: Lane, pending: boolean) => links.push({
      key: `${to}:${item.finding_id}`, from: `${from}:${item.finding_id}`, to: `${to}:${item.finding_id}`,
      findingId: item.finding_id, severity: item.severity, pending,
    });
    if (item.found_by && item.reviewed_by) step("hunter", "critic", !item.verdict);
    if (item.reviewed_by && item.verified_by) step("critic", "verifier", !item.verification_status);
  }
  return { agents, quiet, links };
}
