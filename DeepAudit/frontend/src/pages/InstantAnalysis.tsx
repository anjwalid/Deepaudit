import { uiLocale } from "@/i18n";
import { IssueItem } from "@/components/audit/IssueItem";
import { EmptyRow, Facts, Panel } from "@/components/layout/Panel";
import { useTranslation } from "react-i18next";
import { useState, useRef, useEffect } from "react";

import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ScrollArea } from "@/components/ui/scroll-area";
import { AlertTriangle, Clock, Code, Upload, X, History, ChevronRight } from "lucide-react";
import { CodeAnalysisEngine } from "@/features/analysis/services";
import { api } from "@/shared/config/database";
import type { CodeAnalysisResult, InstantAnalysis as InstantAnalysisType } from "@/shared/types";
import { toast } from "sonner";
import InstantExportDialog from "@/components/reports/InstantExportDialog";
import { getPromptTemplates, type PromptTemplate } from "@/shared/api/prompts";
import { parseAiExplain } from "@/shared/utils/parseAiExplain";

export default function InstantAnalysis() {
  const { t: translate } = useTranslation();
  const [code, setCode] = useState("");
  const [language, setLanguage] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [result, setResult] = useState<CodeAnalysisResult | null>(null);
  const [analysisTime, setAnalysisTime] = useState(0);
  const [exportDialogOpen, setExportDialogOpen] = useState(false);
  const [currentAnalysisId, setCurrentAnalysisId] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const loadingCardRef = useRef<HTMLDivElement>(null);

  // History related state
  const [showHistory, setShowHistory] = useState(false);
  const [historyRecords, setHistoryRecords] = useState<InstantAnalysisType[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [selectedHistoryId, setSelectedHistoryId] = useState<string | null>(null);

  // Prompt templates
  const [promptTemplates, setPromptTemplates] = useState<PromptTemplate[]>([]);
  const [selectedPromptTemplateId, setSelectedPromptTemplateId] = useState<string>("");

  const supportedLanguages = CodeAnalysisEngine.getSupportedLanguages();

  // Load prompt templates
  useEffect(() => {
    const loadPromptTemplates = async () => {
      try {
        const res = await getPromptTemplates({ is_active: true });
        setPromptTemplates(res.items);
        const defaultTemplate = res.items.find(t => t.is_default);
        if (defaultTemplate) {
          setSelectedPromptTemplateId(defaultTemplate.id);
        } else if (res.items.length > 0) {
          setSelectedPromptTemplateId(res.items[0].id);
        }
      } catch (error) {
        console.error("Could not load prompt templates:", error);
      }
    };
    loadPromptTemplates();
  }, []);

  // Load history
  const loadHistory = async () => {
    setLoadingHistory(true);
    try {
      const records = await api.getInstantAnalyses();
      setHistoryRecords(records);
    } catch (error) {
      console.error('Failed to load history:', error);
      toast.error(translate("audit:couldNotLoadHistory"));
    } finally {
      setLoadingHistory(false);
    }
  };

  // View history record details
  const viewHistoryRecord = (record: InstantAnalysisType) => {
    try {
      const analysisResult = JSON.parse(record.analysis_result) as CodeAnalysisResult;
      setResult(analysisResult);
      setLanguage(record.language);
      setAnalysisTime(record.analysis_time);
      setSelectedHistoryId(record.id);
      setCurrentAnalysisId(record.id);
      setShowHistory(false);
      toast.success(translate("audit:previousAnalysisLoaded"));
    } catch (error) {
      console.error('Failed to parse history record:', error);
      toast.error(translate("audit:couldNotReadAnalysisHistory"));
    }
  };

  // Format date
  const formatDate = (dateStr: string) => {
    const date = new Date(dateStr);
    return date.toLocaleString(uiLocale(), {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit'
    });
  };

  // Delete single history record
  const deleteHistoryRecord = async (e: React.MouseEvent, recordId: string) => {
    e.stopPropagation();
    try {
      await api.deleteInstantAnalysis(recordId);
      setHistoryRecords(prev => prev.filter(r => r.id !== recordId));
      if (selectedHistoryId === recordId) {
        setSelectedHistoryId(null);
        setResult(null);
      }
      toast.success(translate("common:deleted"));
    } catch (error) {
      console.error('Failed to delete history:', error);
      toast.error(translate("common:couldNotDelete"));
    }
  };

  // Clear all history
  const clearAllHistory = async () => {
    if (!confirm(translate("audit:permanentlyClearAllAnalysisHistory"))) return;
    try {
      await api.deleteAllInstantAnalyses();
      setHistoryRecords([]);
      setSelectedHistoryId(null);
      toast.success(translate("audit:analysisHistoryCleared"));
    } catch (error) {
      console.error('Failed to clear history:', error);
      toast.error(translate("audit:couldNotClearHistory"));
    }
  };

  // Toggle history panel
  const toggleHistory = () => {
    if (!showHistory) {
      loadHistory();
    }
    setShowHistory(!showHistory);
  };

  // Auto scroll to loading card when analyzing
  useEffect(() => {
    if (analyzing && loadingCardRef.current) {
      requestAnimationFrame(() => {
        setTimeout(() => {
          if (loadingCardRef.current) {
            loadingCardRef.current.scrollIntoView({
              behavior: 'smooth',
              block: 'center'
            });
          }
        }, 50);
      });
    }
  }, [analyzing]);

  // Example codes
  const exampleCodes = {
    javascript: `// Sample JavaScript with multiple issues
var userName = "admin";
var password = "123456"; // Hardcoded password

function validateUser(input) {
    if (input == userName) { // Loose equality comparison
        console.log("User validated"); // Console output in production
        return true;
    }
    return false;
}

// Performance: repeated length checks
function processItems(items) {
    for (var i = 0; i < items.length; i++) {
        for (var j = 0; j < items.length; j++) {
            console.log(items[i] + items[j]);
        }
    }
}

// Security: dynamic evaluation
function executeCode(userInput) {
    eval(userInput); // Unsafe eval
}`,
    python: `# Sample Python with multiple issues
import *  # Wildcard import

password = "secret123"  # Hardcoded password

def process_data(data):
    try:
        result = []
        for item in data:
            print(item)  # Print instead of logging
            result.append(item * 2)
        return result
    except:  # Bare except clause
        pass`,
    java: `// Sample Java with multiple issues
public class Example {
    private String password = "admin123"; // Hardcoded password

    public void processData() {
        System.out.println("Processing..."); // Console output

        try {
            String data = getData();
        } catch (Exception e) {
            // Empty exception handler
        }
    }
}`
  };

  const handleAnalyze = async () => {
    if (!code.trim()) {
      toast.error(translate("audit:enterTheCodeToAnalyze"));
      return;
    }
    if (!language) {
      toast.error(translate("audit:selectAProgrammingLanguage"));
      return;
    }

    try {
      setAnalyzing(true);
      setTimeout(() => {
        window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' });
      }, 100);

      const startTime = Date.now();
      const analysisResult = await CodeAnalysisEngine.analyzeCode(code, language, selectedPromptTemplateId || undefined);
      const endTime = Date.now();
      const duration = (endTime - startTime) / 1000;

      setResult(analysisResult);
      setAnalysisTime(analysisResult.analysis_time || duration);
      setCurrentAnalysisId(analysisResult.analysis_id || null);

      toast.success(translate("audit:analysisCompleteFoundIssues", { length: analysisResult.issues.length }));
    } catch (error: any) {
      console.error('Analysis failed:', error);
      toast.error(error?.message || translate("audit:analysisFailedTryAgainLater"));
    } finally {
      setAnalyzing(false);
      setCode("");
    }
  };

  const handleFileUpload = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = (e) => {
      const content = e.target?.result as string;
      setCode(content);

      const extension = file.name.split('.').pop()?.toLowerCase();
      const languageMap: Record<string, string> = {
        'js': 'javascript', 'jsx': 'javascript', 'ts': 'typescript', 'tsx': 'typescript',
        'py': 'python', 'java': 'java', 'go': 'go', 'rs': 'rust',
        'cpp': 'cpp', 'c': 'cpp', 'cs': 'csharp', 'php': 'php',
        'rb': 'ruby', 'swift': 'swift', 'kt': 'kotlin'
      };

      if (extension && languageMap[extension]) {
        setLanguage(languageMap[extension]);
      }
    };
    reader.readAsText(file);
  };

  const loadExampleCode = (lang: string) => {
    const example = exampleCodes[lang as keyof typeof exampleCodes];
    if (example) {
      setCode(example);
      setLanguage(lang);
      toast.success(translate("audit:loadedSample", { lang }));
    }
  };

  const clearAnalysis = () => {
    setCode("");
    setLanguage("");
    setResult(null);
    setAnalysisTime(0);
  };

  // Render issue with cyberpunk style
  const renderIssue = (issue: any, index: number) => <IssueItem key={index} severity={issue.severity} title={issue.title}
    location={`${translate("common:uiLine")} ${issue.line ?? "—"}`} description={issue.description} code={issue.code_snippet} suggestion={issue.suggestion}
    explanation={issue.ai_explanation ? parseAiExplain(issue.ai_explanation) : null} />;

  return (
    <div className="space-y-4 p-3 md:p-4">

      {/* History Panel */}
      {showHistory && (
        <div className="cyber-card p-0 relative z-10">
          <div className="cyber-card-header">
            <History className="w-5 h-5 text-primary" />
            <h3 className="text-lg font-semibold text-foreground">{translate("audit:analysisHistory")}</h3>
            <div className="ml-auto flex items-center gap-2">
              {historyRecords.length > 0 && (
                <Button
                  variant="outline"
                  onClick={clearAllHistory}
                  size="sm"
                  className="cyber-btn bg-rose-500/10 text-rose-700 dark:text-rose-400 border-rose-500/30 hover:bg-rose-500/20 hover:text-rose-800 dark:hover:text-rose-300 h-8"
                >
                  {translate("audit:clearAll")}
                </Button>
              )}
              <Button
                variant="outline"
                onClick={() => setShowHistory(false)}
                size="sm"
                className="cyber-btn-ghost h-8 w-8 p-0"
              >
                <X className="w-4 h-4" />
              </Button>
            </div>
          </div>
          <div className="p-4">
            {loadingHistory ? (
              <div className="text-center py-8">
                <div className="loading-spinner mx-auto mb-4"></div>
                <p className="text-muted-foreground">{translate("common:loading")}</p>
              </div>
            ) : historyRecords.length === 0 ? (
              <div className="empty-state">
                <History className="empty-state-icon" />
                <p className="empty-state-title">{translate("audit:noHistoryYet")}</p>
                <p className="empty-state-description">{translate("audit:completedAnalysesAppearHere")}</p>
              </div>
            ) : (
              <ScrollArea className="h-[400px]">
                <div className="space-y-3">
                  {historyRecords.map((record) => (
                    <div
                      key={record.id}
                      className={`p-4 rounded-lg border transition-colors cursor-pointer ${
                        selectedHistoryId === record.id
                          ? 'bg-primary/10 border-primary/30'
                          : 'bg-muted/50 border-border hover:bg-muted hover:border-border'
                      }`}
                      onClick={() => viewHistoryRecord(record)}
                    >
                      <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                          <Badge className="cyber-badge-muted">{record.language}</Badge>
                          <span className="text-sm text-muted-foreground">{formatDate(record.created_at)}</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge className={`${
                            record.quality_score >= 80 ? 'cyber-badge-success' :
                            record.quality_score >= 60 ? 'cyber-badge-warning' :
                            'cyber-badge-danger'
                          }`}>
                            {translate("audit:score")} {(record.quality_score ?? 0).toFixed(1)}
                          </Badge>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={(e) => deleteHistoryRecord(e, record.id)}
                            className="h-6 w-6 p-0 hover:bg-rose-500/10 hover:text-rose-700 dark:hover:text-rose-400"
                          >
                            <X className="w-3 h-3" />
                          </Button>
                          <ChevronRight className="w-4 h-4 text-muted-foreground" />
                        </div>
                      </div>
                      <div className="flex items-center gap-4 text-xs text-muted-foreground">
                        <span className="flex items-center gap-1">
                          <AlertTriangle className="w-3 h-3" />
                          {record.issues_count} {translate("audit:issues")}
                        </span>
                        <span className="flex items-center gap-1">
                          <Clock className="w-3 h-3" />
                          {(record.analysis_time ?? 0).toFixed(2)}s
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </ScrollArea>
            )}
          </div>
        </div>
      )}

      {/* Code Input Area */}
      <div className="cyber-card p-0 relative z-10">
        <div className="cyber-card-header">
          <h3 className="text-lg font-semibold text-foreground">{translate("audit:codeAnalysis")}</h3>
          <div className="ml-auto flex items-center gap-2">
            <Button
              variant="outline"
              onClick={toggleHistory}
              size="sm"
              className={`h-8 ${showHistory ? 'cyber-btn-primary' : 'cyber-btn-outline'}`}
            >
              <History className="w-4 h-4 mr-2" />
              {translate("audit:history")}
            </Button>
            {result && (
              <Button variant="outline" onClick={clearAnalysis} size="sm" className="cyber-btn-outline h-8">
                <X className="w-4 h-4 mr-2" />
                {translate("audit:analyzeAgain")}
              </Button>
            )}
          </div>
        </div>

        <div className="p-6 space-y-4">
          {/* Toolbar */}
          <div className="flex flex-col sm:flex-row gap-3">
            <div className="flex-1 space-y-1">
              <label className="text-sm font-semibold">{translate("common:programmingLanguage")}</label>
              <Select value={language} onValueChange={setLanguage}>
                <SelectTrigger className="cyber-input h-10">
                  <SelectValue placeholder={translate("audit:selectLanguage")} />
                </SelectTrigger>
                <SelectContent className="cyber-dialog border-border">
                  {supportedLanguages.map((lang) => (
                    <SelectItem key={lang} value={lang}>
                      {lang.charAt(0).toUpperCase() + lang.slice(1)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex-1 space-y-1">
              <label className="text-sm font-semibold">{translate("common:promptTemplate")}</label>
              <Select value={selectedPromptTemplateId} onValueChange={setSelectedPromptTemplateId}>
                <SelectTrigger className="cyber-input h-10">
                  <div className="flex items-center gap-2">
                    <SelectValue placeholder={translate("audit:selectPromptTemplate")} />
                  </div>
                </SelectTrigger>
                <SelectContent className="cyber-dialog border-border">
                  {promptTemplates.map((pt) => (
                    <SelectItem key={pt.id} value={pt.id}>
                      {pt.name} {pt.is_default && translate("audit:default")}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex items-end">
              <Button
                variant="outline"
                onClick={() => fileInputRef.current?.click()}
                disabled={analyzing}
                className="cyber-btn-outline h-10"
              >
                <Upload className="w-4 h-4 mr-2" />
                {translate("audit:uploadFile")}
              </Button>
            </div>
            <input
              ref={fileInputRef}
              type="file"
              accept=".js,.jsx,.ts,.tsx,.py,.java,.go,.rs,.cpp,.c,.cc,.h,.hh,.cs,.php,.rb,.swift,.kt"
              onChange={handleFileUpload}
              className="hidden"
            />
          </div>

          {/* Quick Examples */}
          <div className="flex flex-wrap items-center gap-1">
            <span className="text-xs font-semibold text-muted-foreground mr-2">{translate("audit:samples")}</span>
            {['javascript', 'python', 'java'].map((lang) => (
              <Button
                key={lang}
                variant="outline"
                size="sm"
                onClick={() => loadExampleCode(lang)}
                disabled={analyzing}
                className="h-7 px-2 text-xs cyber-btn-ghost"
              >
                {lang.charAt(0).toUpperCase() + lang.slice(1)}
              </Button>
            ))}
          </div>

          {/* Code Editor */}
          <div className="relative">
            <Textarea
              placeholder={translate("audit:pasteCodeOrUploadAFile")}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              className="min-h-[340px] font-mono text-xs leading-6"
              disabled={analyzing}
            />
            <div className="text-xs text-muted-foreground mt-1 text-right">
              {translate("audit:editorSize", { characters: code.length, lines: code.split('\n').length })}
            </div>
          </div>

          {/* Analyze Button */}
          <Button
            onClick={handleAnalyze}
            disabled={!code.trim() || !language || analyzing}
            className="cyber-btn-primary"
          >
            {analyzing ? (
              <>
                <div className="loading-spinner w-5 h-5 mr-3"></div>
                {translate("common:analyzingProgress")}
              </>
            ) : (
              <>
                                {translate("audit:startAnalysis")}
              </>
            )}
          </Button>
        </div>
      </div>

      {result && <>
        <Panel title={translate("common:analysisResults")} note={`${language}, ${(analysisTime ?? 0).toFixed(2)} s`}
          tools={<Button size="sm" onClick={() => setExportDialogOpen(true)}>{translate("common:exportReport")}</Button>}>
          <Facts className="px-4 py-3" items={[
            { label: translate("common:qualityScore"), value: (result.quality_score ?? 0).toFixed(1) },
            { label: translate("audit:totalIssues"), value: result.issues.length },
            { label: translate("audit:criticalIssueCount"), value: (result.summary?.critical_issues ?? 0) + (result.summary?.high_issues ?? 0) },
            { label: translate("audit:complexity"), value: result.metrics?.complexity ?? 0 },
            { label: translate("common:maintainability"), value: result.metrics?.maintainability ?? 0 },
            { label: translate("audit:security"), value: result.metrics?.security ?? 0 },
            { label: translate("common:performance"), value: result.metrics?.performance ?? 0 },
          ]} />
        </Panel>
        <Panel title={`${translate("audit:issuesHeading")}${result.issues.length})`}>
          {!result.issues.length ? <EmptyRow title={translate("audit:noIssuesFound")} />
          : <Tabs defaultValue="all" className="w-full gap-0">
            <TabsList className="w-full justify-start px-2">
              <TabsTrigger value="all">{translate("audit:allIssuesTab")}{result.issues.length})</TabsTrigger>
              {(["critical", "high", "medium"] as const).map(severity => <TabsTrigger key={severity} value={severity}>
                {translate(`audit:${severity}`)}{result.issues.filter(issue => issue.severity === severity).length})</TabsTrigger>)}
            </TabsList>
            <TabsContent value="all" className="divide-y divide-border">{result.issues.map(renderIssue)}</TabsContent>
            {([["critical", "audit:noCriticalFindings"], ["high", "audit:noHighPriorityFindings"], ["medium", "audit:noMediumPriorityFindings"]] as const).map(([severity, none]) => {
              const matching = result.issues.filter(issue => issue.severity === severity);
              return <TabsContent key={severity} value={severity} className="divide-y divide-border">
                {matching.length ? matching.map(renderIssue) : <EmptyRow title={translate(none)} hint={translate("audit:theCodePassedChecksAtThisLevel")} />}
              </TabsContent>;
            })}
          </Tabs>}
        </Panel>
      </>}

      {analyzing && <div ref={loadingCardRef}><Panel><EmptyRow title={<span role="status">{translate("audit:aiIsAnalyzingYourCode")}</span>}
        hint={<>{translate("audit:thisUsuallyTakesAtLeast30Seconds")}<br />{translate("audit:keepThisPageOpen")}</>} /></Panel></div>}

      {/* Export Report Dialog */}
      {result && (
        <InstantExportDialog
          open={exportDialogOpen}
          onOpenChange={setExportDialogOpen}
          analysisId={currentAnalysisId}
          analysisResult={result}
          language={language}
          analysisTime={analysisTime}
        />
      )}
    </div>
  );
}
