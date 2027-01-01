import AuthLayout from "@/components/layout/AuthLayout";
import { useTranslation } from "react-i18next";
import { useEffect, useState } from 'react';
import { Link, useNavigate } from "react-router-dom";
import { apiClient } from '@/shared/api/serverClient';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { toast } from 'sonner';

export default function Register() {
  const { t: translate } = useTranslation();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    // Inscription fermée : le formulaire ne servirait à rien.
    void apiClient.get('/config/defaults')
      .then(({ data }) => { if (data.publicRegistrationEnabled === false) navigate('/login', { replace: true }); })
      .catch(() => undefined);
  }, [navigate]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await apiClient.post('/auth/register', {
        email,
        password,
        full_name: fullName,
      });
      toast.success(translate("auth:accountCreatedSignInToContinue"));
      navigate('/login');
    } catch (error: any) {
      const detail = error.response?.data?.detail;
      if (Array.isArray(detail)) {
        const messages = detail.map((err: any) => err.msg || err.message || JSON.stringify(err)).join('; ');
        toast.error(messages || translate("auth:registrationFailed"));
      } else if (typeof detail === 'object') {
        toast.error(detail.msg || detail.message || JSON.stringify(detail));
      } else {
        toast.error(detail || translate("auth:registrationFailed"));
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout title={translate("common:uiCreateNewAccount")}>
      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        <div className="space-y-1.5">
          <Label htmlFor="fullName">{translate("auth:name")}</Label>
          <Input id="fullName" type="text" autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} required />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="email">{translate("auth:emailAddress")}</Label>
          <Input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="password">{translate("auth:password")}</Label>
          <Input id="password" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </div>
        <Button type="submit" className="w-full" disabled={loading}>
          {translate(loading ? "auth:registering" : "auth:register")}
        </Button>
      </form>
      <p className="mt-5 border-t border-border pt-4 text-sm text-muted-foreground">
        {translate("auth:alreadyHaveAnAccount")}{" "}
        <Link to="/login" className="font-semibold text-primary underline-offset-2 hover:underline">{translate("auth:existingAccountSignIn")}</Link>
      </p>
    </AuthLayout>
  );
}
