# Call Log Analyzer - SW 설계 문서

> Version: 0.1.0
> 최종 수정일: 2026-03-05

---

## 1. 개요

### 1.1 목적

Call Log Analyzer(CLA)는 대규모 통신 콜 로그를 **LLM(Claude) 기반 멀티 에이전트 시스템**으로 분석하는 도구이다.
수백만 건 이상의 로그에서 특정 콜을 자연어로 검색하고, 과거 유사 사례를 참조하여 근본 원인 분석과 해결 방안을 자동으로 도출한다.

### 1.2 해결하려는 문제

| 문제 | CLA의 해결 방식 |
|------|----------------|
| 대량 로그에서 특정 콜 찾기 어려움 | VectorDB 자연어 검색으로 의미 기반 로그 탐색 |
| 반복적인 알려진 이슈 재분석 | 과거 분석 이력 참조로 중복 분석 제거 |
| Call ID 기반 로그 분류의 수작업 | LLM이 패턴을 자동 발견하여 Call ID 추출 |
| 로그 노이즈로 인한 분석 효율 저하 | 자동 노이즈 필터링 및 컨텍스트 재구조화 |

### 1.3 핵심 가치

```
대량 로그 → [Ingestion] → [Extraction] → [Refinement] → [Search] → [Analysis] → 근본 원인 + 액션
```

- **자동화**: 5단계 파이프라인으로 수집부터 분석까지 자동 처리
- **지능화**: LLM이 패턴 발견, 컨텍스트 이해, 근본 원인 추론
- **학습**: 과거 분석 결과가 새로운 분석의 레퍼런스로 축적

---

## 2. 시스템 아키텍처

### 2.1 전체 아키텍처

```
┌─────────────────────────────────────────────────────────────────────┐
│                        사용자 인터페이스                              │
│  ┌──────────────────────┐  ┌──────────────────────────────────┐    │
│  │     CLI (Click)       │  │     Web UI (Streamlit)           │    │
│  │  cla ingest/search/   │  │  Dashboard / Search / Analyze    │    │
│  │  analyze/pipeline     │  │  History / Ingest                │    │
│  └──────────┬───────────┘  └──────────────┬───────────────────┘    │
└─────────────┼──────────────────────────────┼───────────────────────┘
              │                              │
              ▼                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        Orchestrator                                  │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │  Pipeline: ingest → extract → refine → search → analysis    │    │
│  │  - 순차/단독 실행 모드 지원                                    │    │
│  │  - PipelineState로 에이전트 간 데이터 전달                      │    │
│  └─────────────────────────────────────────────────────────────┘    │
├─────────────────────────────────────────────────────────────────────┤
│                     Agent Layer (5 Agents)                            │
│                                                                      │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────┐ ┌──────────┐   │
│  │Ingestion │→│Extraction│→│Refinement│→│ Search │→│ Analysis │   │
│  │  Agent   │ │  Agent   │ │  Agent   │ │ Agent  │ │  Agent   │   │
│  └────┬─────┘ └────┬─────┘ └────┬─────┘ └───┬────┘ └────┬─────┘   │
│       │             │            │            │           │          │
├───────┼─────────────┼────────────┼────────────┼───────────┼─────────┤
│       ▼             ▼            ▼            ▼           ▼          │
│                        Core Layer                                    │
│  ┌──────────────┐ ┌──────────────┐ ┌────────────────────────────┐  │
│  │  Database     │ │  LLM Client  │ │    Vector Store             │  │
│  │  (SQLite)     │ │  (Claude API)│ │    (ChromaDB)               │  │
│  └──────────────┘ └──────────────┘ └────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  Config (Pydantic + YAML)                                     │   │
│  └──────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.2 멀티 에이전트 구조

모든 에이전트는 `BaseAgent` 추상 클래스를 상속하며, `AgentContext`를 통해 공유 리소스에 접근한다.

```
BaseAgent (ABC)
├── name: str                      # 에이전트 식별자
├── ctx: AgentContext              # 공유 리소스 (DB, LLM, VectorStore)
├── run(state, **kwargs) → state   # 실행 메서드 (추상)
└── _log(msg, level)               # 로깅 유틸

AgentContext
├── config: AppConfig              # 전체 설정
├── db: Database                   # SQLite 연결
├── llm: LLMClient                 # Claude API 클라이언트
└── vector_store: VectorStore      # ChromaDB 연결
```

### 2.3 데이터 흐름도

```
Raw Log Files (.log, .txt)
     │
     ▼
