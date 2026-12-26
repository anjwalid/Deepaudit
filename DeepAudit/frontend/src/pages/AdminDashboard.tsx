import { Users } from "lucide-react";
import { useTranslation } from "react-i18next";
import { UserManagement } from "@/components/admin/UserManagement";

export default function AdminDashboard() {
  const { t } = useTranslation();
  return (
    <div className="space-y-4 p-3 md:p-4">
      <div className="relative z-10 space-y-6">
        <UserManagement />
      </div>
    </div>
  );
}
