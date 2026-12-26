/**
 * Agent Audit Constants
 * Shared constants for the Agent Audit page
 * Cassette Futurism / Terminal Retro aesthetic
 * Enhanced color palette for better visibility
 */

import {
  Brain, Wrench, Target, Bug, Zap, Terminal,
  AlertTriangle, CircleAlert, Layers3, ClipboardList, MessageSquare, Shield, ShieldCheck
} from "lucide-react";

// ============ Severity Colors (Enhanced contrast) ============

export const SEVERITY_COLORS: Record<string, string> = {
  critical: "severity-critical",
  high: "severity-high",
  medium: "severity-medium",
  low: "severity-low",
  info: "severity-info",
};

// ============ Log Type Configurations (Enhanced colors) ============

export const LOG_TYPE_CONFIG = {
  THINK:  { icon: Brain,         card: "border-border border-l-violet-500 bg-card text-violet-700 dark:text-violet-300" },
  OUTPUT: { icon: MessageSquare, card: "border-border border-l-violet-500 bg-card text-violet-700 dark:text-violet-300" },
  TOOL:   { icon: Wrench,        card: "border-border border-l-amber-500 bg-card text-amber-700 dark:text-amber-300" },
  PHASE:  { icon: Target,        card: "border-border border-l-teal-500 bg-card text-teal-700 dark:text-teal-300" },
  AGENT:  { icon: Zap,           card: "border-border border-l-sky-500 bg-card text-sky-700 dark:text-sky-300" },
  VULN:   { icon: Bug,           card: "border-border border-l-rose-500 bg-card text-rose-700 dark:text-rose-300" },
  CRITIC: { icon: Shield,        card: "border-border border-l-cyan-500 bg-card text-cyan-700 dark:text-cyan-300" },
  VERIFY: { icon: ShieldCheck,   card: "border-border border-l-emerald-500 bg-card text-emerald-700 dark:text-emerald-300" },
  SLICE:  { icon: Layers3,       card: "border-border border-l-indigo-500 bg-card text-indigo-700 dark:text-indigo-300" },
  BOARD:  { icon: ClipboardList, card: "border-border border-l-teal-500 bg-card text-teal-700 dark:text-teal-300" },
  INFO:   { icon: Terminal,      card: "border-border border-l-muted-foreground bg-card text-muted-foreground" },
  WARN:   { icon: AlertTriangle, card: "border-border border-l-amber-500 bg-card text-amber-700 dark:text-amber-300" },
  ERROR:  { icon: CircleAlert,   card: "border-border border-l-red-500 bg-card text-red-700 dark:text-red-300" },
};
