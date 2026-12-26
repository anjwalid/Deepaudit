import type { ReactNode } from "react";
import { cn } from "@/shared/utils/utils";

export interface Fact { label: string; value: ReactNode; note?: ReactNode }

/** Chiffres de contexte sur une ligne : ils situent la page sans prendre la place du contenu. */
export function Facts({ items, className }: { items: Fact[]; className?: string }) {
  return <dl className={cn("flex flex-wrap items-baseline gap-x-6 gap-y-1.5 text-sm", className)}>
    {items.map(({ label, value, note }) => <div key={label} className="flex items-baseline gap-1.5">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-base font-semibold tabular-nums">{value}</dd>
      {note && <dd className="text-xs text-muted-foreground">{note}</dd>}
    </div>)}
  </dl>;
}

export function Panel({ title, note, tools, children, className }: {
  title?: string; note?: ReactNode; tools?: ReactNode; children: ReactNode; className?: string;
}) {
  return <section className={cn("min-w-0 border border-border bg-card", className)}>
    {(title || tools) && <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border px-4 py-2.5">
      {title && <div className="mr-auto min-w-0">
        <h2 className="text-base">{title}</h2>
        {note && <p className="text-xs text-muted-foreground">{note}</p>}
      </div>}
      {tools}
    </header>}
    {children}
  </section>;
}

export function EmptyRow({ title, hint, action }: { title: ReactNode; hint?: ReactNode; action?: ReactNode }) {
  return <div className="px-4 py-10 text-center text-sm">
    <p className="font-semibold">{title}</p>
    {hint && <p className="mt-1 text-muted-foreground">{hint}</p>}
    {action && <div className="mt-4">{action}</div>}
  </div>;
}

/** Intitulé et explication à gauche, champs à droite. */
export function FormSection({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return <section className="grid gap-x-8 gap-y-4 border-b border-border px-4 py-5 last:border-b-0 md:grid-cols-[14rem_minmax(0,1fr)] md:px-5">
    <div><h2 className="text-base">{title}</h2>{hint && <p className="mt-1 text-sm text-muted-foreground">{hint}</p>}</div>
    <div className="min-w-0 max-w-2xl">{children}</div>
  </section>;
}
