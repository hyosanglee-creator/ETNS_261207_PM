# 개발요청서 (PRD) — 외국인 임직원 생애주기 관리 플랫폼

| 항목 | 내용 |
|---|---|
| 문서 버전 | v1.0 |
| 작성일 | 2026-12-07 |
| 프로젝트명 | 외국인 임직원 생애주기 관리 플랫폼 (가칭 FLM: Foreign-employee Lifecycle Manager) |
| 기술 기반 | Python Flask + SQLite |
| 저장 폴더 | `C:\Users\ETNERS\Desktop\etners 웹앱 - 이효상` |
| 문서 상태 | 초안 (개발 착수용) |

---

## 1. 개요

### 1.1 배경
외국인 임직원은 채용 → 비자 발급 → 입국 → 온보딩 → 재직(체류 연장·비자 변경) → 이동·재계약 → 퇴사·출국까지 내국인보다 훨씬 많은 행정 절차와 법정 기한을 거친다. 현재는 담당자 개인의 경험과 엑셀에 기대고 있어 다음 문제가 생긴다.

- 비자 만료, 신고 기한 등 **법정 기한을 놓칠 위험**
- 담당자가 바뀌면 **이력이 끊겨 업무가 단절**됨
- 무단 이탈·산재 같은 **돌발 상황에서 참고할 과거 사례가 없음**
- 법령 개정 내용이 **체크리스트와 업무 절차에 늦게 반영**됨
- ESRM과 수작업으로 **이중 입력**

### 1.2 목표
| 목표 | 측정 지표 (KPI) |
|---|---|
| 업무 효율성 | 직원 1인당 단계별 행정 처리 시간 30% 단축, ESRM 이중 입력 0건 |
| 대응력 | 돌발 상황 발생 시 처리 경로 확인까지 5분 이내 |
| 관리 연속성 | 모든 변경의 100% 이력 기록, 담당자 교체 후 추가 인수인계 없이 업무 이어받기 |
| 법령 준수 | 비자 만료·법정 기한 미준수 0건 |

### 1.3 범위
**포함 (In Scope)**
- 관리자·직원 웹 화면 (PC, 태블릿)
- 생애주기 단계·체크리스트·간트 업무 관리
- ESRM 연동 어댑터 (1차는 Mock, 설정만 바꾸면 실제 API로 전환)
- 사례 DB, 법령 DB, 플레이북(상황별 해결 방안)
- 활동 이력 자동 기록, CSV 가져오기·내보내기

**제외 (Out of Scope, 향후 확장)**
- 모바일 네이티브 앱
- 실제 ESRM·국가법령정보센터 API 운영 연동 (구조만 준비)
- AI 기반 요약·추천의 실제 동작 (구조만 준비)
- 이메일·SMS·메신저 알림 발송

---

## 2. 사용자와 권한

### 2.1 사용자 유형
| 역할 | 설명 | 주요 업무 |
|---|---|---|
| 관리자 (admin) | 인사·외국인 관리 담당자 | 전체 직원 관리, 단계 전환, 체크리스트·업무 처리, 사례·법령·플레이북 관리, ESRM 동기화 |
| 직원 (employee) | 외국인 임직원 본인 | 본인 정보 확인·연락처 수정, 본인 체크리스트 확인·서류 업로드, 문의 남기기 |

### 2.2 권한 매트릭스
| 기능 | 관리자 | 직원 |
|---|:-:|:-:|
| 관리자 대시보드 | ● | ✕ (403) |
| 직원 대시보드 | – | ● (본인) |
| 직원 목록·등록·수정·비활성 | ● | ✕ |
| 직원 상세 | ● (전체) | ● (본인만) |
| 생애주기 단계 정의 수정 | ● | ✕ |
| 체크리스트 조회 | ● (전체) | ● (본인만) |
| 체크리스트 상태 변경 | ● | ✕ (서류 업로드만 가능) |
| 간트차트 | ● (전체, 드래그 수정) | ● (본인, 읽기 전용) |
| 사례·법령·플레이북·상황 대응 | ● | ✕ |
| ESRM 동기화 | ● | ✕ |
| 활동 이력 검색 | ● | ✕ |
| 문의 남기기 | 조회·답변 | 작성 |

- 로그인하지 않은 사용자는 로그인 화면 외 모든 페이지 접근 불가 (해당 역할 로그인 화면으로 이동)
- 로그인했지만 역할이 다르거나 다른 직원의 데이터에 접근하면 **403**

---

## 3. 기술 스택

| 구분 | 사용 기술 |
|---|---|
| 언어 | Python 3.10 이상 |
| 웹 프레임워크 | Flask 3.x (Blueprint로 기능별 모듈 분리, Application Factory 패턴) |
| ORM | Flask-SQLAlchemy 3.x |
| 인증 | Flask-Login, Werkzeug 비밀번호 해시 |
| 폼·CSRF | Flask-WTF |
| 다국어 | Flask-Babel 또는 자체 JSON 사전 (한국어/영어) |
| 스케줄러 | APScheduler (주기적 ESRM 동기화, 지연 상태 자동 갱신) |
| DB | SQLite 3 (FTS5 사용) |
| 템플릿 | Jinja2 |
| UI | Bootstrap 5, Bootstrap Icons (CDN) |
| 차트 | Chart.js (CDN) |
| 간트 | frappe-gantt (CDN) |
| 외부 연동 | requests (ESRM 실제 어댑터, 법령 API 수집기) |

**requirements.txt (예정)**
```
Flask
Flask-SQLAlchemy
Flask-Login
Flask-WTF
Flask-Babel
APScheduler
requests
python-dotenv
```

---

## 4. 시스템 구조

### 4.1 폴더 구조
모든 소스, DB 파일, 업로드 파일은 저장 폴더 안에 만든다.

