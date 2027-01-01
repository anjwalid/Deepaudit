"""Attendre la file pendant un test."""

import asyncio

from app.services import work_queue


async def queue_empty():
    """Attendre la fin des audits en cours et de ceux qu'ils font démarrer."""
    while work_queue._tasks:
        await asyncio.gather(*work_queue._tasks)
