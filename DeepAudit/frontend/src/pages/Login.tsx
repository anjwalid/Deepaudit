import AuthLayout from "@/components/layout/AuthLayout";
import { useTranslation } from "react-i18next";
import { useState, FormEvent, useEffect } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "@/shared/context/AuthContext";
import { apiClient, safeReturnTo } from "@/shared/api/serverClient";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { toast } from "sonner";

export default function Login() {
  const { t: translate } = useTranslation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(false);
  const [registrationEnabled, setRegistrationEnabled] = useState(false);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const { login, isAuthenticated } = useAuth();

  const previous = location.state?.from;
  const from = safeReturnTo(new URLSearchParams(location.search).get("returnTo"))
    ?? safeReturnTo(previous && previous.pathname + (previous.search || "") + (previous.hash || ""))
    ?? "/";

  useEffect(() => {
    const controller = new AbortController();
    apiClient.get("/config/defaults", { signal: controller.signal })
      .then(({ data }) => setRegistrationEnabled(data.publicRegistrationEnabled !== false))
      .catch(() => {});
    const savedEmail = localStorage.getItem("remembered_email");
    if (savedEmail) {
      setEmail(savedEmail);
      setRememberMe(true);
    }
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (isAuthenticated && !loading) {
      navigate(from, { replace: true });
    }
  }, [isAuthenticated, navigate, from, loading]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      const formData = new URLSearchParams();
      formData.append("username", email);
      formData.append("password", password);

      const response = await apiClient.post("/auth/login", formData, {
        headers: {
          "Content-Type": "application/x-www-form-urlencoded",
        },
      });

      if (rememberMe) {
        localStorage.setItem("remembered_email", email);
      } else {
        localStorage.removeItem("remembered_email");
      }

      try {
        await login(response.data.access_token, rememberMe);
      } catch {
        toast.error(translate("auth:couldNotLoadAccount"));
        return;
      }
      toast.success(translate("auth:signedIn"));
    } catch (error: any) {
      const detail = error.response?.data?.detail;
      if (Array.isArray(detail)) {
        const messages = detail.map((err: any) => err.msg || err.message || JSON.stringify(err)).join('; ');
        toast.error(messages || translate("auth:signInFailed"));
      } else if (detail && typeof detail === 'object') {
        toast.error(detail.msg || detail.message || JSON.stringify(detail));
      } else {
        toast.error(detail || translate("auth:signInFailedCheckYourEmailAndPassword"));
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout title={translate("auth:signIn")}>
      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        <div className="space-y-1.5">
          <Label htmlFor="email">{translate("auth:emailAddress")}</Label>
          <Input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="password">{translate("auth:password")}</Label>
          <Input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </div>
        <div className="flex items-center gap-2">
          <Checkbox id="remember" checked={rememberMe} onCheckedChange={(checked) => setRememberMe(checked as boolean)} />
          <Label htmlFor="remember" className="cursor-pointer font-normal">{translate("auth:rememberMe")}</Label>
        </div>
        <Button type="submit" className="w-full" disabled={loading}>
          {translate(loading ? "auth:verifying" : "auth:signIn")}
        </Button>
      </form>
      {registrationEnabled && <p className="mt-5 border-t border-border pt-4 text-sm text-muted-foreground">
        {translate("auth:noAccountYet")}{" "}
        <Link to="/register" className="font-semibold text-primary underline-offset-2 hover:underline">{translate("auth:registerNow")}</Link>
      </p>}
    </AuthLayout>
  );
}
