import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import type { AxiosError } from "axios";
import { ChevronLeft, ChevronRight, Download, Plus } from "lucide-react";
import { toast } from "sonner";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { uiLocale } from "@/i18n";
import { createUser, deleteUser, getUsers, toggleUserStatus, updateUser, type UserPage } from "@/shared/api/users";
import { downloadBlob } from "@/shared/utils/utils";
import { UserDetails } from "./UserDetails";
import { useAuth } from "@/shared/context/AuthContext";
import { DEFAULT_CONFIG } from "@/shared/constants";
import { useDebounce } from "@/shared/hooks/useDebounce";
import type { UserRecord } from "@/shared/types";

const pageSize = 20;
const roles = { admin: "auth:administrator", member: "auth:member" };
type Editor = { kind: "create"; target?: never } | { kind: "edit" | "password"; target: UserRecord };
type Action = Editor | { kind: "toggle"; target: UserRecord } | { kind: "delete"; target: UserRecord } | { kind: "bulk"; target?: never; enable: boolean };

// Un tableur exécuterait une cellule qui commence par l'un de ces signes.
const csvCell = (value: unknown) => {
  const text = String(value ?? "");
  return `"${(/^[=+\-@\t\r]/.test(text) ? `'${text}` : text).replace(/"/g, '""')}"`;
};

function RoleSelect({ value, onChange, disabled, filter }: {
  value: string; onChange: (value: string) => void; disabled?: boolean; filter?: boolean;
}) {
  const { t } = useTranslation();
  return <Select value={value} onValueChange={onChange} disabled={disabled}>
    <SelectTrigger className="cyber-input" aria-label={t("auth:userRole")}><SelectValue /></SelectTrigger>
    <SelectContent className="cyber-dialog">
      {filter && <SelectItem value="all">{t("auth:allRoles")}</SelectItem>}
      {Object.entries(roles).map(([role, key]) => <SelectItem key={role} value={role}>{t(key)}</SelectItem>)}
    </SelectContent>
  </Select>;
}

function UserSummary({ version }: { version: number }) {
  const { t } = useTranslation();
  const [totals, setTotals] = useState<number[]>([]);
  useEffect(() => {
    let active = true;
    // Counts are global, independent of the filters and the current page.
    void Promise.all([getUsers({ limit: 1 }), getUsers({ role: "admin", limit: 1 }), getUsers({ is_active: false, limit: 1 })])
      .then(pages => { if (active) setTotals(pages.map(page => page.total)); })
      .catch(() => { if (active) setTotals([]); });
    return () => { active = false; };
  }, [version]);

  return <dl className="grid gap-px border border-border bg-border sm:grid-cols-3">
    {["auth:totalUsers", "auth:admins", "auth:disabledUsers"].map((label, index) => <div key={label} className="bg-card px-4 py-3">
      <dt className="stat-label">{t(label)}</dt>
      <dd className="stat-value">{totals[index] ?? "—"}</dd>
    </div>)}
  </dl>;
}