```
etners 웹앱 - 이효상/
├── run.py                    # 실행 진입점 (python run.py)
├── config.py                 # 환경 설정 (DB 경로, ESRM, 법령 API, AI 키 등)
├── requirements.txt
├── README.md
├── .env.example              # 실제 키 입력용 예시
├── instance/
│   └── app.db                # SQLite DB (최초 실행 시 자동 생성)
├── uploads/                  # 직원 제출 서류, 체크리스트 첨부
│   └── <employee_id>/
├── app/
│   ├── __init__.py           # create_app(), 블루프린트 등록, DB 초기화·seed
│   ├── extensions.py         # db, login_manager, scheduler, csrf
│   ├── models/               # SQLAlchemy 모델
│   ├── listeners.py          # activity_logs 자동 기록 이벤트 리스너
│   ├── seed.py               # 샘플 데이터 입력
│   ├── utils/                # 권한 데코레이터, 날짜 계산, 유사도 점수, i18n
│   ├── auth/                 # 로그인·로그아웃 (관리자/직원 분리)
│   ├── admin/                # 관리자 대시보드, 조직원 관리, 이력, 문의
│   ├── employee/             # 직원 대시보드, 내 정보, 내 체크리스트, 문의
│   ├── lifecycle/            # 단계 정의, 체크리스트 템플릿·항목, 단계 전환
│   ├── gantt/                # 간트 화면, 업무 API
│   ├── cases/                # 사례 등록·검색·유사도
│   ├── laws/                 # 법령, 플레이북, 상황 대응, 법령 수집기
│   ├── esrm/                 # 어댑터(base/mock/real), 동기화 서비스, 화면
│   └── ai/                   # (선택) AI 요약·추천 어댑터 자리
├── templates/
│   ├── base.html             # 사이드바 레이아웃
│   ├── auth/ admin/ employee/ lifecycle/ gantt/ cases/ laws/ esrm/ errors/
└── static/
    ├── css/app.css
    ├── js/ (dashboard.js, gantt.js, situation.js)
    └── i18n/ (ko.json, en.json)
```

### 4.2 아키텍처 원칙
- **Application Factory**: `create_app()`에서 설정 로드 → 확장 초기화 → 블루프린트 등록 → `db.create_all()` → DB가 비어 있으면 seed
- **서비스 계층 분리**: 라우트는 요청·응답만 담당하고, 체크리스트 생성, 단계 전환, 동기화, 유사도 계산은 `services.py`에 둔다
- **어댑터 패턴**: ESRM, 법령 수집, AI는 추상 클래스 + Mock 구현 + Real 구현으로 만들고 config 값으로 선택
- **STEP마다 실행 가능 상태 유지**: 각 STEP 완료 시 `python run.py`로 실행되고 기존 기능이 깨지지 않아야 함

---

## 5. 데이터베이스 설계

> 공통 컬럼: 모든 주요 테이블에 `created_at`, `updated_at` (DATETIME)을 둔다. 날짜는 `DATE`, 시각은 `DATETIME`. 목록형 값(태그, 비자 목록 등)은 JSON 문자열(TEXT)로 저장한다.

### 5.1 ERD 요약
```
users ─1:1─ employees ─N:1─ lifecycle_stages
                │  └─N:1─ users(담당 관리자)
                ├─1:N─ checklist_items ─N:1─ checklist_templates ─N:1─ lifecycle_stages
                │            └─1:1─ tasks (연결)            └─N:1─ laws
                ├─1:N─ tasks (자기참조: 선행 업무)
                ├─1:N─ activity_logs
                ├─1:N─ inquiries
                └─1:N─ situations ─N:1─ playbooks ─N:M─ laws
cases ─N:M─ laws,  cases ─N:1─ employees(선택)
documents (첨부파일) ─N:1─ checklist_items / employees
esrm_sync_logs (독립)
```

### 5.2 테이블 정의

**users** — 로그인 계정
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| login_id | VARCHAR(50) UNIQUE | 로그인 ID |
| password_hash | VARCHAR(255) | Werkzeug 해시 (평문 저장 금지) |
| role | VARCHAR(20) | `admin` / `employee` |
| employee_id | INTEGER FK → employees.id NULL | 직원 계정일 때 연결 |
| name | VARCHAR(50) | 표시 이름 (관리자용) |
| is_active | BOOLEAN | |
| last_login_at | DATETIME | |

**employees** — 외국인 임직원
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| emp_no | VARCHAR(20) UNIQUE | 사번 |
| name_ko / name_en | VARCHAR(100) | 이름(한글/영문) |
| nationality | VARCHAR(50) | 국적 |
| department / position | VARCHAR(50) | 부서 / 직급 |
| hire_date | DATE | 입사일 |
| entry_date | DATE NULL | 입국일 |
| visa_type | VARCHAR(10) | E-7, E-9, D-10, F-2, F-4, F-5, H-2 등 |
| visa_expiry | DATE | 비자(체류기간) 만료일 |
| contract_end | DATE NULL | 계약 만료일 |
| resignation_date | DATE NULL | 퇴사(예정)일 |
| address | VARCHAR(200) | 체류지 |
| phone / email | VARCHAR | 연락처 |
| language | VARCHAR(10) | 선호 언어 (ko, en, vi, ne, uz …) |
| current_stage_id | INTEGER FK → lifecycle_stages.id | 현재 단계 |
| manager_id | INTEGER FK → users.id | 담당 관리자 |
| esrm_id | VARCHAR(50) NULL | ESRM 측 식별자 |
| is_active | BOOLEAN | 삭제 대신 비활성 처리 |

**lifecycle_stages** — 생애주기 단계
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| code | VARCHAR(20) UNIQUE | RECRUIT, ENTRY, ONBOARD, EMPLOY, MOVE, EXIT |
| name_ko / name_en | VARCHAR(100) | 단계명 |
| order_no | INTEGER | 순서 |
| description | TEXT | |
| color | VARCHAR(20) | 화면 표시 색 |

**checklist_templates** — 단계별 기본 체크리스트
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| stage_id | INTEGER FK → lifecycle_stages.id | |
| title / description | VARCHAR / TEXT | 항목명 / 설명·처리 방법 |
| base_date_type | VARCHAR(20) | 기준일: `hire_date`, `entry_date`, `visa_expiry`, `contract_end`, `resignation_date`, `stage_start` |
| offset_days | INTEGER | 기준일 대비 기한 (음수 = D-n, 양수 = D+n) |
| duration_days | INTEGER | 간트 업무 기간 (기본 7) |
| required_docs | TEXT(JSON) | 필요 서류 목록 |
| law_id | INTEGER FK → laws.id NULL | 관련 법령 |
| guide_url | VARCHAR NULL | 처리 방법 바로가기 (하이코리아 등) |
| order_no | INTEGER | |
| needs_review | BOOLEAN | 법령 개정 시 "검토 필요" 표시 |
| is_active | BOOLEAN | |

**checklist_items** — 직원별 실제 체크리스트
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| employee_id | INTEGER FK | |
| template_id | INTEGER FK NULL | 플레이북에서 만든 항목은 NULL |
| stage_id | INTEGER FK | |
| situation_id | INTEGER FK NULL | 상황 대응으로 생성된 경우 |
| title / description | | 템플릿에서 복사 |
| status | VARCHAR(20) | `pending`(대기) / `in_progress`(진행) / `done`(완료) / `overdue`(지연) |
| due_date | DATE | 자동 계산 |
| completed_at | DATE NULL | |
| assignee_id | INTEGER FK → users.id | 담당자 |
| required_docs | TEXT(JSON) | |
| law_id | INTEGER FK NULL | |
| task_id | INTEGER FK → tasks.id NULL | 연결된 간트 업무 |
| memo | TEXT | |

