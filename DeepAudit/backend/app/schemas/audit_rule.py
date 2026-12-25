"""
审计规则 Schema
"""

from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from datetime import datetime


# ==================== 审计规则 ====================

class AuditRuleBase(BaseModel):
    """审计规则基础Schema"""
    rule_code: str = Field(..., min_length=1, max_length=50, description="Identifiant de la règle")
    name: str = Field(..., min_length=1, max_length=200, description="Nom de la règle")
    description: Optional[str] = Field(None, description="Description de la règle")
    category: str = Field(..., description="Catégorie de la règle : security/bug/performance/style/maintainability")
    severity: str = Field("medium", description="Gravité : critical/high/medium/low")
    custom_prompt: Optional[str] = Field(None, description="Prompt de détection personnalisé")
    fix_suggestion: Optional[str] = Field(None, description="Modèle de correction")
    reference_url: Optional[str] = Field(None, max_length=500, description="Lien de référence")
    enabled: bool = Field(True, description="Actif ou non")
    sort_order: int = Field(0, description="Ordre de tri")


class AuditRuleCreate(AuditRuleBase):
    """创建审计规则"""
    pass


class AuditRuleUpdate(BaseModel):
    """更新审计规则"""
    rule_code: Optional[str] = Field(None, min_length=1, max_length=50)
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    category: Optional[str] = None
    severity: Optional[str] = None
    custom_prompt: Optional[str] = None
    fix_suggestion: Optional[str] = None
    reference_url: Optional[str] = None
    enabled: Optional[bool] = None
    sort_order: Optional[int] = None


class AuditRuleResponse(AuditRuleBase):
    """审计规则响应"""
    id: str
    rule_set_id: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ==================== 审计规则集 ====================

class AuditRuleSetBase(BaseModel):
    """审计规则集基础Schema"""
    name: str = Field(..., min_length=1, max_length=100, description="Nom de l'ensemble de règles")
    description: Optional[str] = Field(None, description="Description de l'ensemble de règles")
    language: str = Field("all", description="Langage concerné")
    rule_type: str = Field("custom", description="Type d'ensemble de règles : security/quality/performance/custom")
    severity_weights: Optional[Dict[str, int]] = Field(
        default_factory=lambda: {"critical": 10, "high": 5, "medium": 2, "low": 1},
        description="Pondération des gravités"
    )
    is_active: bool = Field(True, description="Actif ou non")
    sort_order: int = Field(0, description="Ordre de tri")


class AuditRuleSetCreate(AuditRuleSetBase):
    """创建审计规则集"""
    rules: Optional[List[AuditRuleCreate]] = Field(default_factory=list, description="Liste des règles")


class AuditRuleSetUpdate(BaseModel):
    """更新审计规则集"""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    language: Optional[str] = None
    rule_type: Optional[str] = None
    severity_weights: Optional[Dict[str, int]] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None


class AuditRuleSetResponse(AuditRuleSetBase):
    """审计规则集响应"""
    id: str
    is_default: bool = False
    is_system: bool = False
    created_by: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    rules: List[AuditRuleResponse] = Field(default_factory=list)
    rules_count: int = 0
    enabled_rules_count: int = 0

    class Config:
        from_attributes = True


class AuditRuleSetListResponse(BaseModel):
    """审计规则集列表响应"""
    items: List[AuditRuleSetResponse]
    total: int


class AuditRuleSetImport(BaseModel):
    """规则集导入格式"""
    name: str
    description: Optional[str] = None
    language: str = "all"
    rule_type: str = "custom"
    severity_weights: Optional[Dict[str, int]] = None
    rules: List[AuditRuleCreate]
