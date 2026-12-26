import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import "@/i18n";
import type { CreateProjectForm, Project } from "@/shared/types";
import { languageUpdate } from "@/shared/utils/projectLanguages";
import { LanguageField } from "../LanguageField";
import { LanguagePanel } from "../LanguagePanel";

const project = (extra: Partial<Project>) => ({ id: "p", programming_languages: '["Go"]', ...extra }) as Project;

it("shows where every file went, including the unrecognized ones", () => {
  render(<LanguagePanel project={project({ language_report: JSON.stringify({
    names: ["Go"], languages: [{ name: "Go", type: "programming", files: 7 }, { name: "JSON", type: "data", files: 2 }],
    unrecognized: ["a.sentinel"], unrecognized_count: 3, binary: 1, empty: 0, ignored: 4, total: 17,
  }) })} />);
  expect(screen.getByText("17 fichiers au total")).toBeInTheDocument();
  expect(screen.getByText("Données et documentation (2)")).toBeInTheDocument();
  expect(screen.getByText("Fichiers non reconnus (3)")).toBeInTheDocument();
  expect(screen.getByText("a.sentinel")).toBeInTheDocument();
  expect(screen.getByText("et 2 autres")).toBeInTheDocument();
  expect(screen.getByText("1 binaires, 4 dans les dépendances ou les dossiers générés")).toBeInTheDocument();
});

it("lets the list be corrected by hand", async () => {
  const user = userEvent.setup();
  let form: CreateProjectForm = { name: "x", programming_languages: ["Go"], languages_manual: false };
  function Host() {
    const [value, setValue] = useState(form);
    form = value;
    return <LanguageField value={value} onChange={next => setValue({ ...value, ...next })} />;
  }
  render(<Host />);
  expect(languageUpdate(form, project({}))).toEqual({ name: "x" });
  await user.click(screen.getByLabelText("Choisir moi-même"));
  await user.type(screen.getByLabelText("Ajouter un langage"), "python{Enter}");
  await user.click(screen.getByRole("button", { name: "Retirer Go" }));
  expect(languageUpdate(form, project({}))).toEqual({ name: "x", programming_languages: ["Python"], languages_manual: true });
  await user.click(screen.getByLabelText("Détection automatique"));
  expect(languageUpdate(form, project({ languages_manual: true }))).toEqual({ name: "x", languages_manual: false });
});