**documents** — 첨부·업로드 파일
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| employee_id | INTEGER FK | |
| checklist_item_id | INTEGER FK NULL | |
| doc_name | VARCHAR | 서류명 |
| file_path | VARCHAR | `uploads/` 기준 상대 경로 |
| original_name | VARCHAR | |
| uploaded_by | INTEGER FK → users.id | |
| uploaded_at | DATETIME | |

**tasks** — 간트 업무
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| employee_id | INTEGER FK | |
| stage_id | INTEGER FK | |
| name | VARCHAR | 업무명 |
| start_date / end_date | DATE | |
| progress | INTEGER | 0~100 |
| depends_on_id | INTEGER FK → tasks.id NULL | 선행 업무 |
| assignee_id | INTEGER FK → users.id | |
| checklist_item_id | INTEGER FK NULL | 연결 체크리스트 (양방향) |
| status | VARCHAR(20) | 체크리스트와 동일 체계 |

**activity_logs** — 변경 이력
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| created_at | DATETIME | 언제 |
| user_id | INTEGER FK NULL | 누가 (시스템·ESRM이면 NULL) |
| actor_name | VARCHAR | 작업자 표시명 (`system`, `ESRM` 포함) |
| employee_id | INTEGER FK NULL | 관련 직원 |
| entity_type | VARCHAR | employee / checklist_item / task / case / law / playbook … |
| entity_id | INTEGER | |
| action | VARCHAR | create / update / delete / status_change / stage_change / sync … |
| field_name | VARCHAR NULL | 변경 필드 |
| old_value / new_value | TEXT | 이전 값 → 변경 값 |
| source | VARCHAR | `manual` / `esrm` / `system` / `scheduler` |
| description | TEXT | 사람이 읽는 요약 |

**cases** — 사례
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| title | VARCHAR | |
| situation_type | VARCHAR | 상황 유형 코드 (6.12 참고) |
| nationality / visa_type | VARCHAR | |
| occurred_on | DATE | 발생일 |
| description | TEXT | 상황 설명 |
| response | TEXT | 대응 내용 |
| result | TEXT | 결과 |
| outcome | VARCHAR | success / partial / fail |
| duration_days | INTEGER | 소요 기간 |
| tags | TEXT(JSON) | |
| employee_id | INTEGER FK NULL | 원본 직원 (개인정보는 화면에서 익명 처리 가능) |
| source_entity | VARCHAR NULL | 생성 출처 (checklist_item:12 등) |
| law_ids | 관계 테이블 `case_laws` | |

- **cases_fts** (FTS5 가상 테이블): title, description, response, result, tags — `cases` INSERT/UPDATE/DELETE 트리거로 동기화

**laws** — 법령·규제
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| name | VARCHAR | 법령명 |
| article | VARCHAR | 조항 |
| summary | TEXT | 요약 |
| enforced_on | DATE | 시행일 |
| amended_on | DATE NULL | 개정일 |
| source_url | VARCHAR | 출처 URL |
| affected_visas | TEXT(JSON) | 영향받는 비자 |
| affected_stages | TEXT(JSON) | 영향받는 단계 코드 |
| deadline_rule | VARCHAR NULL | 법정 기한 설명 (예: "변경 사유 발생일부터 15일 이내") |
| external_id | VARCHAR NULL | 법령정보센터 법령 ID (자동 수집용) |

**playbooks** — 상황별 해결 방안
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| situation_type | VARCHAR UNIQUE | |
| title | VARCHAR | |
| steps | TEXT(JSON) | `[{order, title, description, offset_days, duration_days, assignee_role, docs}]` |
| required_docs | TEXT(JSON) | |
| contacts | TEXT(JSON) | 연락 기관 `[{name, phone, url, note}]` |
| law_ids | 관계 테이블 `playbook_laws` | |
| needs_review | BOOLEAN | |

**situations** — 상황 발생 기록
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| employee_id | INTEGER FK | |
| situation_type | VARCHAR | |
| description | TEXT | |
| playbook_id | INTEGER FK NULL | |
| status | VARCHAR | open / in_progress / closed |
| ai_summary | TEXT NULL | (선택) AI 요약 |
| created_by | INTEGER FK | |

**inquiries** — 직원 문의
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| employee_id | INTEGER FK | |
| manager_id | INTEGER FK | |
| subject / content | | |
| status | VARCHAR | open / answered |
| answer | TEXT NULL | |
| answered_at | DATETIME NULL | |

**esrm_sync_logs** — ESRM 동기화 기록
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| synced_at | DATETIME | 시각 |
| direction | VARCHAR | `outbound`(→ESRM) / `inbound`(ESRM→) |
| trigger | VARCHAR | auto / manual / scheduler |
| entity_type / entity_id | | 대상 |
| status | VARCHAR | success / failed |
| payload | TEXT | 송수신 데이터 요약 |
| error_message | TEXT NULL | |
| retry_count | INTEGER | |

---

## 6. 기능 요구사항

> 요구사항 ID 규칙: `FR-<STEP>-<번호>`. 우선순위 — **M**: 필수, **S**: 권장, **C**: 선택.

### STEP 1. 프로젝트 구조 설계
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-1-1 | 4.1의 폴더 구조와 블루프린트 8개(auth, admin, employee, lifecycle, gantt, cases, laws, esrm)를 만든다 | M |
| FR-1-2 | `config.py`에 `Config`, `DevelopmentConfig` 클래스와 DB 경로(`instance/app.db`), 업로드 경로, ESRM·법령 API·AI 설정 항목을 둔다. 민감 정보는 `.env`로 덮어쓸 수 있게 한다 | M |
| FR-1-3 | `run.py` 실행 시 개발 서버가 `http://127.0.0.1:5000`에서 뜨고, `/`는 로그인 상태에 따라 알맞은 대시보드 또는 로그인 선택 화면으로 이동한다 | M |
| FR-1-4 | `requirements.txt`, `README.md` 작성 | M |

### STEP 2. 데이터베이스 스키마
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-2-1 | 5장의 모든 테이블과 관계를 SQLAlchemy 모델로 정의한다 | M |
| FR-2-2 | 최초 실행 시 `instance/`, `uploads/` 폴더와 테이블을 자동 생성한다 | M |
| FR-2-3 | DB가 비어 있을 때만 seed를 실행한다 (재실행 시 중복 입력 없음). `flask reset-db` CLI 명령으로 초기화·재입력 가능 | M |
| FR-2-4 | FTS5 가상 테이블과 동기화 트리거를 생성한다. FTS5를 쓸 수 없는 환경이면 LIKE 검색으로 자동 대체한다 | M |