┌─────────────┐    parsed_logs 테이블
│  Ingestion   │──────────────────────►  SQLite
│  (파싱/저장)  │    (timestamp, level,     │
└─────────────┘     component, raw_text)   │
                                            │
                    ┌───────────────────────┘
                    ▼
              ┌─────────────┐    call_id 컬럼 UPDATE
              │  Extraction  │──────────────────────► SQLite
              │  (Call ID    │    (regex + LLM 패턴     │
              │   추출)       │     발견)                │
              └─────────────┘                           │
                                    ┌───────────────────┘
                                    ▼
                              ┌─────────────┐  refined_logs 테이블
                              │  Refinement  │─────────────► SQLite
                              │  (노이즈제거/ │  (when, who,    │
                              │   컨텍스트)   │   where, what)  │
                              └─────────────┘                  │
                                                  ┌────────────┘
                                                  ▼
                                            ┌─────────┐
                                            │ Search   │──► ChromaDB
                                            │ (인덱싱/ │    (cosine
                                            │  검색)   │     similarity)
                                            └─────────┘
                                                  │
                                                  ▼
                                          ┌────────────┐  analysis_history
                                          │  Analysis   │────────► SQLite
                                          │  (근본원인  │  (summary,
                                          │   분석)     │   root_cause,
                                          └────────────┘   action_items)
```

---

## 3. 5-Stage 워크플로우 상세

### 3.1 Stage 1: Ingestion (수집)

| 항목 | 내용 |
|------|------|
| **입력** | Raw 텍스트 로그 파일 (`.log`, `.txt`) |
| **출력** | `parsed_logs` 테이블 (구조화된 로그 엔트리) |
| **배치 크기** | 5,000건 단위 |

**처리 로직:**

1. 로그 파일을 한 줄씩 읽으며 파싱
2. 타임스탬프 추출 (ISO 8601, syslog, common 등 4가지 패턴)
3. 로그 레벨 추출 (DEBUG ~ FATAL, 11가지 매핑)
4. 컴포넌트명 추출 (`[ComponentName]` 패턴)
5. 배치 단위로 SQLite에 INSERT

```python
# 지원하는 타임스탬프 패턴
- ISO 8601:  2024-01-15T10:30:45.123Z
- Syslog:    Jan 15 10:30:45
- Common:    2024-01-15 10:30:45
- Compact:   20240115 103045
```

### 3.2 Stage 2: Extraction (추출)

| 항목 | 내용 |
|------|------|
| **입력** | `parsed_logs` 테이블의 `raw_text` |
| **출력** | `parsed_logs.call_id` 컬럼 업데이트 |
| **방식** | 2-Phase (Regex → LLM) |

**Phase 1 — Regex 기반 추출:**
- 설정 파일의 `call_id_patterns`를 적용
- 기본 패턴: `call_id=`, `session_id=` 등

**Phase 2 — LLM 보조 추출:**
- Phase 1에서 매칭되지 않은 로그 샘플 50건을 Claude에게 전달
- Claude가 새로운 ID 패턴을 JSON 배열로 반환
- 반환된 패턴을 컴파일하여 나머지 로그에 재적용

### 3.3 Stage 3: Refinement (정제)

| 항목 | 내용 |
|------|------|
| **입력** | `parsed_logs` 테이블 |
| **출력** | `refined_logs` 테이블 |
| **변환** | (Time, Call ID, Cell) → (When, Who, Where) |

**노이즈 필터링 규칙:**
- 빈 줄, 구분선 (`---`, `***`)
- 하트비트 등 반복 디버그 메시지

**컨텍스트 조합 형식:**
```
[LEVEL] When: 2024-03-15 09:00:01 | Who: CALL-001 | Where: Signaling | SIP 408 Timeout
```

이 형식이 VectorDB 임베딩의 입력이 되며, 의미 검색의 품질을 결정한다.

### 3.4 Stage 4: Search (검색)

| 항목 | 내용 |
|------|------|
| **입력** | `refined_logs` 테이블 또는 자연어 쿼리 |
| **출력** | 유사도 순 정렬된 검색 결과 |
| **벡터 DB** | ChromaDB (cosine similarity) |

**두 가지 동작 모드:**

1. **Index 모드**: 정제된 로그를 ChromaDB에 벡터화하여 저장
   - 5,000건 단위 배치 upsert
   - 메타데이터: who, where, what, level, when

2. **Query 모드**: 자연어 쿼리로 유사 로그 검색
   - 유사도 임계값 (기본 0.7) 이상만 반환
   - Call ID 필터 지원

### 3.5 Stage 5: Analysis (분석)

| 항목 | 내용 |
|------|------|
| **입력** | Target Call ID + VectorDB + 분석 이력 |
| **출력** | 근본 원인, 액션 아이템, 유사 사례 |
| **LLM** | Claude (system prompt: 텔레콤 전문가) |

**처리 순서:**

```
1. Target Call의 로그 수집 (최대 500건)
    │
