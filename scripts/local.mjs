import { spawn, spawnSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, readdirSync, unlinkSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { python } from './python.mjs'

const root = resolve(import.meta.dirname, '..')
const envFile = resolve(root, '.env')
if (existsSync(envFile)) process.loadEnvFile(envFile)
const local = resolve(root, '.local')
let ownedCluster

function run(binary, args, options = {}) {
  const result = spawnSync(binary, args, { stdio: 'inherit', windowsHide: true, ...options })
  if (result.error) throw result.error
  if (result.status !== 0) throw new Error(binary + ' işlemi tamamlanamadı.')
}

function pgBin() {
  if (process.env.PG_BIN) return process.env.PG_BIN
  if (process.platform !== 'win32') return ''
  const installs = 'C:/Program Files/PostgreSQL'
  if (!existsSync(installs)) return ''
  const version = readdirSync(installs)
    .filter((name) => /^\d+$/.test(name))
    .sort((a, b) => Number(b) - Number(a))
    .find((name) => existsSync(resolve(installs, name, 'bin/pg_ctl.exe')))
  return version ? resolve(installs, version, 'bin') : ''
}

function localDatabase() {
  mkdirSync(local, { recursive: true, mode: 0o700 })
  const database = resolve(local, 'postgres')
  const settings = resolve(local, 'database.json')
  const ownsData = existsSync(resolve(database, 'PG_VERSION'))
  if (!existsSync(settings) && ownsData) throw new Error('Yerel veritabanı ayar dosyası bulunamadı.')
  const config = existsSync(settings)
    ? JSON.parse(readFileSync(settings, 'utf8'))
    : { password: randomBytes(24).toString('hex'), port: Number(process.env.LOCAL_PG_PORT || 55439) }
  if (!existsSync(settings)) writeFileSync(settings, JSON.stringify(config), { flag: 'wx', mode: 0o600 })

  const bin = pgBin()
  const executable = (name) => bin ? resolve(bin, name + (process.platform === 'win32' ? '.exe' : '')) : name
  const ctl = executable('pg_ctl')
  if (!ownsData) {
    const secret = resolve(local, 'init-password.txt')
    writeFileSync(secret, config.password + '\n', { flag: 'wx', mode: 0o600 })
    try {
      run(executable('initdb'), [
        '-D', database, '--locale=C', '--encoding=UTF8', '--username=ortolab',
        '--auth=scram-sha-256', '--pwfile=' + secret, '--no-instructions',
      ])
    } finally {
      unlinkSync(secret)
    }
  }
  if (spawnSync(ctl, ['-D', database, 'status'], { stdio: 'ignore', windowsHide: true }).status !== 0) {
    run(ctl, ['-D', database, '-l', resolve(local, 'postgres.log'), '-o', '-h 127.0.0.1 -p ' + config.port, '-w', 'start'])
    ownedCluster = { ctl, database }
  }
  const runtimePath = resolve(local, 'runtime-database.json')
  if (!existsSync(runtimePath)) {
    writeFileSync(runtimePath, JSON.stringify({ password: randomBytes(24).toString('hex') }), { flag: 'wx', mode: 0o600 })
  }
  const runtime = JSON.parse(readFileSync(runtimePath, 'utf8'))
  process.env.DATABASE_ADMIN_URL = 'postgresql://ortolab:' + config.password + '@127.0.0.1:' + config.port + '/postgres'
  process.env.DATABASE_URL = 'postgresql://ortolab_runtime:' + runtime.password + '@127.0.0.1:' + config.port + '/postgres'
}

let child
try {
  if (!existsSync(python)) throw new Error('Önce npm run setup ile Python ortamını hazırla.')
  const useLocal = !process.env.DATABASE_URL
  if (useLocal) localDatabase()
  process.env.APP_DEMO ??= '1'
  if (process.env.DATABASE_ADMIN_URL) run(python, ['-m', 'backend.migrate'], { cwd: root })
  const env = { ...process.env }
  delete env.DATABASE_ADMIN_URL
  if (useLocal) run(python, ['-m', 'backend.storage'], { cwd: root, env })
  const ui = resolve(root, 'arayuz')
  run(process.execPath, [resolve(ui, 'node_modules/vite/bin/vite.js'), 'build', '--configLoader', 'native'], { cwd: ui })
  child = spawn(python, ['-m', 'backend.app'], {
    cwd: root, stdio: 'inherit', windowsHide: true, env,
  })
  const halt = () => { if (child.exitCode === null && !child.killed) child.kill('SIGTERM') }
  process.once('SIGINT', halt)
  process.once('SIGTERM', halt)
  process.exitCode = await new Promise((resolve, reject) => {
    child.once('exit', (code) => resolve(code || 0))
    child.once('error', reject)
  })
} catch (error) {
  console.error('Yerel OrtoLab başlatılamadı:', error.message)
  process.exitCode = 1
} finally {
  if (ownedCluster) {
    const { ctl, database } = ownedCluster
    spawnSync(ctl, ['-D', database, '-m', 'fast', '-w', 'stop'], { stdio: 'inherit', windowsHide: true })
  }
}