### STEP 3. 로그인 및 권한
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-3-1 | 관리자 로그인 `/admin/login`, 직원 로그인 `/employee/login`을 분리한다. 관리자 화면에서 직원 계정으로, 직원 화면에서 관리자 계정으로 로그인하면 거부한다 | M |
| FR-3-2 | 초기 비밀번호는 모두 `1234`, DB에는 해시로 저장한다 | M |
| FR-3-3 | 샘플 계정: 관리자 `admin` 1개(필요 시 담당 관리자 2명 추가), 직원 계정은 직원 수만큼(최소 5개, 로그인 ID = 사번 또는 `emp01` 형식) | M |
| FR-3-4 | `@admin_required`, `@employee_required` 데코레이터로 역할을 검사하고, 다른 역할이면 403 페이지를 보여준다 | M |
| FR-3-5 | 직원 계정은 URL에 다른 직원 ID를 넣어도 본인 데이터 외에는 403 처리한다 (모든 조회 쿼리에 본인 필터 적용) | M |
| FR-3-6 | 로그아웃, 비밀번호 변경 화면 제공. 초기 비밀번호 사용자에게 변경 권장 배너 표시 | S |
| FR-3-7 | 로그인 성공·실패를 activity_logs에 기록 | S |

### STEP 4. 조직원 관리 (관리자)
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-4-1 | 직원 목록: 이름(한/영)·사번 키워드 검색, 국적·비자·부서·단계·담당자·활성 여부 필터, 컬럼별 정렬(이름, 입사일, 비자 만료일 등), 페이지네이션(20건) | M |
| FR-4-2 | 비자 만료일 컬럼에 D-day와 상태 색(임박·만료) 배지 표시 | M |
| FR-4-3 | 직원 등록: 필수값 검증(이름, 국적, 비자, 입사일, 비자 만료일). 등록 시 ① 로그인 계정 자동 생성(초기 비밀번호 1234) ② 1단계 체크리스트와 연결 간트 업무 자동 생성 ③ ESRM 전송 ④ 이력 기록 | M |
| FR-4-4 | 직원 수정: 변경된 필드만 이력에 이전 값 → 변경 값으로 기록 | M |
| FR-4-5 | 직원 삭제는 비활성 처리(`is_active=False`)이며 로그인도 차단한다. 이력은 보존하고 "비활성 포함" 필터로 조회·복구 가능 | M |
| FR-4-6 | 직원 상세: 기본 정보, 비자 정보(D-day), 현재 단계(단계 진행 바), 체크리스트 진행률, 간트 요약, 업무 이력 타임라인, 제출 서류, 관련 상황·사례, 문의 내역을 탭으로 보여준다 | M |
| FR-4-7 | CSV 일괄 등록: 양식 파일 다운로드 → 업로드 → 미리보기(행별 오류 표시) → 확정. UTF-8(BOM 포함)·CP949 모두 인식 | M |
| FR-4-8 | CSV 내보내기: 현재 필터 결과를 엑셀에서 한글이 깨지지 않게 UTF-8 BOM으로 내려받기 | M |

### STEP 5. 생애주기 단계 정의
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-5-1 | 아래 6단계를 기본값으로 넣는다 | M |
| FR-5-2 | 관리자는 단계명·순서·설명·색상을 수정하고, 단계를 추가·비활성화할 수 있다 (사용 중인 단계는 삭제 불가) | M |
| FR-5-3 | 단계별 체크리스트 템플릿을 등록·수정·순서 변경·비활성화할 수 있다 (기준일 종류, D-n, 필요 서류, 관련 법령, 처리 방법 링크) | M |
| FR-5-4 | 생애주기 보드 화면: 단계를 칸반 열로 두고 직원 카드를 보여준다 | S |

| 순서 | 코드 | 단계명 | 대표 체크리스트 (기준일 / 기한) |
|:-:|---|---|---|
| 1 | RECRUIT | 채용 확정·비자 발급 준비 | 근로계약 체결, 고용허가 신청(E-9), 사증발급인정서 신청(E-7 등), 사증 발급 확인 — 입사일 기준 D-90~D-30 |
| 2 | ENTRY | 입국 | 항공권·입국일 확정, 공항 픽업, 숙소 배정, 입국 후 취업교육(E-9) — 입국일 기준 D-14~D+3 |
| 3 | ONBOARD | 온보딩 | 외국인등록(입국일+90일 이내), 4대보험 취득 신고(입사일+14일), 급여 계좌 개설, 모국어 근로계약서 교부, 산업안전보건교육, 출국만기보험·보증보험 가입(E-9, 근로계약 효력 발생일+15일) |
| 4 | EMPLOY | 재직 관리 | 체류기간 연장(만료일 D-120~D-1), 체류자격 변경, 근무처·체류지 변경 신고(15일 이내), 연말정산, 정기 안전교육 |
| 5 | MOVE | 이동·승진·재계약 | 근로계약 갱신, 재고용·재입국 특례 검토, 부서·근무처 변경 신고, 직급 변경 반영 |
| 6 | EXIT | 퇴사·출국 | 고용변동 신고(15일 이내), 퇴직금 정산(14일 이내), 출국만기보험 청구, 4대보험 상실 신고, 숙소 반납, 출국 확인 |

> 위 기한 값은 샘플 기본값이다. 운영 전에 노무·출입국 담당자가 현행 법령 기준으로 검토해야 한다.

### STEP 6. 시기별 대시보드 및 체크리스트
**관리자 대시보드 (`/admin/dashboard`)**
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-6-1 | 단계별 인원 카드 6개 + Chart.js 막대 차트. 카드 클릭 시 해당 단계로 필터된 직원 목록 이동 | M |
| FR-6-2 | 비자 만료 임박자: D-30 이하(빨강), D-31~60(주황), D-61~90(노랑), 만료 경과(진한 빨강) 구간별 목록 | M |
| FR-6-3 | 기한 지난 체크리스트 목록 (직원, 항목, 기한, 경과일, 담당자) | M |
| FR-6-4 | 이번 주 / 이번 달 처리할 업무 탭 | M |
| FR-6-5 | 최근 활동 이력 10건, 최근 ESRM 동기화 상태(마지막 성공 시각, 실패 건수). 실패가 있으면 경고 배너 | M |
| FR-6-6 | 최근 개정 법령 알림(최근 90일), "검토 필요" 템플릿·플레이북 수 | M |
| FR-6-7 | 미답변 직원 문의 목록 | M |

