# 외국인 임직원 생애주기 관리 플랫폼

외국인 임직원의 채용부터 퇴사·출국까지 6단계 생애주기를 체크리스트·간트차트로 관리하고,
비자 만료·이탈·산재 같은 상황이 생기면 플레이북·유사 사례·관련 법령으로 대응을 돕는 사내 웹앱입니다.

- 백엔드: Python Flask + SQLite (SQLAlchemy)
- 화면: Bootstrap 5, Chart.js, frappe-gantt (CDN에서 불러오므로 인터넷 연결 필요)

## 실행 방법

Python 3.10 이상이 필요합니다.

```powershell
pip install -r requirements.txt
python run.py
```

브라우저에서 http://127.0.0.1:8000 을 엽니다. 포트를 바꾸려면 `python run.py 5050` 처럼 숫자를 붙입니다.

처음 실행하면 `instance/app.db`가 만들어지고 샘플 데이터(직원 13명, 사례 16건, 법령 19건, 플레이북 7개 등)가 들어갑니다.

### 기본 계정 (초기 비밀번호는 모두 `1234`)

| 구분 | 아이디 | 로그인 주소 |
|---|---|---|
| 시스템 관리자 | `admin` | /admin/login |
| 담당 관리자 | `manager1`, `manager2` | /admin/login |
| 직원 | `emp001` ~ `emp013` | /employee/login |

초기 비밀번호로 로그인하면 상단에 변경 안내가 나옵니다. 운영 전 반드시 바꾸세요.

### 데이터 초기화

```powershell
flask --app run reset-db
```

모든 데이터를 지우고 샘플 데이터를 다시 넣습니다.

### 테스트

```powershell
python -m pytest -q tests
```

## 주요 기능

| 메뉴 | 내용 |
|---|---|
| 고객사 | 고객사(대분류) → 소속 외국인 임직원. 고객사 요청·고려사항·주택 인테리어·계약 조항을 비용과 함께 등록·수정하고, 필수·중요 항목과 계약 만료 임박은 고객사 이름 옆에 표시(마우스를 올리면 내용). 계약서 파일 보관. 대시보드·조직원 목록도 고객사별로 묶어 보여 줌 |
| 연락처·채팅 | 직원마다 전화번호(누르면 전화)와 채팅 버튼. 직원 정보에 WhatsApp·Zalo·Telegram·LINE·Viber·카카오톡 오픈채팅을 등록하면 그 메신저로, 없으면 앱 문의 화면으로 연결 |
| 대시보드·생애주기 | 담당 직원을 단계(카테고리)별로 보고, 한 명을 고르면 출입국 전부터 퇴사까지의 단계, 현재 위치, 처리할 체크리스트(테이블)와 주간 간트를 한 화면에서 확인. 체크하면 바로 완료 처리. '전체 현황'·'단계별 보드'·단계/템플릿 설정은 같은 메뉴 안 탭 |
| 우선순위·D-day | 모든 할 일에 긴급/높음/보통과 D-day 표시. 기한 3일 이내는 긴급, 비자 업무는 **만료 최소 33일 전**을 처리 기준으로 계산 (기준선을 넘기면 긴급). 항목별 수동 지정 가능 |
| 관련 변경 연결 | 할 일과 같은 키워드(또는 같은 법령)를 가진 최근 6개월 법령 개정·새 사례·수정 사례를 테이블의 '관련 변경' 표시와 간트 막대 옆 종 아이콘으로 보여 주고, 누르면 바로 열람 |
| 알림 | 새 사례 등록·사례 수정·법령 개정 시 상단 종 아이콘 알림 + 로그인 후 팝업 ('모두 확인' 또는 '나중에') |
| 간트차트 | 전체/직원별 일정, 막대를 끌어 일정·진행률 변경 → 체크리스트와 양방향 동기화 |
| 사례 | 6개월(반기) 단위·키워드별 보기, 키워드 칩으로 바로 거르기, 전문 검색(FTS5), 유사도 점수(상황 40 · 비자 25 · 국적 15 · 키워드 20) |
| 법령 | 개정·시행 시기 6개월 단위·키워드별 보기, 법령 키워드 관리, 개정 시 연결된 템플릿·플레이북을 "검토 필요"로 표시 |
| 상황 대응 | 상황 등록 → 플레이북 적용 → 체크리스트·업무 자동 생성 → 종료 시 사례로 저장 |
| ESRM | 동기화 상태·이력, 실패 건 재시도 |
| 이력 | 모든 변경 자동 기록 (누가·언제·무엇을, 출처: 사용자/ESRM/시스템) |
| 직원 화면 | 내 진행 단계, 체크리스트, 일정(읽기 전용), 문의, 한국어/영어 전환 |

## 폴더 구조

