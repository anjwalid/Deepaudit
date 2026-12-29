import { useTranslation } from "react-i18next";
import { statusLabels } from "../workbench";
/**
 * Status Badge Component
 * Elegant status indicator with cassette futurism aesthetic
 * Features: Animated states, glow effects, refined typography
 */

import { memo } from "react";
import { CheckCircle2, XCircle, Clock, Loader2, Square, AlertCircle } from "lucide-react";

interface StatusBadgeProps {
  status: string;
  size?: "sm" | "default";
}

const STATUS_CONFIG: Record<string, {
  icon: React.ReactNode;
  iconSm: React.ReactNode;
  bg: string;
  text: string;
  glow?: string;
  animate?: boolean;
}> = {
  pending: {
    icon: <Clock className="w-3.5 h-3.5" />,
    iconSm: <Clock className="w-3 h-3" />,
    bg: "border-transparent",
    text: "text-foreground",
  },
  running: {
    icon: <Loader2 className="w-3.5 h-3.5 animate-spin" />,
    iconSm: <Loader2 className="w-3 h-3 animate-spin" />,
    bg: "border-transparent",
    text: "text-green-700 dark:text-green-400",
    glow: "",
    animate: true,
  },
  completed: {
    icon: <CheckCircle2 className="w-3.5 h-3.5" />,
    iconSm: <CheckCircle2 className="w-3 h-3" />,
    bg: "border-transparent",
    text: "text-green-700 dark:text-green-400",
  },
  incomplete: {
    icon: <AlertCircle className="w-3.5 h-3.5" />,
    iconSm: <AlertCircle className="w-3 h-3" />,
    bg: "border-transparent",
    text: "text-amber-700 dark:text-amber-400",
  },
  failed: {
    icon: <XCircle className="w-3.5 h-3.5" />,
    iconSm: <XCircle className="w-3 h-3" />,
    bg: "border-transparent",
    text: "text-red-700 dark:text-red-400",
    glow: "",
  },
  cancelled: {
    icon: <Square className="w-3.5 h-3.5" />,
    iconSm: <Square className="w-3 h-3" />,
    bg: "border-transparent",
    text: "text-yellow-700 dark:text-yellow-400",
  },
  error: {
    icon: <AlertCircle className="w-3.5 h-3.5" />,
    iconSm: <AlertCircle className="w-3 h-3" />,
    bg: "border-transparent",
    text: "text-red-700 dark:text-red-400",
    glow: "",
  },
};

export const StatusBadge = memo(function StatusBadge({ status, size = "default" }: StatusBadgeProps) {
  const { t } = useTranslation();
  const label = statusLabels[status] ?? (status === "error" ? t("common:error") : status);
  const config = STATUS_CONFIG[status] || STATUS_CONFIG.pending;
  const isSmall = size === "sm";

  return (
    <div
      title={label}
      aria-label={label}
      className={`
        inline-flex items-center gap-1.5 rounded border
        transition-all duration-300
        ${config.bg}
        ${config.text}
                ${isSmall ? 'shrink-0 px-1.5 py-0.5 text-xs' : 'px-2.5 py-1.5 text-sm'}
      `}
    >
      {isSmall ? config.iconSm : config.icon}
      <span className="font-semibold">{label}</span>
    </div>
  );
});

export default StatusBadge;
