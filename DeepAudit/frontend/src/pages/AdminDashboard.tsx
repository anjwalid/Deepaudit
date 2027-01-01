import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { AdminJournal } from "@/components/admin/AdminJournal";
import { ModelAdmin } from "@/components/admin/model/ModelAdmin";
import { BrandingSettings } from "@/components/system/BrandingSettings";
import { UserManagement } from "@/components/admin/UserManagement";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

const tabs = ["users", "model", "branding", "journal"] as const;

export default function AdminDashboard() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  return <Tabs value={tabs.find(tab => tab === params.get("tab")) ?? "users"} onValueChange={tab => setParams({ tab }, { replace: true })} className="gap-4 p-3 md:p-4">
    <TabsList className="w-full justify-start">
      <TabsTrigger value="users">{t("auth:users")}</TabsTrigger>
      <TabsTrigger value="model">{t("aiModel:tab")}</TabsTrigger>
      <TabsTrigger value="branding">{t("system:branding")}</TabsTrigger>
      <TabsTrigger value="journal">{t("auth:journal")}</TabsTrigger>
    </TabsList>
    <TabsContent value="users" className="space-y-4"><UserManagement /></TabsContent>
    <TabsContent value="model"><ModelAdmin /></TabsContent>
    <TabsContent value="branding"><BrandingSettings /></TabsContent>
    <TabsContent value="journal"><AdminJournal /></TabsContent>
  </Tabs>;
}