**체크리스트**
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-6-8 | 단계가 바뀌면 해당 단계 템플릿으로 체크리스트와 연결 간트 업무를 자동 생성한다 (같은 템플릿 항목이 이미 있으면 중복 생성 안 함) | M |
| FR-6-9 | 기한은 템플릿의 `base_date_type` + `offset_days`로 자동 계산. 기준일이 비어 있으면 단계 시작일로 대체하고 "기준일 미입력" 표시 | M |
| FR-6-10 | 항목마다 관련 법령(모달), 필요 서류, 처리 방법 링크, 첨부 파일, 메모를 보여준다 | M |
| FR-6-11 | 상태 변경: 대기 → 진행 → 완료. 기한이 지나고 완료되지 않은 항목은 스케줄러(매일 00:05)와 화면 조회 시 `지연`으로 자동 변경 | M |
| FR-6-12 | 단계의 모든 항목이 완료되면 "다음 단계(○○)로 전환하시겠습니까?" 확인 모달을 띄운다. 확인 시 단계 전환 + 새 체크리스트 생성 + 이력·ESRM 기록. 관리자는 수동으로 단계를 바꿀 수도 있다 | M |

**직원 대시보드 (`/employee/dashboard`)**
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-6-13 | 내 현재 단계(단계 진행 바), 체크리스트 진행률(원형 차트), 제출해야 할 서류 목록, 다가오는 기한(14일 이내), 내 비자 만료 D-day | M |

### STEP 7. 업무 간트차트
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-7-1 | 전체 간트(`/gantt`)와 직원별 간트(`/gantt/employee/<id>`) 제공. 직원 계정은 본인 간트만 읽기 전용 | M |
| FR-7-2 | 막대에 진행률 표시, 상태 색 적용(완료 초록, 진행 파랑, 임박 주황 = 종료 3일 이내, 지연 빨강) | M |
| FR-7-3 | 드래그로 시작·종료일 변경, 진행률 핸들로 진행률 변경 → `PATCH /api/tasks/<id>` → DB 저장, 이력 기록, ESRM 전송. 실패 시 원위치 + 오류 토스트 | M |
| FR-7-4 | 선행 업무 화살표 표시. 선행 업무 종료일보다 앞당기면 경고 | S |
| FR-7-5 | 필터: 직원, 부서, 단계, 담당자, 기간(시작~종료). 보기 전환: 일·주·월 | M |
| FR-7-6 | 체크리스트 ↔ 간트 양방향 연동: 업무 종료일 변경 ↔ 체크리스트 기한, 업무 진행률 100% ↔ 체크리스트 완료, 체크리스트 완료 → 업무 진행률 100%. 무한 반복 갱신이 생기지 않게 한다 | M |
| FR-7-7 | 업무 클릭 시 상세 팝업(담당자, 연결 체크리스트, 진행률 직접 입력, "사례로 저장") | S |

### STEP 8. ESRM 연동
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-8-1 | `app/esrm/adapters/base.py`에 추상 클래스 `ESRMAdapter` 정의 (아래 인터페이스) | M |
| FR-8-2 | `MockESRMAdapter`: 메모리/JSON 파일 기반 가짜 응답. 설정 값으로 실패율(예: 10%)을 줘서 실패 처리를 시험할 수 있게 한다. `fetch_changes()`는 가끔 연락처·비자 만료일 변경 같은 가짜 수신 데이터를 돌려준다 | M |
| FR-8-3 | `RealESRMAdapter`: `requests`로 `ESRM_BASE_URL` 호출, `ESRM_API_KEY` 헤더 인증, 타임아웃·재시도. `ESRM_MODE=real`이고 URL·키가 있으면 자동 선택, 아니면 Mock | M |
| FR-8-4 | 직원 정보, 체크리스트 상태, 업무 결과가 바뀌면 커밋 후(after_commit) 자동 전송한다. 전송 실패가 사용자 작업을 막지 않게 한다 | M |
| FR-8-5 | 수신 변경을 DB에 반영하고 activity_logs에 `source=esrm`으로 기록한다. 충돌 시 기본은 "최근 수정 시각이 늦은 쪽 우선" | M |
| FR-8-6 | ESRM 화면(`/esrm`)에 "지금 동기화" 버튼, 동기화 로그 목록(필터: 방향·결과·기간), 실패 건 재시도 버튼 | M |
| FR-8-7 | APScheduler로 주기 동기화 (기본 10분, `ESRM_SYNC_INTERVAL_MIN`로 변경). Flask 디버그 리로더로 스케줄러가 두 번 뜨지 않게 처리 | M |
| FR-8-8 | 모든 송수신을 esrm_sync_logs에 남기고, 최근 24시간 실패가 있으면 대시보드에 표시 | M |

**ESRM 어댑터 인터페이스**
```python
class ESRMAdapter(ABC):
    def get_employee(self, esrm_id) -> dict: ...
    def create_employee(self, data: dict) -> str: ...        # esrm_id 반환
    def update_employee(self, esrm_id, data: dict) -> bool: ...
    def push_checklist_status(self, item: dict) -> bool: ...
    def push_task_result(self, task: dict) -> bool: ...
    def fetch_changes(self, since: datetime) -> list[dict]: ...
    def health_check(self) -> bool: ...
```
`app/esrm/service.py`의 `ESRMSyncService`가 어댑터 호출, 로그 기록, 재시도, 수신 반영을 맡는다.

### STEP 9. 업무 처리 이력 자동 기록
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-9-1 | SQLAlchemy 이벤트 리스너(`before_flush`)로 Employee, ChecklistItem, Task, Case, Law, Playbook의 생성·수정·삭제를 감지해 activity_logs에 자동 기록한다. 수정은 변경된 필드마다 이전 값 → 변경 값을 남긴다 | M |
| FR-9-2 | 작업자는 `current_user`, 출처는 요청 컨텍스트의 `g.change_source`(manual/esrm/system/scheduler)로 정한다. 요청 밖(스케줄러)에서는 `system` | M |
| FR-9-3 | 직원별 이력 타임라인 화면: 날짜별 그룹, 아이콘·색으로 작업 종류 구분, 출처 배지(수동/ESRM/시스템) | M |
| FR-9-4 | 이력 검색(`/admin/logs`): 기간, 직원, 작업자, 작업 종류, 대상 종류, 출처 필터 + CSV 내보내기 | M |
| FR-9-5 | 인수인계 지원: 직원 상세에 "진행 중 항목 요약"(미완료 체크리스트, 진행 중 업무, 열린 상황, 미답변 문의)을 보여주고, 담당 관리자 변경도 이력에 남긴다 | M |
| FR-9-6 | 이력은 수정·삭제할 수 없다 (화면·API 모두 미제공) | M |

