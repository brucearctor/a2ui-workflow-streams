"""Worker subprocess manager for demo kill/restart."""
from __future__ import annotations

import asyncio
import logging
import os
import signal
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)


class WorkerManager:
    def __init__(self):
        self._process: subprocess.Popen | None = None
        self._backend_dir = Path(__file__).parent.parent.parent  # backend/
        self._external = os.environ.get('WORKER_MODE', 'subprocess') == 'external'

    @property
    def is_running(self) -> bool:
        if self._process is None:
            return False
        return self._process.poll() is None

    @property
    def pid(self) -> int | None:
        if self._process and self.is_running:
            return self._process.pid
        return None

    async def start(self) -> dict:
        if self._external:
            return {'status': 'external_mode', 'message': 'Worker managed externally'}
        if self.is_running:
            return {'status': 'already_running', 'pid': self.pid}

        # Start worker as subprocess
        self._process = subprocess.Popen(
            [sys.executable, '-m', 'src.order_tracking.worker'],
            cwd=str(self._backend_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        # Give it a moment to start
        await asyncio.sleep(1)
        if self.is_running:
            logger.info(f'Worker started with PID {self.pid}')
            return {'status': 'started', 'pid': self.pid}
        else:
            return {'status': 'failed', 'pid': None}

    async def kill(self) -> dict:
        if self._external:
            return {'status': 'external_mode', 'message': 'Worker managed externally — kill via process manager'}
        if not self.is_running:
            return {'status': 'not_running'}

        pid = self.pid
        logger.info(f'Killing worker PID {pid}')
        self._process.send_signal(signal.SIGTERM)

        # Wait for it to die (up to 5 seconds)
        try:
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()

        self._process = None
        return {'status': 'killed', 'pid': pid}

    def status(self) -> dict:
        if self._external:
            return {'running': True, 'mode': 'external', 'pid': None}
        return {
            'running': self.is_running,
            'pid': self.pid,
        }


# Singleton
worker_manager = WorkerManager()
