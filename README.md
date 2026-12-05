# 💇 가성비 미용실 찾기 (HairMap)

내 주변 미용실의 **성인 커트 가격**을 지도에서 한눈에 비교하는 웹 서비스입니다.
가격 정보는 사용자 제보로 쌓이고, 가장 저렴한 곳부터 보여 줍니다.

## 주요 기능

- **주변 미용실 검색**: 현재 위치나 입력한 주소 기준 반경 안의 미용실을 네이버 지도에 표시
- **최저가 순 정렬**: 등록된 가격 중 가장 싼 곳부터 목록에 보여 줌
- **가격 제보**: 사용자가 메뉴와 가격을 제보 (3,000원 ~ 200,000원 범위만 허용)
- **가게 제보**: 지도에 없는 미용실을 제보하면 네이버 검색으로 실제 존재를 확인한 뒤 자동 등록하고, 확인이 안 되면 검토 대기로 저장
- **장소 검색**: "강남역", "홍대입구" 같은 장소명이나 주소를 좌표로 변환
- **피드백**: 서비스 의견 접수

## 기술 스택

| 구분 | 사용 기술 |
|---|---|
| 백엔드 | Python, FastAPI, SQLAlchemy, Uvicorn, httpx |
| 데이터베이스 | SQLite |
| 프론트엔드 | HTML, CSS, JavaScript, 네이버 지도 JavaScript API |
| 외부 API | 네이버 검색(지역) API, 네이버 클라우드 플랫폼 Geocoding API |
| 배포 | Docker, Fly.io |

## 폴더 구조

```
hair/
├── backend/
│   ├── main.py          # FastAPI 앱, API 라우트, 프론트엔드 서빙
│   ├── models.py        # DB 모델 (Salon, Price, SalonSuggestion, Feedback)
│   ├── database.py      # DB 연결 설정 (DATABASE_URL 환경변수 지원)
│   ├── naver_api.py     # 네이버 API로 주변 미용실 검색
│   ├── collect_bulk.py  # 미용실 데이터 일괄 수집 스크립트
│   └── requirements.txt
├── frontend/
│   ├── index.html
│   ├── app.js
│   └── style.css
├── .env.example         # 환경변수 예시
├── Dockerfile
├── fly.toml             # Fly.io 배포 설정
└── start.ps1 / run.bat  # 로컬 실행 스크립트 (Windows)
```

## 시작하기

### 1. API 키 발급
- [네이버 개발자센터](https://developers.naver.com/)에서 **검색 API** 애플리케이션 등록 → Client ID / Secret
- [네이버 클라우드 플랫폼](https://console.ncloud.com/)에서 **Maps** 애플리케이션 등록 → 지도 Client ID / Secret

### 2. 환경변수 설정
```bash
cp .env.example backend/.env
```
`backend/.env`에 발급받은 키를 입력합니다.

```
NAVER_CLIENT_ID=...
NAVER_CLIENT_SECRET=...
NAVER_MAP_CLIENT_ID=...
NAVER_MAP_CLIENT_SECRET=...
```

> ⚠️ `backend/.env`는 `.gitignore`에 포함되어 있습니다. 절대 커밋하지 마세요.

### 3. 실행
```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```
브라우저에서 http://localhost:8000 에 접속합니다.

Windows에서는 `start.ps1` 또는 `run.bat`을 실행해도 됩니다.

## 배포 (Fly.io)

```bash
fly volumes create hairmap_data --size 1
fly secrets set NAVER_CLIENT_ID=... NAVER_CLIENT_SECRET=... NAVER_MAP_CLIENT_ID=... NAVER_MAP_CLIENT_SECRET=...
fly deploy
```
SQLite 파일은 볼륨(`/data/hairmap.db`)에 저장됩니다.

## 라이선스

MIT License
