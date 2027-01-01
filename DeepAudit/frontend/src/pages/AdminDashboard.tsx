import { useTranslation } from "react-i18next";
import { AdminJournal } from "@/components/admin/AdminJournal";
import { BrandingSettings } from "@/components/system/BrandingSettings";
import { UserManagement } from "@/components/admin/UserManagement";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export default function AdminDashboard() {
  const { t } = useTranslation();
  return <Tabs defaultValue="users" className="gap-4 p-3 md:p-4">
    <TabsList className="w-full justify-start">
      <TabsTrigger value="users">{t("auth:users")}</TabsTrigger>
      <TabsTrigger value="branding">{t("system:branding")}</TabsTrigger>
      <TabsTrigger value="journal">{t("auth:journal")}</TabsTrigger>
    </TabsList>
    <TabsContent value="users" className="space-y-4"><UserManagement /></TabsContent>
    <TabsContent value="branding"><BrandingSettings /></TabsContent>
    <TabsContent value="journal"><AdminJournal /></TabsContent>
  </Tabs>;
}
