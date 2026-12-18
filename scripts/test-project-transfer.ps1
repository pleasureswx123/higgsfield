# 本地回归入口。只在本机 PostgreSQL 临时 schema 中测试，不连接发布服务器。
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$previous = $env:HF_RUN_DB_TESTS
Push-Location -LiteralPath (Join-Path $root 'ruoyi-fastapi-backend')
try {
    $python = '.\.venv\Scripts\python.exe'
    & $python -c "from config.database import build_async_sqlalchemy_database_url as url; import sys; sys.exit(0 if url().host in ('localhost','127.0.0.1','::1') else 1)"
    if ($LASTEXITCODE) { throw '请检查本地 Python 环境及 PostgreSQL 地址，仅允许回环地址。' }
    $env:HF_RUN_DB_TESTS = '1'
    & $python -m pytest -q --tb=short --disable-warnings --show-capture=no -rs `
        tests/test_higgsfield_asset_copy_unit.py tests/test_higgsfield_element_copy.py `
        tests/test_higgsfield_folders.py tests/test_higgsfield_folder_counts.py `
        tests/test_higgsfield_asset_lifecycle.py tests/test_higgsfield_project_permissions.py
    if ($LASTEXITCODE) { throw '后端复制、移动或权限测试未通过。' }
    Set-Location -LiteralPath (Join-Path $root 'higgsfield-frontend')
    node --test tests/asset-move.test.cjs tests/folder-requests.test.cjs tests/folder-batch-restore.test.cjs `
        tests/element-copy.test.cjs tests/element-batch-copy.test.cjs tests/element-commands.test.cjs
    if ($LASTEXITCODE) { throw '前端目录或元素操作测试未通过。' }
    & .\node_modules\.bin\vue-tsc.cmd --noEmit
    if ($LASTEXITCODE) { throw '制作端类型检查未通过。' }
} finally {
    $env:HF_RUN_DB_TESTS = $previous
    Pop-Location
}
