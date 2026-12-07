import { spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const root = resolve(import.meta.dirname, '..')
const pythonName = process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python'
export const python = resolve(root, '.venv', pythonName)

function installPython() {
  const bundled = process.env.USERPROFILE
    ? resolve(process.env.USERPROFILE, '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe')
    : null
  const choices = [
    ...(process.env.ORTOLAB_PYTHON ? [[process.env.ORTOLAB_PYTHON]] : []),
    ...(process.platform === 'win32' ? [['py', '-3']] : [['python3']]),
    ['python'],
    ...(bundled && existsSync(bundled) ? [[bundled]] : []),
  ]
  for (const [bin, ...args] of choices) {
    const hasRequiredVersion = spawnSync(bin, [...args, '-c', 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'],
      { stdio: 'ignore', windowsHide: true })
    if (hasRequiredVersion.status === 0) return [bin, ...args]
  }
  throw new Error('Python 3.12+ bulunamadı. ORTOLAB_PYTHON ile Python yolunu verebilirsin.')
}

function execute(bin, args, env = process.env) {
  const result = spawnSync(bin, args, { cwd: root, stdio: 'inherit', windowsHide: true, env })
  if (result.error) throw result.error
  return result.status ?? 1
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  try {
    const command = process.argv[2]
    if (command === 'setup') {
      if (!existsSync(python)) {
        const [bin, ...args] = installPython()
        if (execute(bin, [...args, '-m', 'venv', '.venv']) !== 0) throw new Error('Python ortamı oluşturulamadı.')
      }
      process.exitCode = execute(python, ['-m', 'pip', 'install', '-r', 'backend/requirements.txt'])
    } else {
      if (!existsSync(python)) throw new Error('Önce npm run setup ile Python ortamını hazırla.')
      const envFile = resolve(root, '.env')
      if (existsSync(envFile)) process.loadEnvFile(envFile)
      const modules = { start: 'backend.app', migrate: 'backend.migrate', test: 'backend.test.integration' }
      if (!modules[command]) throw new Error('Python komutu tanınmadı.')
      const env = { ...process.env }
      if (command === 'start') delete env.DATABASE_ADMIN_URL
      process.exitCode = execute(python, ['-m', modules[command]], env)
    }
  } catch (error) {
    console.error(error.message)
    process.exitCode = 1
  }
}