2. ERROR/FATAL 엔트리로 VectorDB 유사 사례 검색
    │
3. 유사 Call ID들의 과거 analysis_history 조회
    │
4. Claude에게 Target 로그 + Reference 사례 전달
    │
5. JSON 응답 파싱 → AnalysisResult 생성
    │
6. analysis_history에 결과 저장 (향후 Reference로 활용)
```

**LLM 프롬프트 구조:**
```
[System] 텔레콤/네트워크 콜 로그 전문 분석가
[User]
  ## Target Call Analysis
    - Call ID, Log Summary
  ## Similar Historical Cases (있는 경우)
    - 과거 Summary, Root Cause, Actions
  ## Instructions
    - JSON 형식으로 summary, root_cause, action_items, confidence 반환
```

---

## 4. 에이전트 상세 설계

### 4.1 IngestionAgent

```
파일: src/call_log_analyzer/agents/ingestion.py
이름: "ingestion"

책임:
  - Raw 로그 파일 읽기 및 줄 단위 파싱
  - 타임스탬프, 로그 레벨, 컴포넌트 추출
  - 배치 단위 SQLite 저장

입력: PipelineState.source_files (파일 경로 목록)
출력: PipelineState.total_lines_ingested, total_entries_parsed

알고리즘:
  for each file in source_files:
      for each line in file:
          entry = parse_line(line)     # timestamp, level, component
          batch.append(entry)
          if len(batch) >= 5000:
              db.insert_parsed_logs(batch)
              batch.clear()
```

### 4.2 ExtractionAgent

```
파일: src/call_log_analyzer/agents/extraction.py
이름: "extraction"

책임:
  - Regex 패턴으로 Call ID 추출 (Phase 1)
  - LLM으로 새로운 패턴 발견 (Phase 2)

입력: parsed_logs 테이블 (raw_text)
출력: PipelineState.call_ids (발견된 Call ID 목록)

알고리즘:
  Phase 1: configured patterns → regex match → UPDATE call_id
  Phase 2: unmatched samples → Claude → new patterns → regex match → UPDATE
```

### 4.3 RefinementAgent

```
파일: src/call_log_analyzer/agents/refinement.py
이름: "refinement"

책임:
  - 노이즈 패턴 필터링
  - 메시지 클리닝 (ANSI 코드 제거, 공백 정리)
  - 컨텍스트 문자열 조합 (임베딩용)

입력: parsed_logs 테이블
출력: refined_logs 테이블

변환 매핑:
  Time      → When (datetime)
  Call ID   → Who  (식별자)
  Component → Where (위치)
  Message   → What (정제된 내용)
```

### 4.4 SearchAgent

```
파일: src/call_log_analyzer/agents/search.py
이름: "search"

책임:
  - refined_logs → ChromaDB 벡터 인덱싱
  - 자연어 쿼리 → 유사도 검색

입력: mode ("index" | "query" | "both"), query text
출력: PipelineState.search_results

공개 메서드:
  query(query_text, top_k, call_id_filter) → list[SearchResult]
```

### 4.5 AnalysisAgent

```
파일: src/call_log_analyzer/agents/analysis.py
이름: "analysis"

책임:
  - Target Call 로그 수집 및 요약
  - VectorDB에서 유사 사례 검색
  - 과거 분석 이력 참조
  - Claude로 근본 원인 분석
  - 결과 저장 (향후 Reference)

입력: PipelineState.target_call_id
출력: PipelineState.analysis_result (AnalysisResult)

AnalysisResult:
  - summary: str        # 콜 요약
  - root_cause: str     # 근본 원인
  - action_items: list  # 조치 사항
  - confidence: float   # 신뢰도 (0.0~1.0)
  - similar_cases: list # 유사 과거 사례
```

---

## 5. 데이터 모델

### 5.1 SQLite ERD

```
┌─────────────────────────┐
│      parsed_logs         │
├─────────────────────────┤
│ id          INTEGER PK   │
│ source_file TEXT NOT NULL │
│ line_number INTEGER       │
│ timestamp   TEXT          │◄─── ISO 8601 형식
│ level       TEXT          │◄─── DEBUG|INFO|WARN|ERROR|FATAL
│ call_id     TEXT          │◄─── Extraction에서 업데이트
│ session_id  TEXT          │
│ component   TEXT          │
│ message     TEXT          │
│ raw_text    TEXT NOT NULL │
│ metadata    TEXT (JSON)   │
├─────────────────────────┤
│ IDX: call_id, level,     │
│      timestamp           │
└────────────┬────────────┘
             │ 1:1
             ▼
