import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const BACKEND_DIR = path.resolve(__dirname, 'backend');
const BACKEND_HOST = '127.0.0.1';
const BACKEND_PORT = 8002;

function isPortListening(host, port) {
  return new Promise((resolve) => {
    const socket = net.createConnection({ host, port });
    socket.once('connect', () => {
      socket.destroy();
      resolve(true);
    });
    socket.once('error', () => {
      socket.destroy();
      resolve(false);
    });
  });
}

function resolvePythonExecutable() {
  const candidates = process.platform === 'win32'
    ? [
        path.join(__dirname, '.venv', 'Scripts', 'python.exe'),
        path.join(BACKEND_DIR, '.venv', 'Scripts', 'python.exe'),
        'python',
      ]
    : [
        path.join(__dirname, '.venv', 'bin', 'python3'),
        path.join(BACKEND_DIR, '.venv', 'bin', 'python3'),
        'python3',
      ];
  for (const candidate of candidates) {
    if (candidate === 'python' || candidate === 'python3' || fs.existsSync(candidate)) {
      return candidate;
    }
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

function backendLauncherPlugin() {
  let child = null;
  return {
    name: 'formax-fastapi-launcher',
    apply: 'serve',
    async configureServer(server) {
      const alreadyRunning = await isPortListening(BACKEND_HOST, BACKEND_PORT);
      if (alreadyRunning) return;

      const pythonBin = resolvePythonExecutable();
      child = spawn(
        pythonBin,
        ['-m', 'uvicorn', 'app.main:app', '--host', BACKEND_HOST, '--port', String(BACKEND_PORT)],
        {
          cwd: BACKEND_DIR,
          stdio: 'inherit',
        },
      );

      child.on('error', (err) => {
        console.error('[FormaX] Failed to launch FastAPI backend:', err.message);
      });

      const stopChild = () => {
        if (child && !child.killed) {
          child.kill('SIGTERM');
          child = null;
        }
      };

      server.httpServer?.once('close', stopChild);
      process.once('exit', stopChild);
    },
  };
}

function resolveEnvMockOverride() {
  const envPath = path.join(__dirname, '.env');
  if (!fs.existsSync(envPath)) return undefined;
  const lines = fs.readFileSync(envPath, 'utf8').split(/\r?\n/);
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const match = /^VITE_USE_MOCK\s*=\s*(.*)$/.exec(trimmed);
    if (match) {
      return match[1].trim().replace(/^["']|["']$/g, '');
    }
  }
  return undefined;
}

const explicitEnvMock = resolveEnvMockOverride();

export default defineConfig({
  plugins: [react(), backendLauncherPlugin()],
  ...(explicitEnvMock !== undefined
    ? {
        define: {
          'import.meta.env.VITE_USE_MOCK': JSON.stringify(explicitEnvMock),
        },
      }
    : {}),
  server: {
    host: '0.0.0.0',
    port: 3000,
    proxy: { '/api': { target: `http://${BACKEND_HOST}:${BACKEND_PORT}`, changeOrigin: true } },
  },
});