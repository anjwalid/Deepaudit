"""
提示词模板 Schema
"""

from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from datetime import datetime


class PromptTemplateBase(BaseModel):
    """提示词模板基础Schema"""
    name: str = Field(..., min_length=1, max_length=100, description="Nom du modèle")
    description: Optional[str] = Field(None, description="Description du modèle")
    template_type: str = Field("system", description="Type de modèle : system/user/analysis")
    content_fr: Optional[str] = Field(None, description="Prompt en français")
    content_en: Optional[str] = Field(None, description="Prompt en anglais")
    variables: Optional[Dict[str, str]] = Field(default_factory=dict, description="Description des variables du modèle")
    is_active: bool = Field(True, description="Actif ou non")
    sort_order: int = Field(0, description="Ordre de tri")


class PromptTemplateCreate(PromptTemplateBase):
    """创建提示词模板"""
    pass


class PromptTemplateUpdate(BaseModel):
    """更新提示词模板"""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    template_type: Optional[str] = None
    content_fr: Optional[str] = None
    content_en: Optional[str] = None
    variables: Optional[Dict[str, str]] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None


class PromptTemplateResponse(PromptTemplateBase):
    """提示词模板响应"""
    id: str
    is_default: bool = False
    is_system: bool = False
    created_by: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PromptTemplateListResponse(BaseModel):
    """提示词模板列表响应"""
    items: List[PromptTemplateResponse]
    total: int


class PromptTestRequest(BaseModel):
    """提示词测试请求"""
    content: str = Field(..., description="Contenu du prompt")
    language: str = Field("python", description="Langage de programmation")
    code: str = Field(..., description="Code de test")
    output_language: str = Field("fr", description="Langue de sortie : fr/en")


class PromptTestResponse(BaseModel):
    """提示词测试响应"""
    success: bool
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    execution_time: Optional[float] = None
