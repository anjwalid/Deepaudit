/** Réglages personnels. Le modèle d'IA est commun : voir `aiModel.ts`. */
export interface OtherSettings {
  githubToken: string;
  gitlabToken: string;
  giteaToken: string;
  bitbucketToken: string;
  gitblitToken: string;
  maxAnalyzeFiles: number;
  llmConcurrency: number;
  llmGapMs: number;
  outputLanguage: string;
}

export interface UserConfigUpdate {
  otherConfig: Partial<OtherSettings>;
}

export interface UserConfigResponse {
  otherConfig: Partial<OtherSettings>;
  id: string;
  user_id: string;
  created_at: string;
  updated_at?: string;
}