┌─────────────────────────┐
│      refined_logs        │
├─────────────────────────┤
│ id          INTEGER PK   │
│ original_id INTEGER FK   │──► parsed_logs.id
│ when        TEXT          │◄─── 시간 (When)
│ who         TEXT          │◄─── Call ID (Who)
│ where       TEXT          │◄─── Component (Where)
│ what        TEXT          │◄─── 정제된 메시지 (What)
│ level       TEXT          │
│ context     TEXT          │◄─── 임베딩용 조합 텍스트
│ metadata    TEXT (JSON)   │
├─────────────────────────┤
│ IDX: who                 │
└─────────────────────────┘

┌─────────────────────────┐
│    analysis_history      │
├─────────────────────────┤
│ id          INTEGER PK   │
│ call_id     TEXT NOT NULL │
│ created_at  TEXT          │
│ summary     TEXT          │
│ root_cause  TEXT          │
│ action_items TEXT (JSON)  │◄─── JSON 배열
│ confidence  REAL          │
│ raw_analysis TEXT         │◄─── LLM 원본 응답
├─────────────────────────┤
│ IDX: call_id             │
└─────────────────────────┘
```

### 5.2 Pydantic 모델 관계

```
PipelineState (에이전트 간 전달되는 공유 상태)
├── source_files: list[str]
├── total_lines_ingested: int
├── call_ids: list[str]
├── target_call_id: str | None
├── search_query: str | None
├── search_results: list[SearchResult]
├── analysis_result: AnalysisResult | None
├── errors: list[str]
└── stage: str

ParsedLogEntry ──(refine)──► RefinedLogEntry ──(embed)──► ChromaDB
       │                            │
       └──(analyze)──► AnalysisResult
                            │
                            ├── summary, root_cause
                            ├── action_items: list[str]
                            └── similar_cases: list[SimilarCase]
```

---

## 6. 기술 스택

| 구분 | 기술 | 선택 이유 |
|------|------|-----------|
| 언어 | Python 3.11+ | LLM/ML 생태계 최적, 타입 힌트 지원 |
| LLM | Anthropic Claude API | 긴 컨텍스트 윈도우, 구조화된 출력, 한국어 지원 |
| Vector DB | ChromaDB | 로컬 임베딩/검색, 설치 간단, Python 네이티브 |
| 구조화 DB | SQLite | 서버리스, 단일 파일, 수백만 건 처리 가능 |
| 임베딩 | ChromaDB 내장 (all-MiniLM-L6-v2) | 로컬 실행, 추가 API 불필요 |
| CLI | Click + Rich | 직관적 CLI 구성, 컬러풀한 테이블/패널 출력 |
| Web UI | Streamlit | 빠른 프로토타이핑, 데이터 대시보드에 최적 |
| 설정 | Pydantic + YAML | 타입 안전 설정, 사람이 읽기 쉬운 YAML |
| 빌드 | Hatch (pyproject.toml) | 현대적 Python 빌드 시스템 |
| 테스트 | pytest | Python 표준 테스트 프레임워크 |

---

## 7. 인터페이스

### 7.1 CLI 명령어 레퍼런스

```bash
cla [OPTIONS] COMMAND [ARGS]

Options:
  --config PATH    설정 파일 경로 (기본: config/default.yaml)
  -v, --verbose    상세 로깅 활성화

Commands:
  ingest   FILE...          로그 파일 수집 및 DB 저장
  extract                   Call ID 추출 및 분류
  refine                    로그 정제 (노이즈 제거, 컨텍스트 변환)
  index    [--reset]        VectorDB 인덱스 구축
  search   QUERY [-k N]    자연어 로그 검색
           [--call-id ID]
  analyze  CALL_ID          특정 콜 근본 원인 분석
  pipeline FILE... [--target ID]  전체 파이프라인 한번에 실행
  stats                     DB 통계 조회
  calls                     발견된 Call ID 목록
  history                   과거 분석 이력 조회
```

**사용 예시:**

```bash
# 1. 로그 수집부터 분석까지 한번에
cla pipeline access.log system.log --target CALL-001

# 2. 단계별 실행
cla ingest *.log
cla extract
cla refine
cla index
cla search "handover failure during call"
cla analyze CALL-20240315-003

