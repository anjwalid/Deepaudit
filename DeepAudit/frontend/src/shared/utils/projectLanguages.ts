import type { CreateProjectForm, Project } from "@/shared/types";

export interface LanguageReport {
  names: string[];
  languages: { name: string; type: "programming" | "markup" | "data" | "prose"; files: number }[];
  unrecognized: string[];
  unrecognized_count: number;
  binary: number;
  empty: number;
  ignored: number;
  total: number;
}

export const projectLanguages = (project: Pick<Project, "programming_languages">): string[] =>
  JSON.parse(project.programming_languages || "[]");

export const languageReport = (project: Pick<Project, "language_report">): LanguageReport | null =>
  project.language_report ? JSON.parse(project.language_report) : null;

/** Champs du formulaire pour un projet existant. */
export const languageFields = (project: Project): Pick<CreateProjectForm, "programming_languages" | "languages_manual"> => ({
  languages_manual: !!project.languages_manual,
  programming_languages: projectLanguages(project),
});

/** En automatique, la liste n'est pas envoyée : le serveur garde celle qu'il a détectée. */
export const languageUpdate = ({ programming_languages, languages_manual, ...form }: CreateProjectForm, project: Project | null) =>
  languages_manual ? { ...form, programming_languages, languages_manual }
    : project?.languages_manual ? { ...form, languages_manual: false } : form;
