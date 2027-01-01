from fastapi import APIRouter, Depends

from app.api import deps
from app.api.v1.endpoints import auth, users, projects, tasks, scan, members, config, database, prompts, rules, agent_tasks, fix_reviews, schedules, ssh_keys, administration, ai_model, load

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(projects.router, prefix="/projects", tags=["projects"])
api_router.include_router(members.router, prefix="/projects", tags=["members"])
api_router.include_router(tasks.router, prefix="/tasks", tags=["tasks"])
api_router.include_router(scan.router, prefix="/scan", tags=["scan"])
api_router.include_router(ai_model.router, prefix="/model", tags=["model"])
api_router.include_router(load.router, prefix="/load", tags=["load"])
api_router.include_router(config.router, prefix="/config", tags=["config"])
# Sauvegarde personnelle partielle et effacement définitif : réservés aux administrateurs.
api_router.include_router(database.router, prefix="/database", tags=["database"], dependencies=[Depends(deps.get_current_admin)])
api_router.include_router(prompts.router, prefix="/prompts", tags=["prompts"])
api_router.include_router(rules.router, prefix="/rules", tags=["rules"])
api_router.include_router(agent_tasks.router, prefix="/agent-tasks", tags=["agent-tasks"])
api_router.include_router(fix_reviews.router, prefix="/fix-reviews", tags=["fix-reviews"])
api_router.include_router(schedules.router, prefix="/schedules", tags=["schedules"])
api_router.include_router(ssh_keys.router, prefix="/ssh-keys", tags=["ssh-keys"])
api_router.include_router(administration.router, tags=["administration"])