export function UserManagement() {
  const { t } = useTranslation();
  const { user, refreshUser, logout } = useAuth();
  const [action, setAction] = useState<Action | null>(null);
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const search = useDebounce(query.trim(), DEFAULT_CONFIG.DEBOUNCE_DELAY);
  const [role, setRole] = useState("all");
  const [status, setStatus] = useState("all");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<UserPage | null>(null);
  const [failed, setFailed] = useState(false);
  const [version, setVersion] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [openId, setOpenId] = useState<string | null>(null);
  const reload = () => { setSelected([]); setVersion(v => v + 1); };

  const filters = {
    search: search || undefined,
    role: role === "admin" || role === "member" ? role : undefined,
    is_active: status === "all" ? undefined : status === "active",
  } as const;

  useEffect(() => { setSelected([]); }, [page, role, status, search]);

  useEffect(() => {
    setFailed(false);
    setResult(null);
    if (query.trim() !== search) return;
    let active = true;
    void getUsers({
      ...filters, skip: (page - 1) * pageSize, limit: pageSize,
    }).then(data => {
      if (!active) return;
      const lastPage = Math.max(1, Math.ceil(data.total / pageSize));
      if (page > lastPage) setPage(lastPage);
      else setResult(data);
    }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [page, role, status, search, query, version]);

  const close = () => { if (!busy) setAction(null); };
  const save: DialogProps["save"] = async (request, message, onConflict) => {
    if (busy || !action) return;
    setBusy(true);
    try {
      await request();
      toast.success(t(message));
      setAction(null);
      if (action.kind === "create") setPage(1);
      if (action.target?.id === user?.id && action.kind === "password") {
        logout();
        return;
      }
      if (action.target?.id === user?.id && action.kind === "edit") {
        void refreshUser().catch(() => toast.error(t("auth:couldNotLoadAccount")));
      }
      reload();
    } catch (error) {
      const response = (error as AxiosError<{ detail?: string }>).response;
      if (response?.status === 409 && onConflict) return onConflict();
      const detail = response?.data?.detail;
      toast.error(typeof detail === "string" ? detail : t("auth:userActionFailed"));
    } finally {
      setBusy(false);
    }
  };

  async function changeSelected(enable: boolean) {
    if (busy) return;
    setBusy(true);
    let done = 0;
    let reason = "";
    for (const id of selected) {
      try {
        await updateUser(id, { is_active: enable });
        done += 1;
      } catch (error) {
        const detail = (error as AxiosError<{ detail?: string }>).response?.data?.detail;
        if (typeof detail === "string") reason = detail;
      }
    }
    if (done === selected.length) toast.success(t("auth:bulkDone", { count: done }));
    else toast.error([t("auth:bulkPartial", { done, total: selected.length }), reason].filter(Boolean).join(" "));
    setBusy(false);
    setAction(null);
    reload();
  }

  async function exportCsv() {
    if (busy) return;
    setBusy(true);
    try {
      const all: UserRecord[] = [];
      while (true) {
        const { users, total } = await getUsers({ ...filters, skip: all.length, limit: 100 });
        all.push(...users);
        if (all.length >= total || !users.length) break;
      }
      const header = ["auth:name", "auth:email", "auth:userRole", "common:uiStatus", "auth:lastLogin", "common:created"].map(key => t(key));
      const lines = all.map(item => [item.full_name, item.email, t(roles[item.role]), t(item.is_active ? "auth:active" : "auth:disabled"), item.last_login_at ?? "", item.created_at]);
      downloadBlob(new Blob(["\ufeff" + [header, ...lines].map(line => line.map(csvCell).join(";")).join("\r\n")], { type: "text/csv;charset=utf-8" }), "utilisateurs.csv");
    } catch {
      toast.error(t("auth:usersLoadFailed"));
    } finally {
      setBusy(false);
    }
  }

  const selectable = (result?.users ?? []).filter(item => item.id !== user?.id).map(item => item.id);
  const opened = result?.users.find(item => item.id === openId);
  const totalPages = Math.ceil((result?.total ?? 0) / pageSize);
  const dialogProps = { busy, close, save };
  return <>
    <UserSummary version={version} />
    <div className={opened ? "grid gap-4 xl:grid-cols-[minmax(0,1fr)_21rem]" : undefined}>
    <section className="cyber-card min-w-0 p-0">
      <div className="cyber-card-header flex-wrap">
        <Input type="search" className="cyber-input min-w-48 flex-1" placeholder={t("auth:searchUsers")}
          aria-label={t("auth:searchUsers")} value={query} onChange={e => { setQuery(e.target.value); setPage(1); }} />
        <div className="w-44 max-sm:flex-1">
          <RoleSelect filter value={role} onChange={value => { setRole(value); setPage(1); }} />
        </div>
        <Select value={status} onValueChange={value => { setStatus(value); setPage(1); }}>
          <SelectTrigger aria-label={t("common:uiStatus")} className="cyber-input w-40 max-sm:flex-1"><SelectValue /></SelectTrigger>
          <SelectContent className="cyber-dialog">
            <SelectItem value="all">{t("auth:allStatuses")}</SelectItem>
            <SelectItem value="active">{t("auth:active")}</SelectItem>
            <SelectItem value="disabled">{t("auth:disabled")}</SelectItem>
          </SelectContent>
        </Select>
        <Button variant="outline" disabled={busy || !result?.total} onClick={() => void exportCsv()}><Download />{t("auth:exportCsv")}</Button>
        <Button className="cyber-btn-primary" onClick={() => setAction({ kind: "create" })}>
          <Plus />{t("auth:createUser")}
        </Button>
      </div>
      {selected.length > 0 && <div className="flex flex-wrap items-center gap-2 border-b border-border bg-muted px-4 py-2 text-sm">
        <span role="status" className="mr-auto font-semibold">{t("auth:selectedCount", { count: selected.length })}</span>
        <Button size="sm" variant="outline" onClick={() => setAction({ kind: "bulk", enable: true })}>{t("auth:enableSelected")}</Button>
        <Button size="sm" variant="outline" onClick={() => setAction({ kind: "bulk", enable: false })}>{t("auth:disableSelected")}</Button>
      </div>}
      {failed ? <div role="alert" className="flex items-center justify-center gap-3 p-6">
        {t("auth:usersLoadFailed")}<Button variant="outline" onClick={reload}>{t("common:retry")}</Button>
      </div> : !result?.users.length ? <p role="status" className="p-8 text-center text-muted-foreground">
        {result ? t("auth:noUsers") : t("common:loading")}
      </p> : <div className="overflow-x-auto">
        <table className="cyber-table">
          <thead><tr>
            <th scope="col" className="w-10"><Checkbox aria-label={t("auth:selectAll")} disabled={!selectable.length}
              checked={selectable.length > 0 && selected.length === selectable.length} onCheckedChange={checked => setSelected(checked ? selectable : [])} /></th>
            {["auth:user", "auth:userRole", "common:uiStatus", "auth:lastLogin", "common:created"].map(key => <th scope="col" key={key}>{t(key)}</th>)}
          </tr></thead>
          <tbody>
            {result.users.map(target => {
              const name = target.full_name || target.email;
              const self = target.id === user?.id;
              return <tr key={target.id} className={openId === target.id ? "bg-muted" : undefined}>
                <td><Checkbox aria-label={t("auth:selectUser", { name })} disabled={self} checked={selected.includes(target.id)}
                  onCheckedChange={checked => setSelected(current => checked ? [...current, target.id] : current.filter(id => id !== target.id))} /></td>
                <td className="min-w-52 max-w-80 break-words">
                  <button type="button" aria-expanded={openId === target.id} onClick={() => setOpenId(openId === target.id ? null : target.id)}
                    className="text-left font-semibold text-primary hover:underline">{name}</button>
                  {target.full_name && <div className="text-muted-foreground">{target.email}</div>}
                  {target.phone && <div className="text-muted-foreground">{target.phone}</div>}
                </td>
                <td><Badge className={target.role === "admin" ? "cyber-badge-primary" : "cyber-badge-muted"}>{t(roles[target.role])}</Badge></td>
                <td><Badge className={target.is_active ? "cyber-badge-success" : "cyber-badge-danger"}>{t(target.is_active ? "auth:active" : "auth:disabled")}</Badge></td>
                <td className="whitespace-nowrap text-muted-foreground">{target.last_login_at ? new Date(target.last_login_at).toLocaleString(uiLocale(), { dateStyle: "short", timeStyle: "short" }) : t("auth:neverConnected")}</td>
                <td className="whitespace-nowrap text-muted-foreground">{new Date(target.created_at).toLocaleDateString(uiLocale())}</td>
              </tr>;
            })}
          </tbody>
        </table>
      </div>}
      {totalPages > 1 && <nav aria-label={t("common:uiPagination")} className="flex items-center justify-end gap-3 border-t border-border p-3 text-sm">
        <Button variant="outline" size="icon" aria-label={t("common:uiPrevious")} disabled={page === 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
        {t("projects:pageIndicator", { page, totalPages })}
        <Button variant="outline" size="icon" aria-label={t("common:uiNext")} disabled={page === totalPages} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
      </nav>}
    </section>
    {opened && <UserDetails target={opened} self={opened.id === user?.id} onClose={() => setOpenId(null)} onAction={kind => setAction({ kind, target: opened })} />}
    </div>
    {action && (action.kind === "bulk" ?
      <AlertDialog open onOpenChange={close}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t(action.enable ? "auth:enableSelected" : "auth:disableSelected")}</AlertDialogTitle>
            <AlertDialogDescription>{t(action.enable ? "auth:confirmBulkEnable" : "auth:confirmBulkDisable", { count: selected.length })}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={busy}>{t("common:cancel")}</AlertDialogCancel>
            <AlertDialogAction disabled={busy} onClick={e => { e.preventDefault(); void changeSelected(action.enable); }}>
              {t(action.enable ? "auth:enableSelected" : "auth:disableSelected")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog> : action.kind === "toggle" ?
      <AlertDialog open onOpenChange={close}>
        <AlertDialogContent className="cyber-dialog motion-reduce:animate-none">
          <AlertDialogHeader>
            <AlertDialogTitle>{t(action.target.is_active ? "auth:disableUser" : "auth:enableUser")}</AlertDialogTitle>
            <AlertDialogDescription className="break-words">
              {t(action.target.is_active ? "auth:confirmDisable" : "auth:confirmEnable", { email: action.target.email })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="cyber-btn-outline" disabled={busy}>{t("common:cancel")}</AlertDialogCancel>
            <AlertDialogAction className="cyber-btn-primary" disabled={busy} onClick={e => {
              e.preventDefault();
              void save(() => toggleUserStatus(action.target.id), "common:statusUpdated");
            }}>{t(action.target.is_active ? "auth:disableUser" : "auth:enableUser")}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog> : action.kind === "delete" ?
      <DeleteUserDialog {...dialogProps} target={action.target} disable={() => setAction({ kind: "toggle", target: action.target })} /> :
      <UserEditor {...dialogProps} action={action} self={action.target?.id === user?.id} />
    )}
  </>;
}

interface DialogProps {
  busy: boolean;
  close: () => void;
  save: (request: () => Promise<unknown>, message: string, onConflict?: () => void) => Promise<void>;
}

function UserEditor({ action, self, busy, close, save }: DialogProps & { action: Editor; self: boolean }) {
  const { t } = useTranslation();
  const { kind, target } = action;
  const [role, setRole] = useState(target?.role ?? "member");
  const [active, setActive] = useState(true);
  const [error, setError] = useState("");
  const title = { create: "auth:createUser", edit: "auth:editUser", password: "auth:resetPassword" }[kind];

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password") ?? "");
    if (kind !== "edit" && (Array.from(password.trim()).length < 6 || new TextEncoder().encode(password).length > 72)) {
      setError(t("auth:passwordLimits"));
      return;
    }
    if (kind === "password") {
      if (password !== form.get("confirm")) {
        setError(t("auth:passwordsDoNotMatch"));
        return;
      }
      void save(() => updateUser(target.id, { password }), "auth:passwordUpdated");
      return;
    }
    const full_name = String(form.get("name")).trim();
    if (!full_name) {
      setError(t("auth:enterName"));
      return;
    }
    const email = String(form.get("email")).trim();
    const phone = String(form.get("phone")).trim();
    if (kind === "create") {
      void save(() => createUser({ full_name, email, phone: phone || undefined, role, password, is_active: active }), "auth:userCreated");
    } else {
      const changeRole = !self && role !== target.role;
      void save(() => updateUser(target.id, { full_name, email, phone, ...(changeRole && { role }) }), "auth:accountUpdated");
    }
  }

  return <Dialog open onOpenChange={close}>
    <DialogContent className="cyber-dialog max-h-[90dvh] w-[calc(100%-2rem)] overflow-y-auto motion-reduce:animate-none"
      {...(kind !== "password" && { "aria-describedby": undefined })}>
      <form onSubmit={submit} onChange={() => setError("")} className="space-y-5">
        <DialogHeader>
          <DialogTitle>{t(title)}</DialogTitle>
          {kind === "password" && <DialogDescription className="break-words">{t("auth:resetWarning", { email: target.email })}</DialogDescription>}
        </DialogHeader>
        <div className="grid gap-4 px-6">
          {kind !== "password" && <>
            <Label className="grid gap-2">{t("auth:name")}<Input className="cyber-input" name="name" required defaultValue={target?.full_name} /></Label>
            <Label className="grid gap-2">{t("auth:email")}<Input className="cyber-input" name="email" type="email" required defaultValue={target?.email} /></Label>
            <div className="grid gap-4 sm:grid-cols-2">
              <Label className="grid gap-2">{t("auth:phoneOptional")}<Input className="cyber-input" name="phone" type="tel" defaultValue={target?.phone} /></Label>
              <div className="grid gap-2"><Label>{t("auth:userRole")}</Label>
                <RoleSelect value={role} onChange={value => setRole(value as UserRecord["role"])} disabled={self} />
              </div>
            </div>
            {self && <p className="text-sm text-muted-foreground">{t("auth:ownRole")}</p>}
            {target?.role === "admin" && role === "member" && <p className="text-sm text-amber-700 dark:text-amber-400">{t("auth:demotionWarning")}</p>}
          </>}
          {kind !== "edit" && <Label className="grid gap-2">{t(kind === "create" ? "auth:password" : "auth:newPassword")}
            <Input className="cyber-input" type="password" name="password" required autoComplete="new-password" placeholder={t("auth:passwordLimits")} />
          </Label>}
          {kind === "password" && <Label className="grid gap-2">{t("auth:confirmPassword")}
            <Input className="cyber-input" type="password" name="confirm" required autoComplete="new-password" />
          </Label>}
          {kind === "create" && <div className="flex items-center justify-between">
            <Label htmlFor="user-active">{t("auth:active")}</Label>
            <Switch id="user-active" checked={active} onCheckedChange={setActive} />
          </div>}
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" className="cyber-btn-outline" disabled={busy} onClick={close}>{t("common:cancel")}</Button>
          <Button type="submit" className="cyber-btn-primary" disabled={busy}>{t(kind === "edit" ? "common:saveChanges" : title)}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>;
}

function DeleteUserDialog({ target, disable, busy, close, save }: DialogProps & { target: UserRecord; disable: () => void }) {
  const { t } = useTranslation();
  const [conflict, setConflict] = useState(false);
  const [recipient, setRecipient] = useState("");
  const [options, setOptions] = useState<UserRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);

  async function loadRecipients() {
    setConflict(true);
    setLoading(true);
    setFailed(false);
    setRecipient("");
    try {
      const active: UserRecord[] = [];
      while (true) {
        const { users, total } = await getUsers({ is_active: true, skip: active.length, limit: 100 });
        active.push(...users);
        if (active.length >= total || !users.length) break;
      }
      setOptions(active.filter(user => user.id !== target.id && user.is_active));
    } catch {
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }

  return <Dialog open onOpenChange={close}>
    <DialogContent className="cyber-dialog w-[calc(100%-2rem)] max-h-[90dvh] overflow-y-auto motion-reduce:animate-none">
      <DialogHeader>
        <DialogTitle>{t("auth:deleteUser")}</DialogTitle>
        <DialogDescription className="break-words">{t("auth:confirmDeleteUser", { email: target.email })}</DialogDescription>
      </DialogHeader>
      {conflict && <div className="grid min-w-0 gap-3 px-6">
        <p role="alert" className="text-sm text-amber-700 dark:text-amber-400">{t("auth:ownershipConflict")}</p>
        {target.is_active && <Button className="cyber-btn-outline" variant="outline" disabled={busy} onClick={disable}>
          {t("auth:disableInstead")}
        </Button>}
        {failed ? <Button variant="outline" onClick={loadRecipients}>{t("common:retry")}</Button> :
          <Select value={recipient} onValueChange={setRecipient} disabled={busy || loading || !options.length}>
            <SelectTrigger className="cyber-input min-w-0" aria-label={t("auth:reassignTo")}>
              <SelectValue placeholder={t(loading ? "common:loading" : options.length ? "auth:reassignTo" : "auth:noUsers")} />
            </SelectTrigger>
            <SelectContent className="cyber-dialog max-w-[90vw]">
              {options.map(user => <SelectItem key={user.id} value={user.id}>{user.full_name} ({user.email})</SelectItem>)}
            </SelectContent>
          </Select>}
      </div>}
      <DialogFooter>
        <Button variant="outline" className="cyber-btn-outline" disabled={busy} onClick={close}>{t("common:cancel")}</Button>
        <Button variant="destructive" disabled={busy || (conflict && !recipient)}
          onClick={() => save(() => deleteUser(target.id, recipient || undefined), "common:deleted", loadRecipients)}>
          {t(conflict ? "auth:transferAndDelete" : "common:confirmDeletion")}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>;
}