### STEP 10. 유사 사례 조회
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-10-1 | 사례 등록·수정 화면: 제목, 상황 유형, 국적, 비자, 발생일, 상황 설명, 대응 내용, 결과, 결과 구분, 소요 기간, 태그, 관련 법령 | M |
| FR-10-2 | 체크리스트 항목·간트 업무를 완료할 때와 상세 팝업에 "사례로 저장" 버튼 → 직원 국적·비자, 항목 내용, 처리 기간을 미리 채운 사례 등록 화면으로 이동 | M |
| FR-10-3 | 검색: 키워드 전문 검색(FTS5 MATCH) + 국적·비자·상황 유형·결과 필터 | M |
| FR-10-4 | 유사도 점수 = 상황 유형 일치 40 + 비자 일치 25 + 국적 일치 15 + 키워드 일치 수 × 5(최대 20). 점수 내림차순, 같으면 최근 발생일 순. 화면에 점수와 일치 항목 배지 표시 | M |
| FR-10-5 | 사례 상세: 사례 내용, 관련 법령, 원본 직원이 있으면 당시 처리 이력(사례 발생일 전후 이력), 비슷한 다른 사례 3건 | M |

### STEP 11. 법령·규제 관리
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-11-1 | 법령 목록·검색·등록·수정 (관리자) | M |
| FR-11-2 | 개정일을 새로 입력하거나 요약을 바꾸면 영향받는 체크리스트 템플릿·플레이북(직접 연결 + 영향 비자·단계 일치)을 찾아 `needs_review=True` 표시하고 목록을 보여준다 | M |
| FR-11-3 | "검토 필요" 목록 화면에서 검토 완료 처리 (이력 기록) | M |
| FR-11-4 | 대시보드에 최근 개정 법령 알림 (FR-6-6) | M |
| FR-11-5 | `app/laws/collector.py`에 `LawCollector` 추상 클래스와 `KoreaLawOpenAPICollector` 자리(국가법령정보센터 Open API, `LAW_API_OC` 설정)를 만든다. 지금은 `NotImplemented`/Mock 반환, 수동 실행 버튼만 둔다 | S |
| FR-11-6 | 샘플 법령 10개 이상 (출입국관리법, 외국인근로자의 고용 등에 관한 법률, 근로기준법 등 주요 조항 요약) | M |

### STEP 12. 상황별 해결 방안 및 업무 처리 경로
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-12-1 | "상황 발생" 입력 화면(`/situations/new`): 직원 선택(검색형), 상황 유형 선택, 상황 설명, 발생일 | M |
| FR-12-2 | 결과 화면 한 페이지 구성: ① 플레이북 단계별 처리 경로(순서도: 번호 + 화살표 카드, 각 단계 예상 기한) ② 관련 최신 법령과 법정 기한(개정 최근순) ③ 유사 사례 상위 5건(점수, 대응, 결과) ④ 필요 서류 체크 목록과 연락 기관(전화·URL) | M |
| FR-12-3 | "이 경로로 진행" 버튼 → 플레이북 단계를 해당 직원의 체크리스트 항목과 간트 업무(선행 관계 포함)로 일괄 등록하고 상황을 `in_progress`로 바꾼다 | M |
| FR-12-4 | 상황 목록·상세 화면 (진행 상태, 연결 항목 진행률). 상황을 종료할 때 "사례로 저장" 제안 | M |
| FR-12-5 | `app/ai/` 에 `AIAdvisor` 인터페이스(`summarize(text)`, `recommend_path(situation, playbook, cases, laws)`)와 `NullAdvisor`를 둔다. `AI_API_KEY`가 있을 때만 결과 화면에 "AI 요약·추천" 영역이 나타난다 | C |

**상황 유형 (기본값)**
| 코드 | 상황 유형 |
|---|---|
| VISA_EXPIRY | 비자(체류기간) 만료 임박 |
| STATUS_CHANGE | 체류자격 변경 |
| ABSCOND | 무단 이탈 |
| INDUSTRIAL_ACCIDENT | 산업재해 |
| CONTRACT_TERMINATION | 계약 해지 |
| FAMILY_INVITATION | 가족 초청 |
| WORKPLACE_CHANGE | 근무처 변경 (선택) |

### STEP 13. 직원 화면
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-13-1 | 내 정보 확인. 연락처(전화, 이메일, 체류지)만 수정 가능 → 이력 기록 + ESRM 전송. 체류지 변경 시 "체류지 변경 신고 필요" 안내 | M |
| FR-13-2 | 내 체크리스트 확인, 항목별 서류 업로드(pdf, jpg, png, 최대 10MB). 업로드하면 담당 관리자 대시보드에 "서류 제출" 표시 | M |
| FR-13-3 | 담당 관리자에게 문의 남기기, 내 문의와 답변 확인. 관리자는 대시보드·문의 화면에서 답변 | M |
| FR-13-4 | 화면 언어 한국어/영어 전환 (상단 토글, 세션·사용자 설정 저장). 직원 화면 전체와 공통 레이아웃은 필수, 관리자 화면은 메뉴·버튼 수준 | M |

### STEP 14. 화면 디자인
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-14-1 | 왼쪽 고정 사이드바: 대시보드, 조직원, 생애주기, 간트차트, 사례, 법령, 상황 대응, ESRM, 이력 (직원은 대시보드, 내 정보, 내 체크리스트, 내 일정, 문의) | M |
| FR-14-2 | 상태 색상 통일 (CSS 변수와 공통 배지 매크로로 관리) | M |
| FR-14-3 | 반응형: PC(≥1200px) 고정 사이드바, 태블릿(768~1199px) 접이식 사이드바(햄버거 버튼). 표는 가로 스크롤, 간트는 영역 안 스크롤 | M |
| FR-14-4 | 공통 요소: 상단바(사용자명, 언어 전환, 로그아웃), 플래시 메시지 토스트, 빈 목록 안내, 403·404·500 오류 페이지 | M |

