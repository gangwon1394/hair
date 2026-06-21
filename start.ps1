# 거지미용실맵 실행 스크립트
Set-Location "$PSScriptRoot\backend"

if (-not (Test-Path ".env")) {
    Copy-Item "..\\.env.example" ".env"
    Write-Host "⚠️  .env 파일을 생성했습니다. API 키를 입력해 주세요: $PSScriptRoot\.env" -ForegroundColor Yellow
}

Write-Host "📦 패키지 설치 중..." -ForegroundColor Cyan
pip install -r requirements.txt -q

Write-Host "🚀 서버 시작: http://localhost:8000" -ForegroundColor Green
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
