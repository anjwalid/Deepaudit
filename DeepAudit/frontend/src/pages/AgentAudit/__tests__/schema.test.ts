import { expect, it } from "vitest";
import type { AuditSlice, FindingHandoff } from "@/shared/api/agentTasks";
import { buildSchema } from "../schema";
import { treeNodes } from "./fixtures";

const handoff = (finding_id: string, fields: Partial<FindingHandoff> = {}): FindingHandoff => ({
  finding_id, title: finding_id, severity: "high", found_by: null, reviewed_by: null, verdict: null,
  verified_by: null, verification_status: null, verification_tier: null, ...fields,
});

it("draws only recorded handoffs and keeps each lane in the order of the previous one", () => {
  const tree = treeNodes([{ agent_id: "orchestrator", role: "orchestrator", children: [
    { agent_id: "architect-1", role: "architect" },
    { agent_id: "hunter-2", role: "hunter", slice_id: "s1" }, { agent_id: "hunter-3", role: "hunter", slice_id: "s2" },
    { agent_id: "critic-4", role: "critic" }, { agent_id: "critic-5", role: "critic", status: "running" },
    { agent_id: "critic-6", role: "critic", status: "superseded" }, { agent_id: "verifier-7", role: "verifier" },
  ] }]);
  const slices = [{ id: "s1", slice_key: "prevue" }, { id: "s2", slice_key: "ajoutee" }] as AuditSlice[];
  const schema = buildSchema(tree, slices, { planned_slices: ["prevue"], findings: [
    handoff("b", { found_by: "hunter-3", reviewed_by: "critic-4", verdict: "rejected_fp" }),
    handoff("a", { found_by: "hunter-2", reviewed_by: "critic-5" }),
    handoff("c", { found_by: "hunter-3" }),
  ] });
  // critic-5 examine la faille du premier chasseur : il passe devant critic-4.
  expect(schema.agents.critic.map(item => item.node.agent_id)).toEqual(["critic-5", "critic-4"]);
  expect(schema.quiet.critic.map(item => item.node.agent_id)).toEqual(["critic-6"]);
  expect(schema.quiet.verifier.map(item => item.node.agent_id)).toEqual(["verifier-7"]);
  expect(schema.links.map(({ from, to, pending }) => [from, to, pending])).toEqual([
    ["agent:architect-1", "agent:hunter-2", false],
    ["hunter:b", "critic:b", false],
    ["hunter:a", "critic:a", true],
  ]);
});

it("stays usable before any handoff is loaded", () => {
  const schema = buildSchema(treeNodes([{ agent_id: "hunter-1", role: "hunter", status: "running" }]), [], null);
  expect(schema.agents.hunter).toHaveLength(1);
  expect(schema.links).toEqual([]);
});
