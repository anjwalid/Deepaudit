import { useTranslation } from "react-i18next";
import { BrandingSettings } from "@/components/system/BrandingSettings";
import { DatabaseManager } from "@/components/database/DatabaseManager";
import { SystemConfig } from "@/components/system/SystemConfig";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/shared/context/AuthContext";

export default function SettingsPage() {
  const { t } = useTranslation();
  const { isAdmin } = useAuth();
  return <Tabs defaultValue="config" className="gap-4 p-3 md:p-4">
    <TabsList className="w-full justify-start">
      <TabsTrigger value="config">{t("system:modelAndRepository")}</TabsTrigger>
      <TabsTrigger value="data">{t("system:personalData")}</TabsTrigger>
      {isAdmin && <TabsTrigger value="branding">{t("system:branding")}</TabsTrigger>}
    </TabsList>
    <TabsContent value="config" className="flex-col gap-6 data-[state=active]:flex"><SystemConfig /></TabsContent>
    <TabsContent value="data" className="space-y-6"><DatabaseManager /></TabsContent>
    {isAdmin && <TabsContent value="branding"><BrandingSettings /></TabsContent>}
  </Tabs>;
}
