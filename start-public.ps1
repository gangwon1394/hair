Set-Location "$PSScriptRoot\backend"

if (-not (Test-Path ".env")) {
    Copy-Item "..\\.env.example" ".env"
    Write-Host "⚠️  .env 파일을 생성했습니다. API 키를 입력해 주세요: $PSScriptRoot\.env" -ForegroundColor Yellow
}

Write-Host "📦 패키지 설치 중..." -ForegroundColor Cyan
pip install -r requirements.txt -q

Write-Host "🚀 서버 시작 중..." -ForegroundColor Green
$server = Start-Job -ScriptBlock {
    Set-Location $using:PSScriptRoot\backend
    uvicorn main:app --host 0.0.0.0 --port 8000
}

Write-Host "⏳ 서버 준비 대기 중..." -ForegroundColor Cyan
Start-Sleep -Seconds 3

Write-Host ""
Write-Host "🌐 외부 접속 터널 시작 중..." -ForegroundColor Magenta
Write-Host "   아래에 나오는 https://xxxx.trycloudflare.com 주소를 공유하세요" -ForegroundColor Yellow
Write-Host ""

C:\Users\kym01\cloudflared.exe tunnel --url http://localhost:8000

Write-Host ""
Write-Host "터널이 종료되었습니다. 서버도 종료합니다..." -ForegroundColor Red
Stop-Job $server
Remove-Job $server
