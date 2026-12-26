import { useId, useState } from "react";
import { X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { CreateProjectForm } from "@/shared/types";

const COMMON = ["Assembly", "Batchfile", "C", "C#", "C++", "CMake", "COBOL", "CSS", "Clojure", "Dart", "Dockerfile", "Elixir", "Erlang",
  "Go", "Groovy", "HCL", "HTML", "Haskell", "Java", "JavaScript", "Julia", "Kotlin", "Lua", "Makefile", "Objective-C", "PHP", "Perl",
  "PowerShell", "Python", "R", "Ruby", "Rust", "SCSS", "SQL", "Scala", "Shell", "Solidity", "Svelte", "Swift", "TypeScript",
  "Visual Basic .NET", "Vue", "YAML", "Zig"];

/** Détection automatique, ou liste corrigée à la main : elle reste alors prioritaire. */
export function LanguageField({ value, onChange }: {
  value: Pick<CreateProjectForm, "programming_languages" | "languages_manual">;
  onChange: (value: Pick<CreateProjectForm, "programming_languages" | "languages_manual">) => void;
}) {
  const { t: translate } = useTranslation();
  const id = useId();
  const [draft, setDraft] = useState("");
  const manual = !!value.languages_manual;
  const languages = value.programming_languages ?? [];
  const add = () => {
    const typed = draft.trim().slice(0, 60);
    const name = COMMON.find(item => item.toLowerCase() === typed.toLowerCase()) ?? typed;
    if (name && !languages.includes(name)) onChange({ languages_manual: true, programming_languages: [...languages, name] });
    setDraft("");
  };
  return <fieldset className="space-y-2 text-sm">
    <legend className="mb-2 font-semibold">{translate("projects:languages")}</legend>
    <div className="flex flex-wrap gap-x-6 gap-y-2">
      {[false, true].map(choice => <label key={String(choice)} className="flex cursor-pointer items-center gap-2">
        <input type="radio" name={id} className="accent-primary" checked={manual === choice}
          onChange={() => onChange({ languages_manual: choice, programming_languages: languages })} />
        {translate(choice ? "projects:languagesByHand" : "audit:autoDetect")}
      </label>)}
    </div>
    {manual ? <>
      {languages.length > 0 && <ul className="flex flex-wrap gap-1.5">
        {languages.map(name => <li key={name} className="flex items-center gap-1 border border-border bg-muted py-0.5 pl-2 pr-0.5">
          {name}
          <button type="button" className="p-1 text-muted-foreground hover:text-foreground" aria-label={translate("projects:removeLanguage", { name })}
            onClick={() => onChange({ languages_manual: true, programming_languages: languages.filter(item => item !== name) })}><X className="h-3.5 w-3.5" /></button>
        </li>)}
      </ul>}
      <div className="flex max-w-sm gap-2">
        <Label htmlFor={`${id}-add`} className="sr-only">{translate("projects:addLanguage")}</Label>
        <Input id={`${id}-add`} list={`${id}-list`} value={draft} placeholder={translate("projects:addLanguage")} onChange={event => setDraft(event.target.value)}
          onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); add(); } }} />
        <datalist id={`${id}-list`}>{COMMON.map(name => <option key={name} value={name} />)}</datalist>
        <Button type="button" variant="outline" disabled={!draft.trim()} onClick={add}>{translate("projects:add")}</Button>
      </div>
      <p className="text-xs text-muted-foreground">{translate("projects:languagesByHandHint")}</p>
    </> : <p className="text-muted-foreground">{languages.join(", ") || translate("projects:languagesPending")}</p>}
  </fieldset>;
}