```
app/
  __init__.py      앱 생성, 블루프린트 등록, 스케줄러, CLI
  models.py        DB 테이블 정의
  services.py      체크리스트·업무 동기화, 단계 이동, 사례 검색 등 핵심 로직
  listeners.py     변경 이력 자동 기록, ESRM 자동 전송
  seed.py          샘플 데이터
  i18n.py          영어 번역
  auth/ admin/ employee/ lifecycle/ gantt/ cases/ laws/ esrm/   화면별 라우트
  ai/              AI 도우미(선택)
templates/         HTML 화면
static/            CSS, JS
tests/             스모크 테스트
instance/          DB, 로그, ESRM 가짜 데이터 (자동 생성)
uploads/           업로드된 문서 (자동 생성)
config.py          설정
run.py             실행 진입점
```

## 설정 (.env)

`.env.example`을 `.env`로 복사해 값을 넣습니다. 비워 두면 기본값으로 동작합니다.

### 데이터베이스 (Supabase)

배포된 웹사이트(Vercel)는 Supabase Postgres 프로젝트 `261207_ETNS_DB`(조직 ETNS, 서울 리전)에 데이터를 저장합니다.

- Vercel 운영 환경 변수 `DATABASE_URL`에 Supabase 트랜잭션 풀러 주소(포트 6543)가 들어 있습니다. Vercel 함수는 `vercel.json`에서 서울(icn1)로 지정했습니다.
- 접속 정보는 앱 폴더의 `.env.supabase`에 있습니다 (git·Vercel 업로드에서 제외). 이 파일을 잃어버리면 Supabase 대시보드 → Project Settings → Database에서 비밀번호를 다시 설정하세요.
- 로컬에서 실행할 때는 `DATABASE_URL`이 없으므로 기존처럼 `instance/app.db`(SQLite)를 씁니다. 로컬에서 Supabase에 붙으려면 `DATABASE_URL`을 `.env`에 넣으면 됩니다.
- 업로드한 직원 서류·고객사 계약서는 Supabase Storage의 비공개 버킷 `uploads`에 저장됩니다 (Vercel 환경 변수 `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`). 로컬에서는 `uploads/` 폴더를 씁니다. Vercel 요청 크기 제한 때문에 한 번에 올릴 수 있는 파일은 약 4MB까지입니다.
- 보안: 모든 표에 RLS를 켜고 Supabase 공개 API(anon·authenticated) 권한을 회수했습니다. 웹앱(테이블 소유자)만 데이터에 접근하며, 앱이 시작될 때 새 표에도 자동으로 적용됩니다.
- 서버 시간대는 `APP_TIMEZONE`(기본 Asia/Seoul)으로 맞춥니다. `/healthz`에서 서버 시각·DB·파일 저장소 상태를 확인할 수 있습니다.

### ESRM 실제 연동

지금은 가짜 응답(Mock)으로 동작합니다. 실제 ESRM으로 바꾸려면:

```
ESRM_MODE=real
ESRM_BASE_URL=https://esrm.example.com/api
ESRM_API_KEY=발급받은키
ESRM_SYNC_INTERVAL_MIN=10
```

실제 API 경로가 다르면 `app/esrm/adapters.py`의 `RealESRMAdapter.ENDPOINTS`만 고치면 됩니다.
충돌 시에는 더 나중에 수정된 쪽(updated_at)이 이깁니다.

### 법령 자동 수집

국가법령정보센터 Open API 인증키(OC)를 `LAW_API_OC`에 넣으면 법령 화면의 "수집" 버튼이 개정 여부를 확인합니다.
수집 로직은 `app/laws/collector.py`에 기본 틀만 있으므로 실제 응답 형식에 맞춰 보완해야 합니다.

### AI 도우미 (선택)

```powershell
pip install anthropic
```

`.env`에 `AI_API_KEY`를 넣으면 상황 대응 상세 화면에 AI 요약·제안이 켜집니다. 키가 없으면 해당 기능만 숨겨집니다.

## 디자인

etners 디자인 가이드를 따릅니다: 서체 Pretendard(제목 Bold 700, 본문 Medium 500, CDN), 대표색 오렌지 `#ff6d2d`·블랙 `#333132`. 색은 `static/css/app.css` 맨 아래 `:root` 변수에서 바꿀 수 있습니다.

## 주의

- 샘플 법령·플레이북 내용은 화면 확인용 예시입니다. 실제 업무에 쓰기 전에 법령 원문과 최신 개정 여부를 반드시 확인하세요.
- 개발 서버(`python run.py`)는 사내 테스트용입니다. 운영 시에는 `FLASK_DEBUG=0`, 강한 `SECRET_KEY`, waitress/gunicorn 같은 WSGI 서버를 사용하세요.
