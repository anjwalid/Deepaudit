import { uiLocale } from "@/i18n";
import { FormSection } from "@/components/layout/Panel";
import { useTranslation } from "react-i18next";
import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { LogOut } from "lucide-react";
import { apiClient } from "@/shared/api/serverClient";
import { useAuth } from "@/shared/context/AuthContext";
import { toast } from "sonner";

export default function Account() {
  const { t: translate } = useTranslation();
  const navigate = useNavigate();
  const { logout, user: profile, isAdmin, refreshUser } = useAuth();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [showLogoutDialog, setShowLogoutDialog] = useState(false);
  const [form, setForm] = useState({
    full_name: "",
    phone: "",
    github_username: "",
    gitlab_username: "",
  });
  const [passwordForm, setPasswordForm] = useState({
    current_password: "",
    new_password: "",
    confirm_password: "",
  });
  const [changingPassword, setChangingPassword] = useState(false);

  useEffect(() => {
    void refreshUser()
      .catch(() => toast.error(translate("auth:couldNotLoadAccount")))
      .finally(() => setLoading(false));
  }, [refreshUser]);

  useEffect(() => {
    if (profile) setForm({
      full_name: profile.full_name || "",
      phone: profile.phone || "",
      github_username: profile.github_username || "",
      gitlab_username: profile.gitlab_username || "",
    });
  }, [profile]);

  const handleSave = async () => {
    try {
      setSaving(true);
      await apiClient.put('/users/me', form);
      await refreshUser().catch(() => toast.error(translate("auth:couldNotLoadAccount")));
      toast.success(translate("auth:accountUpdated"));
    } catch (error) {
      console.error('Failed to update profile:', error);
      toast.error(translate("common:updateFailed"));
    } finally {
      setSaving(false);
    }
  };

  const handleChangePassword = async () => {
    if (!passwordForm.new_password || !passwordForm.confirm_password) {
      toast.error(translate("auth:enterANewPassword"));
      return;
    }
    if (passwordForm.new_password !== passwordForm.confirm_password) {
      toast.error(translate("auth:passwordsDoNotMatch"));
      return;
    }
    if (passwordForm.new_password.length < 6) {
      toast.error(translate("auth:useAtLeast6Characters"));
      return;
    }

    try {
      setChangingPassword(true);
      await apiClient.put('/users/me', { password: passwordForm.new_password });
      toast.success(translate("auth:passwordUpdated"));
      logout();
      navigate("/login", { replace: true });
    } catch (error) {
      console.error('Failed to change password:', error);
      toast.error(translate("auth:couldNotUpdatePassword"));
    } finally {
      setChangingPassword(false);
    }
  };

  const formatDate = (dateString?: string) => {
    if (!dateString) return "-";
    return new Date(dateString).toLocaleDateString(uiLocale(), {
      year: 'numeric',
      month: 'long',
      day: 'numeric'
    });
  };

  const handleLogout = () => {
    logout();
    toast.success(translate("auth:signedOut"));
    navigate('/login');
  };

  const handleSwitchAccount = () => {
    logout();
    navigate('/login');
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen cyber-bg-elevated">
        <div className="text-center space-y-4">
          <div className="loading-spinner mx-auto" />
          <p className="text-muted-foreground text-sm">{translate("common:loading")}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4 p-3 md:p-4">

      <div className="border border-border bg-card">
        <FormSection title={translate("common:profileDetails")} hint={`${translate(isAdmin ? "auth:administrator" : "auth:member")}. ${translate("auth:registered")} ${formatDate(profile?.created_at)}`}>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="email">{translate("auth:email")}</Label>
              <Input id="email" type="text" value={profile?.email || ""} disabled  />
              <p className="text-xs text-muted-foreground">{translate("auth:emailAddressCannotBeChanged")}</p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="full_name">{translate("auth:name")}</Label>
              <Input id="full_name" type="text" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} placeholder={translate("auth:enterName")} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="phone">{translate("auth:phoneNumber")}</Label>
              <Input id="phone" type="text" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder={translate("auth:enterPhoneNumber")} />
            </div>
          </div>
        </FormSection>
        <FormSection title={translate("auth:codeHostingAccounts")} hint={translate("auth:hostingHint")}>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="github">{translate("auth:githubUsername")}</Label>
              <Input id="github" type="text" value={form.github_username} onChange={(e) => setForm({ ...form, github_username: e.target.value })}  />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="gitlab">{translate("auth:gitlabUsername")}</Label>
              <Input id="gitlab" type="text" value={form.gitlab_username} onChange={(e) => setForm({ ...form, gitlab_username: e.target.value })}  />
            </div>
          </div>
          <Button onClick={handleSave} disabled={saving} className="mt-5">{translate(saving ? "auth:saving" : "common:saveChanges")}</Button>
        </FormSection>
        <FormSection title={translate("auth:changePassword")} hint={translate("auth:passwordHint")}>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="new_password">{translate("auth:newPassword")}</Label>
              <Input id="new_password" type="password" value={passwordForm.new_password} autoComplete="new-password" onChange={(e) => setPasswordForm({ ...passwordForm, new_password: e.target.value })}  />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="confirm_password">{translate("auth:confirmPassword")}</Label>
              <Input id="confirm_password" type="password" value={passwordForm.confirm_password} autoComplete="new-password" onChange={(e) => setPasswordForm({ ...passwordForm, confirm_password: e.target.value })}  />
            </div>
          </div>
          <Button variant="outline" onClick={handleChangePassword} disabled={changingPassword} className="mt-5">{translate(changingPassword ? "auth:updating" : "auth:updatePassword")}</Button>
        </FormSection>
        <FormSection title={translate("auth:session")} hint={translate("auth:sessionHint")}>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => setShowLogoutDialog(true)}>{translate("auth:signOut")}</Button>
            <Button variant="ghost" onClick={handleSwitchAccount}>{translate("auth:switchAccount")}</Button>
          </div>
        </FormSection>
      </div>

      {/* Logout Confirmation Dialog */}
      <AlertDialog open={showLogoutDialog} onOpenChange={setShowLogoutDialog}>
        <AlertDialogContent className="cyber-card border-rose-500/30 cyber-dialog">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-lg font-semibold text-foreground flex items-center gap-2">
              <LogOut className="w-5 h-5 text-rose-700 dark:text-rose-400" />
              {translate("auth:confirmSignOutTitle")}
            </AlertDialogTitle>
            <AlertDialogDescription className="text-muted-foreground">
              {translate("auth:signInAgainToAccessYourAccount")}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="cyber-btn-outline">
              {translate("common:cancel")}
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={handleLogout}
              className="bg-rose-500/15 hover:bg-rose-500/25 text-rose-700 dark:text-rose-400 border border-rose-500/40 dark:border-rose-500/30 font-semibold"
            >
              {translate("auth:confirmSignOut")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