# 3. 분석 이력 확인
cla history
cla stats
```

### 7.2 Web UI 페이지 구성

| 페이지 | 기능 |
|--------|------|
| **Dashboard** | 전체 통계 (로그 수, Call ID 수, VectorDB 상태, 에러 수) |
| **Ingest Logs** | 파일 업로드 → 자동 파이프라인 실행 |
| **Search** | 자연어 검색 입력, Call ID 필터, 결과 수 조절 |
| **Analyze** | Call ID 선택 → LLM 분석 실행 → 결과 표시 |
| **History** | 과거 분석 결과 열람 (일시, Call ID, 요약, 신뢰도) |

**Web UI 실행:**
```bash
streamlit run src/call_log_analyzer/web/app.py
```

---

## 8. 디렉토리 구조

```
loganalyzer/
├── pyproject.toml                          # 빌드 설정 및 의존성
├── README.md                               # 프로젝트 소개
├── .gitignore
├── config/
│   └── default.yaml                        # 기본 설정 (LLM, DB, agents)
├── docs/
│   └── DESIGN.md                           # 이 설계 문서
├── samples/
│   └── (샘플 로그 파일)
├── src/
│   └── call_log_analyzer/
│       ├── __init__.py                     # 버전 정보
│       ├── agents/
│       │   ├── __init__.py
│       │   ├── base.py                     # BaseAgent, AgentContext
│       │   ├── orchestrator.py             # Orchestrator, build_orchestrator()
│       │   ├── ingestion.py                # IngestionAgent
│       │   ├── extraction.py               # ExtractionAgent
│       │   ├── refinement.py               # RefinementAgent
│       │   ├── search.py                   # SearchAgent
│       │   └── analysis.py                 # AnalysisAgent
│       ├── core/
│       │   ├── __init__.py
│       │   ├── config.py                   # AppConfig + YAML 로더
│       │   ├── llm_client.py               # Claude API 래퍼
│       │   ├── database.py                 # SQLite 매니저
│       │   └── vector_store.py             # ChromaDB 래퍼
│       ├── models/
│       │   ├── __init__.py
│       │   └── log_entry.py                # 모든 Pydantic 모델
│       ├── cli/
│       │   ├── __init__.py
│       │   └── main.py                     # Click CLI 진입점
│       └── web/
│           ├── __init__.py
│           └── app.py                      # Streamlit 앱
└── tests/
    ├── __init__.py
    ├── unit/
    │   ├── __init__.py
    │   ├── test_database.py
    │   ├── test_ingestion.py
    │   ├── test_extraction.py
    │   └── test_refinement.py
    └── integration/
        └── __init__.py
```

---

## 9. 확장 가이드

### 9.1 새 에이전트 추가

1. `src/call_log_analyzer/agents/` 에 새 파일 생성
2. `BaseAgent`를 상속하고 `name`과 `run()` 구현:

```python
from call_log_analyzer.agents.base import BaseAgent
from call_log_analyzer.models.log_entry import PipelineState

class MyNewAgent(BaseAgent):
    name = "my_agent"

    def run(self, state: PipelineState, **kwargs) -> PipelineState:
        # 에이전트 로직 구현
        self._log("Processing...")
        # self.ctx.db, self.ctx.llm, self.ctx.vector_store 사용 가능
        return state
```

3. `orchestrator.py`의 `build_orchestrator()`에 등록:

```python
orch.register(MyNewAgent(ctx))
```

### 9.2 새 로그 포맷 지원

`ingestion.py`에 타임스탬프 패턴과 레벨 매핑을 추가:

```python
# TIMESTAMP_PATTERNS에 새 패턴 추가
TIMESTAMP_PATTERNS.append(
    (r"(\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2})", "%m/%d/%Y %H:%M:%S"),
)

# LEVEL_MAP에 새 레벨 매핑 추가
LEVEL_MAP["SEVERE"] = LogLevel.ERROR
```

### 9.3 설정 커스터마이징

`config/default.yaml`을 수정하거나 `CLA_CONFIG` 환경변수로 커스텀 설정 파일 경로 지정:

```bash
export CLA_CONFIG=/path/to/custom_config.yaml
cla pipeline logs/*.log
```

### 9.4 LLM 모델 변경

`config/default.yaml`의 `llm` 섹션 수정:

```yaml
llm:
  provider: "anthropic"
  model: "claude-sonnet-4-20250514"   # 또는 다른 모델
  max_tokens: 4096
  temperature: 0.1
```