| 상태 | 색상 | Bootstrap 기준 |
|---|---|---|
| 완료 | 초록 | `success` (#198754) |
| 진행 | 파랑 | `primary` (#0d6efd) |
| 임박 | 주황 | `#fd7e14` |
| 지연 | 빨강 | `danger` (#dc3545) |
| 대기 | 회색 | `secondary` (#6c757d) |

### STEP 15. 샘플 데이터
| 데이터 | 최소 수량 | 조건 |
|---|:-:|---|
| 관리자 | 1 (+ 담당 관리자 2) | `admin` / 1234 |
| 직원 | 12 | 국적(베트남, 네팔, 우즈베키스탄, 필리핀, 인도네시아, 중국, 미국, 인도, 캄보디아, 몽골 등), 비자(E-7, E-9, D-10, F-2, F-4, H-2 등), 6개 단계 모두 1명 이상 |
| 직원 로그인 계정 | 12 | 모두 1234 |
| 체크리스트 템플릿 | 단계별 4~6개 (총 30개 내외) | |
| 체크리스트 항목 | 직원별 생성 | 지연 항목 5건 이상 |
| 간트 업무 | 25 | 선행 관계 일부, 기한 지난 업무 일부 |
| 사례 | 16 | 6개 상황 유형 모두 포함 |
| 법령 | 12 | 최근 90일 이내 개정 2건 이상 |
| 플레이북 | 6 이상 | 상황 유형별 1개 |
| 문의 | 3 | 미답변 2건 |
| 활동 이력 | 30 | 수동·ESRM·시스템 출처 섞어서 |
| ESRM 동기화 로그 | 15 | 실패 2건 포함 |

- 비자 만료 임박자: D-20, D-45, D-80 직원 각 1명 이상, 만료 경과 1명
- 모든 날짜는 **실행 시점(오늘) 기준 상대값**으로 계산해 언제 실행해도 대시보드 알림이 보이게 한다

### STEP 16. 실행 및 마무리
| ID | 요구사항 | 우선순위 |
|---|---|:-:|
| FR-16-1 | `pip install -r requirements.txt` 후 `python run.py` 한 번으로 실행 (DB 생성·seed 자동) | M |
| FR-16-2 | README: 실행 방법, 기본 계정, 폴더 구조, 주요 기능, ESRM 실제 연동 방법(.env 설정), 법령 API·AI 연동 방법, DB 초기화 방법 | M |
| FR-16-3 | 각 STEP 완료 시 실행 가능 상태 유지 | M |
| FR-16-4 | 최종 단계에서 9장의 인수 테스트 시나리오를 브라우저로 직접 눌러 확인하고 오류를 수정한다 | M |

---

## 7. 화면·URL 목록

| 구분 | URL | 화면 | 권한 |
|---|---|---|---|
| 인증 | `/` | 로그인 선택 / 대시보드 이동 | 공개 |
| | `/admin/login`, `/employee/login`, `/logout` | 로그인·로그아웃 | 공개 |
| 관리자 | `/admin/dashboard` | 관리자 대시보드 | admin |
| | `/admin/employees` (`/new`, `/<id>`, `/<id>/edit`, `/import`, `/export`) | 조직원 관리 | admin |
| | `/admin/logs` | 이력 검색 | admin |
| | `/admin/inquiries` | 문의 관리 | admin |
| 생애주기 | `/lifecycle/stages`, `/lifecycle/board`, `/lifecycle/templates` | 단계·보드·템플릿 | admin |
| | `/lifecycle/checklist/<employee_id>` | 직원 체크리스트 | admin / 본인 |
| 간트 | `/gantt`, `/gantt/employee/<id>` | 간트차트 | admin / 본인(읽기) |
| 사례 | `/cases`, `/cases/new`, `/cases/<id>` | 사례 | admin |
| 법령 | `/laws`, `/laws/new`, `/laws/<id>`, `/laws/review` | 법령·검토 필요 | admin |
| 상황 대응 | `/playbooks`, `/situations`, `/situations/new`, `/situations/<id>` | 플레이북·상황 | admin |
| ESRM | `/esrm` | 동기화 현황·로그 | admin |
| 직원 | `/employee/dashboard`, `/employee/profile`, `/employee/checklist`, `/employee/schedule`, `/employee/inquiries` | 직원 화면 | employee |
| 공통 | `/lang/<ko|en>` | 언어 전환 | 로그인 |

**내부 API (JSON)**
| 메서드 | URL | 용도 |
|---|---|---|
| GET | `/api/tasks?employee=&dept=&stage=&assignee=&from=&to=` | 간트 데이터 |
| PATCH | `/api/tasks/<id>` | 일정·진행률 변경 |
| PATCH | `/api/checklist/<id>/status` | 체크리스트 상태 변경 |
| POST | `/api/esrm/sync` | 수동 동기화 |
| GET | `/api/dashboard/stage-counts` | 단계별 인원 차트 |
| GET | `/api/cases/similar?type=&visa=&nationality=&q=` | 유사 사례 |

---

## 8. 비기능 요구사항

| 구분 | 요구사항 |
|---|---|
| 보안 | 비밀번호 해시 저장, 모든 폼 CSRF 보호, 업로드 파일 확장자·크기 제한과 `secure_filename`, 업로드 파일은 권한 확인 후에만 내려받기(정적 경로로 직접 노출 금지), SQL은 ORM·바인딩 파라미터만 사용, `SECRET_KEY`는 .env |
| 개인정보 | 여권번호·외국인등록번호 등 고유식별정보는 1차 범위에서 저장하지 않는다. 사례 화면에서는 직원 이름을 익명 표시(예: "베트남 E-9 남성 A씨") 옵션 제공 |
| 성능 | 직원 500명, 업무 5,000건 기준 주요 화면 2초 이내 응답 |
| 신뢰성 | ESRM 실패가 화면 작업을 막지 않음. 실패 건 재시도. SQLite WAL 모드 사용 |
| 이식성 | Windows 10/11에서 경로 공백·한글 폴더명(`etners 웹앱 - 이효상`)으로 정상 동작. 모든 경로는 `pathlib`로 처리 |
| 호환성 | Chrome, Edge 최신 버전. PC·태블릿 해상도 |
| 유지보수 | 블루프린트별 routes/services/forms 분리, 어댑터 교체는 설정만으로 가능 |
| 로그 | 애플리케이션 오류 로그를 `instance/logs/app.log`에 남긴다 |

---

## 9. 인수 테스트 시나리오 (완료 기준)

| # | 시나리오 | 기대 결과 |
|:-:|---|---|
| 1 | 새 폴더에서 `pip install` → `python run.py` | 오류 없이 실행, DB·샘플 데이터 생성 |
| 2 | 로그인 없이 `/admin/dashboard` 접속 | 로그인 화면으로 이동 |
| 3 | 직원 계정으로 `/admin/dashboard`, 다른 직원 체크리스트 URL 접속 | 403 |
| 4 | `admin/1234` 로그인 | 대시보드에 단계별 차트, 비자 임박(색 구분), 지연 항목, ESRM 실패, 개정 법령, 문의가 모두 보임 |
| 5 | 직원 신규 등록 | 계정 생성, 1단계 체크리스트·간트 업무 생성, 이력·ESRM 로그 기록 |
| 6 | 체크리스트 전체 완료 | 다음 단계 전환 확인 모달 → 전환 후 새 체크리스트 생성 |
| 7 | 간트 막대 드래그 | DB 저장, 연결 체크리스트 기한 변경, 이력 기록 |
| 8 | CSV 내보내기 → 수정 → 가져오기 | 한글 깨짐 없음, 오류 행 표시 |
| 9 | ESRM "지금 동기화" | 송수신 로그 생성, Mock 실패 시 대시보드 경고 |
| 10 | 사례 키워드 검색 + 필터 | 유사도 점수 순 정렬 |
| 11 | 법령 개정일 입력 | 관련 템플릿·플레이북에 "검토 필요" 표시 |
| 12 | 상황 발생(무단 이탈) 입력 → "이 경로로 진행" | 처리 경로·법령·유사 사례·서류·기관 표시 후 체크리스트·간트 업무 일괄 생성 |
| 13 | 직원 로그인 → 연락처 수정, 서류 업로드, 문의 작성, 영어 전환 | 각 기능 정상, 관리자 화면에 반영 |
| 14 | 태블릿 크기(768px)로 주요 화면 확인 | 레이아웃 깨짐 없음, 사이드바 접힘 |
| 15 | 직원 비활성 처리 | 목록에서 숨김, 로그인 차단, 이력 유지 |

---

## 10. 개발 일정 (안)

| 단계 | 포함 STEP | 산출물 |
|---|---|---|
| M1 기반 | STEP 1~3 | 프로젝트 구조, 모델, seed 골격, 로그인·권한 |
| M2 핵심 관리 | STEP 4~6, 9 | 조직원 관리, 생애주기, 체크리스트, 대시보드, 이력 자동 기록 |
| M3 일정·연동 | STEP 7~8 | 간트차트, ESRM Mock 연동, 스케줄러 |
| M4 지식 기반 | STEP 10~12 | 사례, 법령, 플레이북, 상황 대응 |
| M5 마무리 | STEP 13~16 | 직원 화면, 다국어, 디자인 정리, 샘플 데이터 보강, README, 전체 테스트 |

---

## 11. 리스크와 대응

| 리스크 | 영향 | 대응 |
|---|---|---|
| 샘플 법령 요약·기한이 실제와 다를 수 있음 | 잘못된 업무 처리 | 샘플임을 화면에 표시, 운영 전 노무·출입국 전문가 검토, 법령에 출처 URL·개정일 필수 |
| ESRM 실제 API 명세 미확정 | 연동 지연 | 어댑터 인터페이스로 분리, 필드 매핑을 설정 파일로 관리 |
| SQLite 동시 쓰기 제한 | 다수 사용자 시 잠금 | WAL 모드, 스케줄러 작업 짧게 유지, 향후 PostgreSQL 전환 가능하게 ORM만 사용 |
| 체크리스트 ↔ 간트 양방향 갱신 반복 | 무한 루프·이력 중복 | 동기화 플래그로 재진입 차단, 단일 서비스 함수에서 처리 |
| 디버그 모드에서 스케줄러 중복 실행 | 중복 동기화 | `WERKZEUG_RUN_MAIN` 확인 후 한 번만 시작 |
| 초기 비밀번호 1234 | 계정 탈취 | 개발·시연용으로 한정, 첫 로그인 시 변경 권장, 운영 전 강제 변경 |

---

## 12. 향후 확장
- 국가법령정보센터 Open API 자동 수집과 개정 감지 스케줄
- AI 기반 상황 요약·추천 경로·다국어 안내문 자동 작성
- 이메일·메신저 알림(비자 만료, 기한 임박, 문의 답변)
- 직원 화면 다국어 확대(베트남어, 네팔어, 우즈베크어 등)
- PostgreSQL 전환, SSO 연동, 모바일 대응

---

## 부록 A. config.py 주요 설정 항목

| 키 | 기본값 | 설명 |
|---|---|---|
| `SECRET_KEY` | 개발용 임의값 | 세션 암호화 |
| `SQLALCHEMY_DATABASE_URI` | `sqlite:///<저장폴더>/instance/app.db` | |
| `UPLOAD_FOLDER` | `<저장폴더>/uploads` | |
| `MAX_CONTENT_LENGTH` | 10MB | |
| `ESRM_MODE` | `mock` | `mock` / `real` |
| `ESRM_BASE_URL`, `ESRM_API_KEY` | 빈 값 | 실제 연동 시 입력 |
| `ESRM_SYNC_INTERVAL_MIN` | 10 | 주기 동기화 간격 |
| `ESRM_MOCK_FAIL_RATE` | 0.1 | Mock 실패율 |
| `LAW_API_OC` | 빈 값 | 국가법령정보센터 Open API 인증값 |
| `AI_API_KEY`, `AI_MODEL` | 빈 값 | (선택) AI 요약·추천 |
| `VISA_ALERT_DAYS` | `[30, 60, 90]` | 비자 임박 구간 |
| `DEFAULT_LANGUAGE` | `ko` | |

## 부록 B. 샘플 법령 목록 (요약 대상)

| 법령 | 조항 (예시) | 주요 내용 |
|---|---|---|
| 출입국관리법 | 제18조 | 외국인 고용의 제한 (취업활동 가능한 체류자격) |
| 출입국관리법 | 제19조 | 외국인을 고용한 자 등의 신고의무 (고용 변동 사유 발생 시 신고) |
| 출입국관리법 | 제21조 | 근무처의 변경·추가 |
| 출입국관리법 | 제24조 | 체류자격 변경허가 |
| 출입국관리법 | 제25조 | 체류기간 연장허가 |
| 출입국관리법 | 제31조 | 외국인등록 (입국일부터 90일 초과 체류 시) |
| 출입국관리법 | 제36조 | 체류지 변경의 신고 |
| 외국인근로자의 고용 등에 관한 법률 | 제8조 | 외국인근로자 고용허가 |
| 외국인근로자의 고용 등에 관한 법률 | 제13조 | 출국만기보험·신탁 |
| 외국인근로자의 고용 등에 관한 법률 | 제17조 | 외국인근로자의 고용관리 (고용 변동 신고) |
| 외국인근로자의 고용 등에 관한 법률 | 제18조·제18조의2 | 취업활동 기간 제한과 연장 |
| 외국인근로자의 고용 등에 관한 법률 | 제25조 | 사업 또는 사업장 변경 |
| 근로기준법 | 제17조 | 근로조건의 명시 (서면 교부) |
| 근로기준법 | 제36조 | 금품 청산 (퇴직 후 14일 이내) |
| 근로기준법 | 제26조 | 해고의 예고 |

> 조항 번호·내용은 개발 시점에 국가법령정보센터(law.go.kr) 현행 법령으로 확인해 반영한다.
