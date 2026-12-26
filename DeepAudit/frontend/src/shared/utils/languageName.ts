const NAMES: Record<string, string> = {
  javascript: "JavaScript", typescript: "TypeScript", cpp: "C/C++", csharp: "C#", php: "PHP",
  sql: "SQL", html: "HTML", json: "JSON", xml: "XML", yaml: "YAML", toml: "TOML",
};

/** Nom affichable d'un langage, vide s'il n'a pas été reconnu. */
export const languageName = (language: string) =>
  !language || language === "text" || language === "auto" ? "" : NAMES[language] ?? language.charAt(0).toUpperCase() + language.slice(1);
