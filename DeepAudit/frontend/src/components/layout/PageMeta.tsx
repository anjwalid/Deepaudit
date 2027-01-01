import { useTranslation } from "react-i18next";
import { Helmet, HelmetProvider } from "react-helmet-async";
import { ReactNode } from "react";
import { defaultLogo, useBranding } from "@/shared/context/BrandingContext";

interface PageMetaProps {
  title?: string;
  titleKey?: string;
  description?: string;
  keywords?: string;
  image?: string;
  url?: string;
}

interface AppWrapperProps {
  children: ReactNode;
}

export function AppWrapper({ children }: AppWrapperProps) {
  return (
    <HelmetProvider>
      {children}
    </HelmetProvider>
  );
}

export default function PageMeta({
  title, titleKey,
  description,
  keywords,
  image = "/images/logo.png",
  url = window.location.href
}: PageMetaProps) {
  const { t } = useTranslation();
  const { branding } = useBranding();
  const pageTitle = titleKey ? t(titleKey) : title;
  const tabName = branding.tab_name || branding.name;
  const fullTitle = pageTitle && pageTitle !== tabName ? `${pageTitle} - ${tabName}` : tabName;
  description ??= t("common:aiPoweredCodeAuditingForSecurityPerformanceAndCode");
  keywords ??= t("common:codeAuditCodeQualityAiAnalysisSecurityTestingPerformance");

  return (
    <Helmet>
      {/* 基本信息 */}
      <title>{fullTitle}</title>
      <meta name="description" content={description} />
      <meta name="keywords" content={keywords} />

      {/* Open Graph */}
      <meta property="og:title" content={fullTitle} />
      <meta property="og:description" content={description} />
      <meta property="og:image" content={image} />
      <meta property="og:url" content={url} />
      <meta property="og:type" content="website" />
      <meta property="og:site_name" content={branding.name} />

      {/* Twitter Card */}
      <meta name="twitter:card" content="summary_large_image" />
      <meta name="twitter:title" content={fullTitle} />
      <meta name="twitter:description" content={description} />
      <meta name="twitter:image" content={image} />

      {/* 其他 */}
      <meta name="robots" content="index, follow" />
      <meta name="author" content={branding.name} />
      <link rel="icon" type="image/png" href={branding.icon ?? branding.logo ?? defaultLogo} />
      <link rel="canonical" href={url} />
    </Helmet>
  );
}