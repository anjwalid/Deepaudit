/**
 * Personal Settings Page
 * Cyberpunk Terminal Aesthetic
 */

import { useTranslation } from "react-i18next";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DatabaseManager } from "@/components/database/DatabaseManager";
import { SystemConfig } from "@/components/system/SystemConfig";
import { Settings, Database, Terminal } from "lucide-react";

export default function SettingsPage() {
  const { t: translate } = useTranslation();
  return (
    <div className="space-y-4 p-3 md:p-4">


      {/* Main Content Tabs */}
      <Tabs defaultValue="config" className="w-full relative z-10">
        <TabsList className="grid w-full grid-cols-2 mb-6">
          <TabsTrigger
            value="config"
            className="h-auto min-h-11 whitespace-normal"
          >
            <Settings className="w-4 h-4" />
            {translate("system:modelAndRepository")}
          </TabsTrigger>
          <TabsTrigger
            value="data"
            className="h-auto min-h-11 whitespace-normal"
          >
            <Database className="w-4 h-4" />
            {translate("system:personalData")}
          </TabsTrigger>
        </TabsList>

        {/* System Config */}
        <TabsContent value="config" className="data-[state=active]:flex flex-col gap-6">
          <SystemConfig />
        </TabsContent>

        {/* Data Management */}
        <TabsContent value="data" className="space-y-6">
          <DatabaseManager />
        </TabsContent>
      </Tabs>
    </div>
  );
}
