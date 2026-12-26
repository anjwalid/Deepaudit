import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import AuthLayout from "@/components/layout/AuthLayout";
import PageMeta from "@/components/layout/PageMeta";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  const { t } = useTranslation();
  return <>
    <PageMeta title={t("common:pageNotFound")} description="" />
    <AuthLayout title={t("common:pageNotFound")}>
      <p className="text-sm">{t("common:theRequestedPageIsMissingOrHasBeenRemoved")}</p>
      <p className="mt-1 text-sm text-muted-foreground">{t("common:checkTheUrlAndTryAgain")}</p>
      <Button asChild className="mt-5"><Link to="/">{t("common:goToHomePage")}</Link></Button>
    </AuthLayout>
  </>;
}
