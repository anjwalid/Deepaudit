import i18n from "i18next";
import LanguageDetector from "i18next-browser-languagedetector";
import { initReactI18next } from "react-i18next";
import fr from "./locales/fr";
import en from "./locales/en";

export const resources = { fr, en };

export function uiLocale() {
  return i18n.resolvedLanguage === "en" ? "en-US" : "fr-FR";
}

function syncDocumentLanguage() {
  if (typeof document !== "undefined") {
    document.documentElement.lang = i18n.resolvedLanguage === "en" ? "en" : "fr";
  }
}

i18n.on("languageChanged", syncDocumentLanguage);
void i18n.use(LanguageDetector).use(initReactI18next).init({
  resources,
  supportedLngs: ["fr", "en"],
  load: "languageOnly",
  fallbackLng: "fr",
  defaultNS: "common",
  ns: Object.keys(fr),
  initImmediate: false,
  detection: {
    order: ["localStorage", "navigator"],
    lookupLocalStorage: "deepaudit_ui_lang",
    caches: ["localStorage"],
  },
  interpolation: { escapeValue: false },
}, syncDocumentLanguage);

export default i18n;
