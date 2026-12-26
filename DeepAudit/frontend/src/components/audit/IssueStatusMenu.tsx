import { ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import i18n from "@/i18n";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";

const statusLabelKeys: Record<string, string> = {
  open: "common:pending",
  new: "common:pending",
  confirmed: "agent:confirmedStatus",
  suspicious: "audit:suspicious",
  resolved: "common:resolved",
  false_positive: "common:falsePositive",
  fixed: "common:fixed",
  wont_fix: "projects:wontFix",
  verified: "common:verified",
  analyzing: "common:analyzing",
  needs_review: "agent:suspiciousNeedsReview",
  duplicate: "common:duplicate",
};

export function issueStatusLabel(status = "open") {
  const key = statusLabelKeys[status || "open"];
  return typeof key === "string" ? i18n.t(key) : status;
}

function statusDot(status?: string) {
  if (status === "confirmed") return "bg-[#c8401f]";
  if (status === "resolved" || status === "fixed") return "bg-emerald-500";
  if (status === "suspicious" || status === "needs_review") return "bg-[#f8b818]";
  return "bg-muted-foreground/50";
}

export function IssueStatusMenu<T extends string>({ status, options, onChange }: {
  status?: string;
  options: readonly T[];
  onChange: (value: T) => void;
}) {
  const { t } = useTranslation();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="font-normal">
          <span aria-hidden="true" className={`size-2 ${statusDot(status)}`} />
          {issueStatusLabel(status)}
          <ChevronDown className="!size-3" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {options.map(value => (
          <DropdownMenuItem key={value} onClick={() => onChange(value)}>
            {value === "open" || value === "new" ? t("common:restore") : issueStatusLabel(value)}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
