import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { getBranding, type Branding } from "@/shared/api/administration";

export const defaultBranding: Branding = { name: "DeepAudit", show_name: true, logo: null };
export const defaultLogo = "/logo_deepaudit.png";
const cacheKey = "branding";

// La dernière identité connue évite de voir l'ancien logo pendant le chargement.
function cached(): Branding {
  try {
    const value = JSON.parse(localStorage.getItem(cacheKey) ?? "null");
    return typeof value?.name === "string" ? { ...defaultBranding, ...value } : defaultBranding;
  } catch {
    return defaultBranding;
  }
}

const Context = createContext<{ branding: Branding; setBranding: (value: Branding) => void }>({
  branding: defaultBranding, setBranding: () => {},
});

export function BrandingProvider({ children }: { children: ReactNode }) {
  const [branding, setState] = useState(cached);
  const setBranding = (value: Branding) => {
    setState(value);
    try { localStorage.setItem(cacheKey, JSON.stringify(value)); } catch { /* stockage indisponible ou plein */ }
  };
  useEffect(() => {
    let active = true;
    getBranding().then(value => { if (active) setBranding(value); }).catch(() => {});
    return () => { active = false; };
  }, []);
  return <Context.Provider value={{ branding, setBranding }}>{children}</Context.Provider>;
}

export const useBranding = () => useContext(Context);
