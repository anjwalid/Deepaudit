/**
 * System Config Component
 * Cyberpunk Terminal Aesthetic
 */

import { useTranslation } from "react-i18next";
import { useState, useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { Save, RotateCcw, AlertCircle, Info, PlayCircle, Key, Copy, Trash2, Terminal, ServerCrash, CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/shared/context/AuthContext";
import { api } from "@/shared/api/database";
import { generateSSHKey, getSSHKey, deleteSSHKey, testSSHKey, clearKnownHosts } from "@/shared/api/sshKeys";

import { getModelStatus } from "@/shared/api/aiModel";
import type { OtherSettings, UserConfigResponse } from "@/shared/api/userConfig";

const defaultOther: OtherSettings = {
  githubToken: "", gitlabToken: "", giteaToken: "", bitbucketToken: "", gitblitToken: "", maxAnalyzeFiles: 0,
  llmConcurrency: 3, llmGapMs: 2000, outputLanguage: "fr-FR",
};

function readSection<T extends object>(defaults: T, data?: Partial<T>): T {
  const section = { ...defaults };
  for (const key of Object.keys(defaults) as (keyof T)[]) {
    section[key] = data?.[key] ?? defaults[key];
  }
  return section;
}

export function SystemConfig() {
  const { isAdmin } = useAuth();
  const { t: translate } = useTranslation();
  const [saved, setSaved] = useState(defaultOther);
  const [config, setConfig] = useState(defaultOther);
  const hasChanges = (Object.keys(config) as (keyof OtherSettings)[]).some(key => config[key] !== saved[key]);
  const [modelProblem, setModelProblem] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [configLoadError, setConfigLoadError] = useState(false);
  const configRequest = useRef(0);
  const [saving, setSaving] = useState(false);
  // SSH Key states
  const [sshKey, setSSHKey] = useState<{ has_key: boolean; public_key?: string; fingerprint?: string }>({ has_key: false });
  const [generatingKey, setGeneratingKey] = useState(false);
  const [deletingKey, setDeletingKey] = useState(false);
  const [clearingKnownHosts, setClearingKnownHosts] = useState(false);
  const [testingKey, setTestingKey] = useState(false);
  const [testRepoUrl, setTestRepoUrl] = useState("");
  const [showDeleteKeyDialog, setShowDeleteKeyDialog] = useState(false);

  function displayConfig(data: UserConfigResponse | null) {
    const settings = readSection(defaultOther, data?.otherConfig);
    setSaved(settings);
    setConfig(settings);
  }

  async function loadConfig() {
    const request = ++configRequest.current;
    setLoading(true);
    try {
      const data = await api.getUserConfig();
      if (request !== configRequest.current) return false;
      displayConfig(data);
      setConfigLoadError(false);
      return true;
    } catch {
      if (request === configRequest.current) setConfigLoadError(true);
      return false;
    } finally {
      if (request === configRequest.current) setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    void loadConfig();
    getModelStatus().then(({ reason }) => { if (active) setModelProblem(reason); }).catch(() => { /* Le lancement d'un audit donnera la raison. */ });
    loadSSHKey();
    return () => { active = false; configRequest.current++; };
  }, []);

  // SSH Key functions
  const loadSSHKey = async () => {
    try {
      const data = await getSSHKey();
      setSSHKey(data);
    } catch (error) {
      console.error('Failed to load SSH key:', error);
    }
  };

  const handleGenerateSSHKey = async () => {
    try {
      setGeneratingKey(true);
      const data = await generateSSHKey();
      setSSHKey({ has_key: true, public_key: data.public_key, fingerprint: data.fingerprint });
      toast.success(data.message);
    } catch (error: any) {
      console.error('Failed to generate SSH key:', error);
      toast.error(error.response?.data?.detail || translate("system:couldNotGenerateSshKey"));
    } finally {
      setGeneratingKey(false);
    }
  };

  const handleDeleteSSHKey = async () => {
    try {
      setDeletingKey(true);
      await deleteSSHKey();
      setSSHKey({ has_key: false });
      toast.success(translate("system:sshKeyDeleted"));
      setShowDeleteKeyDialog(false);
    } catch (error: any) {
      console.error('Failed to delete SSH key:', error);
      toast.error(error.response?.data?.detail || translate("system:couldNotDeleteSshKey"));
    } finally {
      setDeletingKey(false);
    }
  };

  const handleTestSSHKey = async () => {
    if (!testRepoUrl) {
      toast.error(translate("system:enterARepositoryUrl"));
      return;
    }
    try {
      setTestingKey(true);
      const result = await testSSHKey(testRepoUrl);
      if (result.success) {
        toast.success(translate("system:sshConnectionSuccessful"));
        if (result.output) {
          console.log("Sortie du test SSH :", result.output);
        }
      } else {
        toast.error(result.message || translate("system:sshConnectionFailed"), {
          description: result.output ? translate("system:details", { value1: result.output.substring(0, 100) }) : undefined,
          duration: 5000,
        });
        if (result.output) {
          console.error("SSH test failed:", result.output);
        }
      }
    } catch (error: any) {
      console.error('Failed to test SSH key:', error);
      toast.error(error.response?.data?.detail || translate("system:couldNotTestSshKey"));
    } finally {
      setTestingKey(false);
    }
  };

  const handleClearKnownHosts = async () => {
    try {
      setClearingKnownHosts(true);
      const result = await clearKnownHosts();
      if (result.success) {
        toast.success(result.message || translate("system:knownHostsCleared"));
      } else {
        toast.error(translate("system:couldNotClearKnownHosts"));
      }
    } catch (error: any) {
      console.error('Failed to clear known_hosts:', error);
      toast.error(error.response?.data?.detail || translate("system:couldNotClearKnownHosts"));
    } finally {
      setClearingKnownHosts(false);
    }
  };

  const handleCopyPublicKey = () => {
    if (sshKey.public_key) {
      navigator.clipboard.writeText(sshKey.public_key);
      toast.success(translate("system:publicKeyCopiedToClipboard"));
    }
  };

  const saveConfig = async () => {
    if (loading || configLoadError || saving) return;
    setSaving(true);
    try {
      const data = await api.updateUserConfig({ otherConfig: config });
      displayConfig(data);
      toast.success(translate("system:settingsSaved"));
    } catch (error) {
      toast.error(translate("system:saveFailed", { value1: error instanceof Error ? error.message : translate("common:unknownError") }));
    } finally {
      setSaving(false);
    }
  };

  const resetConfig = async () => {
    if (loading || configLoadError || saving) return;
    if (!window.confirm(translate("system:restoreDefaultSettings"))) return;
    setSaving(true);
    try {
      await api.deleteUserConfig();
      if (await loadConfig()) toast.success(translate("system:defaultSettingsRestored"));
    } catch (error) {
      toast.error(translate("system:resetFailed", { value1: error instanceof Error ? error.message : translate("common:unknownError") }));
    } finally {
      setSaving(false);
    }
  };

  function updateConfig<K extends keyof OtherSettings>(key: K, value: OtherSettings[K]) {
    setConfig(previous => ({ ...previous, [key]: value }));
  }

  return (
    <fieldset disabled={loading || saving} aria-busy={loading || saving} className="space-y-6 min-w-0">
      {/* Status Bar */}
      <div className={`cyber-card border-l-4 px-4 py-2 ${configLoadError || modelProblem ? 'border-l-destructive' : 'border-l-emerald-500'}`}>
        <div className="flex items-center justify-between flex-wrap gap-4">
          {configLoadError ? (
            <div role="alert" className="flex items-center gap-3 text-sm">
              <AlertCircle className="h-5 w-5 shrink-0 text-destructive" />
              <span>{translate("system:configLoadFailed")}</span>
              <Button onClick={loadConfig} size="sm" variant="outline">{translate("common:retry")}</Button>
            </div>
          ) : (
            <p role={modelProblem ? "alert" : undefined} className="text-sm">
              {modelProblem ?? translate(isAdmin ? "aiModel:manageHere" : "aiModel:managedByAdmin")}
              {isAdmin && <Link to="/admin?tab=model" className="ml-2 font-semibold underline underline-offset-2">{translate("aiModel:openAdmin")}</Link>}
            </p>
          )}
          <div className="flex gap-2">
            {(hasChanges || configLoadError) && (
              <Button onClick={saveConfig} disabled={configLoadError} size="sm" className="cyber-btn-primary h-8">
                <Save className="w-3 h-3 mr-2" /> {translate("common:save")}
              </Button>
            )}
            <Button onClick={resetConfig} disabled={configLoadError} variant="outline" size="sm" className="cyber-btn-ghost h-8">
              <RotateCcw className="w-3 h-3 mr-2" /> {translate("common:reset")}
            </Button>
          </div>
        </div>
      </div>

      <Tabs defaultValue="analysis" className="w-full gap-4 lg:flex-row lg:items-start">
        <TabsList className="w-full justify-start lg:w-52 lg:shrink-0 lg:flex-col lg:gap-0 lg:border-b-0 lg:border-l">
          <TabsTrigger value="analysis" className="lg:-ml-px lg:justify-start lg:border-b-0 lg:border-l-[3px] lg:py-2 lg:data-[state=active]:border-l-primary">
            {translate("system:analysisParameters")}
          </TabsTrigger>
          <TabsTrigger value="git" className="lg:-ml-px lg:justify-start lg:border-b-0 lg:border-l-[3px] lg:py-2 lg:data-[state=active]:border-l-primary">
            {translate("system:gitIntegration")}
          </TabsTrigger>
        </TabsList>

        {/* Analysis Parameters */}
        <TabsContent value="analysis" className="min-w-0 max-w-4xl space-y-6">
          <div className="cyber-card p-6 space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div className="space-y-2">
                <Label htmlFor="maxAnalyzeFiles" className="text-sm font-semibold">{translate("system:maximumFilesToAnalyze")}</Label>
                <Input id="maxAnalyzeFiles"
                  type="number"
                  value={config.maxAnalyzeFiles}
                  onChange={(e) => updateConfig('maxAnalyzeFiles', Number(e.target.value))}
                  className="h-10 cyber-input"
                />
                <p className="text-xs text-muted-foreground">{translate("system:maximumFilesPerTaskSetTo0ForUnlimited")}</p>
              </div>
              <div className="space-y-2">
                <Label htmlFor="llmConcurrency" className="text-sm font-semibold">{translate("system:llmConcurrency")}</Label>
                <Input id="llmConcurrency"
                  type="number"
                  value={config.llmConcurrency}
                  onChange={(e) => updateConfig('llmConcurrency', Number(e.target.value))}
                  className="h-10 cyber-input"
                />
                <p className="text-xs text-muted-foreground">{translate("system:numberOfSimultaneousLlmRequests")}</p>
              </div>
              <div className="space-y-2">
                <Label htmlFor="llmGapMs" className="text-sm font-semibold">{translate("system:requestIntervalMs")}</Label>
                <Input id="llmGapMs"
                  type="number"
                  value={config.llmGapMs}
                  onChange={(e) => updateConfig('llmGapMs', Number(e.target.value))}
                  className="h-10 cyber-input"
                />
                <p className="text-xs text-muted-foreground">{translate("system:delayBetweenRequests")}</p>
              </div>
              <div className="space-y-2">
                <Label htmlFor="output-language" className="text-sm font-semibold">{translate("system:outputLanguageLabel")}</Label>
                <Select value={config.outputLanguage} onValueChange={(v) => updateConfig('outputLanguage', v)}>
                  <SelectTrigger id="output-language" className="h-10 cyber-input">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent className="cyber-dialog border-border">
                    <SelectItem value="fr-FR" className="">{translate("system:french")}</SelectItem>
                    <SelectItem value="en-US" className="">English (EN)</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-xs text-muted-foreground">{translate("system:languageForCodeReviewResults")}</p>
              </div>
            </div>
          </div>
        </TabsContent>

        {/* Git Integration */}
        <TabsContent value="git" className="min-w-0 max-w-4xl space-y-6">
          <div className="cyber-card p-6 space-y-6">
            <div className="space-y-2">
              <Label htmlFor="githubToken" className="text-sm font-semibold">{translate("system:githubTokenOptional")}</Label>
              <Input id="githubToken"
                type="password"
                value={config.githubToken}
                onChange={(e) => updateConfig('githubToken', e.target.value)}
                placeholder="ghp_xxxxxxxxxxxx"
                className="h-10 cyber-input"
              />
              <p className="text-xs text-muted-foreground">
                {translate("system:forPrivateRepositoriesGetATokenFrom")}{' '}
                <a href="https://github.com/settings/tokens" target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
                  github.com/settings/tokens
                </a>
              </p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="gitlabToken" className="text-sm font-semibold">{translate("system:gitlabTokenOptional")}</Label>
              <Input id="gitlabToken"
                type="password"
                value={config.gitlabToken}
                onChange={(e) => updateConfig('gitlabToken', e.target.value)}
                placeholder="glpat-xxxxxxxxxxxx"
                className="h-10 cyber-input"
              />
              <p className="text-xs text-muted-foreground">
                {translate("system:forPrivateRepositoriesGetATokenFrom")}{' '}
                <a href="https://gitlab.com/-/profile/personal_access_tokens" target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
                  gitlab.com/-/profile/personal_access_tokens
                </a>
              </p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="giteaToken" className="text-sm font-semibold">{translate("system:giteaTokenOptional")}</Label>
              <Input id="giteaToken"
                type="password"
                value={config.giteaToken}
                onChange={(e) => updateConfig('giteaToken', e.target.value)}
                placeholder="sha1_xxxxxxxxxxxx"
                className="h-10 cyber-input"
              />
              <p className="text-xs text-muted-foreground">
                {translate("system:forPrivateGiteaRepositoriesGetATokenFrom")}{' '}
                <span className="text-primary">
                  [your-gitea-instance]/user/settings/applications
                </span>
              </p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="bitbucketToken" className="text-sm font-semibold">{translate("system:bitbucketTokenOptional")}</Label>
              <Input id="bitbucketToken"
                type="password"
                value={config.bitbucketToken}
                onChange={(e) => updateConfig('bitbucketToken', e.target.value)}
                aria-describedby="bitbucket-token-help"
                className="h-10 cyber-input"
              />
              <p id="bitbucket-token-help" className="text-xs text-muted-foreground">{translate("system:bitbucketTokenHelp")}</p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="gitblitToken" className="text-sm font-semibold">{translate("system:gitblitTokenOptional")}</Label>
              <Input id="gitblitToken"
                type="password"
                value={config.gitblitToken}
                onChange={(e) => updateConfig('gitblitToken', e.target.value)}
                placeholder={translate("system:gitblitCredentialFormat")}
                className="h-10 cyber-input"
              />
            </div>
            <div className="bg-muted border border-border p-4 rounded-lg text-xs">
              <p className="font-semibold text-muted-foreground flex items-center gap-2 mb-2">
                <Info className="w-4 h-4 text-sky-400" />
                {translate("common:tip")}
              </p>
              <p className="text-muted-foreground">{translate("system:publicRepositoriesDoNotRequireAToken")}</p>
              <p className="text-muted-foreground">{translate("system:privateRepositoriesRequireATokenForTheirHostingPlatform")}</p>
            </div>
          </div>

          {/* SSH Key Management */}
          <div className="cyber-card p-6 space-y-4">
            <div className="flex items-center gap-3 mb-2">
              <Key className="w-5 h-5 text-emerald-400" />
              <h3 className="text-lg font-semibold text-foreground">{translate("system:sshKeys")}</h3>
            </div>

            <div className="flex items-start gap-3 p-4 bg-emerald-500/10 border border-emerald-500/20 rounded-lg">
              <div className="flex-shrink-0 mt-0.5">
                <div className="w-8 h-8 rounded-lg bg-emerald-500/20 flex items-center justify-center">
                  <Key className="w-4 h-4 text-emerald-400" />
                </div>
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm text-foreground font-medium mb-1">
                  {translate("system:accessGitRepositoriesOverSsh")}
                </p>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  {translate("system:generateAnSshKeyPairAndAddThePublic")}
                </p>
              </div>
            </div>

            {!sshKey.has_key ? (
              <div className="text-center py-8">
                <div className="inline-flex items-center justify-center w-16 h-16 rounded-full bg-muted/50 mb-4">
                  <Key className="w-8 h-8 text-muted-foreground" />
                </div>
                <p className="text-sm text-muted-foreground mb-4">{translate("system:noSshKeyYet")}</p>
                <Button
                  onClick={handleGenerateSSHKey}
                  disabled={generatingKey}
                  className="cyber-btn-primary h-10"
                >
                  {generatingKey ? (
                    <>
                      <div className="loading-spinner w-4 h-4 mr-2" />
                      {translate("system:generating")}
                    </>
                  ) : (
                    <>
                      <Key className="w-4 h-4 mr-2" />
                      {translate("system:generateSshKey")}
                    </>
                  )}
                </Button>
              </div>
            ) : (
              <div className="space-y-4">
                {/* Public Key Display */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <Label className="text-sm font-semibold flex items-center gap-2">
                      <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                      {translate("system:sshPublicKey")}
                    </Label>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={handleCopyPublicKey}
                      className="h-8 text-xs"
                    >
                      <Copy className="w-3 h-3 mr-1" />
                      {translate("common:copy")}
                    </Button>
                  </div>
                  <Textarea
                    value={sshKey.public_key || ""}
                    readOnly
                    className="cyber-input text-xs h-24 resize-none"
                  />

                  {/* 显示指纹 */}
                  {sshKey.fingerprint && (
                    <div className="p-3 bg-muted/50 rounded border border-border">
                      <Label className="text-sm font-semibold mb-1 block">
                        {translate("system:publicKeyFingerprintSha256")}
                      </Label>
                      <code className="text-xs text-emerald-400 font-mono break-all">
                        {sshKey.fingerprint}
                      </code>
                    </div>
                  )}

                  <p className="text-xs text-muted-foreground">
                    {translate("system:addThisPublicKeyToYour")} <a href="https://github.com/settings/keys" target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">GitHub</a> {translate("system:or")} <a href="https://gitlab.com/-/profile/keys" target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">GitLab</a> {translate("system:account")}
                  </p>
                </div>

                {/* Test SSH Connection */}
                <div className="space-y-2 pt-4 border-t border-border">
                  <Label className="text-sm font-semibold">
                    {translate("system:testSshConnection")}
                  </Label>
                  <div className="flex gap-2">
                    <Input
                      placeholder="git@github.com:username/repo.git"
                      value={testRepoUrl}
                      onChange={(e) => setTestRepoUrl(e.target.value)}
                      className="cyber-input text-xs"
                    />
                    <Button
                      onClick={handleTestSSHKey}
                      disabled={testingKey}
                      className="cyber-btn-outline whitespace-nowrap"
                    >
                      {testingKey ? (
                        <>
                          <div className="loading-spinner w-4 h-4 mr-2" />
                          {translate("system:testing")}
                        </>
                      ) : (
                        <>
                          <Terminal className="w-4 h-4 mr-2" />
                          {translate("system:testConnection")}
                        </>
                      )}
                    </Button>
                  </div>
                </div>

                {/* Delete Key and Clear Known Hosts */}
                <div className="flex justify-end gap-2 pt-4 border-t border-border">
                  {isAdmin && (
                    <Button
                      variant="outline"
                      onClick={handleClearKnownHosts}
                      disabled={clearingKnownHosts}
                      className="cyber-btn-outline h-10"
                    >
                      {clearingKnownHosts ? (
                        <>
                          <div className="loading-spinner w-4 h-4 mr-2" />
                          {translate("system:clearing")}
                        </>
                      ) : (
                        <>
                          <ServerCrash className="w-4 h-4 mr-2" />
                          {translate("system:clearKnownHosts")}
                        </>
                      )}
                    </Button>
                  )}
                  <Button
                    variant="destructive"
                    onClick={() => setShowDeleteKeyDialog(true)}
                    className="bg-rose-500/20 hover:bg-rose-500/30 text-rose-400 border border-rose-500/30 h-10"
                  >
                    <Trash2 className="w-4 h-4 mr-2" />
                    {translate("system:deleteKey")}
                  </Button>
                </div>
              </div>
            )}
          </div>
        </TabsContent>
      </Tabs>

      {/* Floating Save Button */}
      {hasChanges && (
        <div className="fixed bottom-6 right-6 cyber-card p-4 z-50">
          <Button onClick={saveConfig} disabled={configLoadError} className="cyber-btn-primary h-12">
            <Save className="w-4 h-4 mr-2" /> {translate("system:saveAllChanges")}
          </Button>
        </div>
      )}

      {/* Delete SSH Key Confirmation Dialog */}
      <AlertDialog open={showDeleteKeyDialog} onOpenChange={setShowDeleteKeyDialog}>
        <AlertDialogContent className="cyber-card border-rose-500/30 cyber-dialog">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-lg font-semibold text-foreground flex items-center gap-2">
              <Trash2 className="w-5 h-5 text-rose-400" />
              {translate("system:deleteSshKey")}
            </AlertDialogTitle>
            <AlertDialogDescription className="text-muted-foreground">
              {translate("system:deletingTheKeyRemovesSshAccessToGitRepositories")}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="cyber-btn-outline" disabled={deletingKey}>
              {translate("common:cancel")}
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={handleDeleteSSHKey}
              disabled={deletingKey}
              className="bg-rose-500/20 hover:bg-rose-500/30 text-rose-400 border border-rose-500/30"
            >
              {deletingKey ? (
                <>
                  <div className="loading-spinner w-4 h-4 mr-2" />
                  {translate("system:deleting")}
                </>
              ) : (
                translate("common:confirmDeletion")
              )}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </fieldset>
  );
}
