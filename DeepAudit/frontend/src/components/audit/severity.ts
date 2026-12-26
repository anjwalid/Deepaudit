// Noms écrits en entier : Tailwind ne garde que les classes qu'il lit dans le code.
const classes: Record<string, string> = { critical: "sev-critical", high: "sev-high", medium: "sev-medium", low: "sev-low" };

export const severityClass = (value?: string | null) => classes[value ?? ""] ?? classes.low;
