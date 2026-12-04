import { defineConfig } from '@playwright/test'
import path from 'node:path'
import { existsSync } from 'node:fs'

const python =
  process.env.FRUITLENS_PYTHON ||
  path.resolve('..', existsSync('../.venv-app') ? '.venv-app' : '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 90000,
  expect: { timeout: 12000 },
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:18761',
    locale: 'ru-RU',
    trace: 'retain-on-failure',
    launchOptions: { executablePath: process.env.FRUITLENS_CHROMIUM || undefined },
  },
  webServer: {
    command: '"' + python + '" tests/server.py',
    url: 'http://127.0.0.1:18761/api/health',
    reuseExistingServer: false,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 5000 },
    timeout: 60000,
  },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1440, height: 940 } } },
    {
      name: 'mobile',
      use: {
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true,
        deviceScaleFactor: 1,
      },
    },
  ],
})
