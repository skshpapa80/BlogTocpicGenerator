# BlogTopicGenerator

Google GenAI (`google-genai`) API와 Build NVIDIA (NVIDIA NIM) 모델 API를 활용해 블로그 글감을 추천받고 완성된 마크다운 포스팅을 `output/` 폴더에 저장하는 Python 프로젝트입니다.

## 프로젝트 구조

```text
BlogTopicGenerator/
├── blog_generator/
│   ├── config.py              # 환경 변수 및 기본 설정 로드
│   ├── prompts.py             # 글감 추천 / 본문 작성 프롬프트 템플릿
│   ├── generator.py           # 2단계 파이프라인 (글감 추천 -> 본문 생성)
│   ├── rss.py                 # 선택적 RSS 피드 수집 유틸리티
│   ├── storage.py             # output/ 폴더 마크다운(.md) 저장
│   └── providers/
│       ├── base.py            # LLMProvider 추상 클래스
│       ├── gemini_provider.py # Google GenAI (Gemini) 구현
│       └── nvidia_provider.py # Build NVIDIA (OpenAI 호환) 구현
├── tests/
│   └── test_generator.py      # 단위 테스트
├── main.py                    # CLI 진입점
├── rss_to_blog.py             # 기존 예제 스크립트
├── .env.example               # 환경 변수 설정 예시
├── LICENSE                    # MIT 라이선스
└── requirements.txt           # 의존성 목록
```

## 설치 및 환경 설정

1. 가상환경 생성 및 패키지 설치:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip install -r requirements.txt
   ```

2. API 키 설정 (`config` 명령어):
   API 키는 Git 저장소 외부의 사용자 설정 경로에 `.env` 파일로 안전하게 저장됩니다.
   - Windows 기본 경로: `%APPDATA%\BlogTopicGenerator\.env`
   - Linux/macOS 기본 경로: `~/.config/BlogTopicGenerator/.env`
   - 옛 이름의 폴더(`BlogTocpicGenerator`)에만 `.env`가 있으면 그 폴더를 계속 사용합니다. 새 폴더로 옮기려면 `.env`와 `topics.json`을 함께 옮기세요.
   - (선택) `BLOG_GENERATOR_ENV_FILE` 환경 변수로 저장 경로 변경 가능

   ```powershell
   # 대화형으로 API 키 및 기본 모델 입력/저장
   .\.venv\Scripts\python main.py config

   # 현재 설정 파일 경로 및 키 등록 상태 확인 (마스킹 출력)
   .\.venv\Scripts\python main.py config --show
   ```

   > `.env` 파일이 아직 없는 상태에서 프로그램을 처음 실행하면 자동으로 API 키 입력 절차가 먼저 실행됩니다.

## 사용 방법

인자 없이 실행하면 단계별 메뉴가 나옵니다.

```powershell
.\.venv\Scripts\python main.py
```

메인 메뉴 구성은 다음과 같습니다.

1. **모델 선택** — Gemini, Build NVIDIA, 또는 둘 다. 기본 모델, 목록, 모델 ID 중 하나를 고릅니다.
2. **글감 입력** — 제목을 직접 쓰거나, 저장해 둔 글감을 고릅니다.
3. **글 제목만 작성** — 환경설정의 주제와 개수로 글감 제목만 추천합니다.
4. **글까지 작성** — 입력해 둔 글감으로 본문을 씁니다. 글감이 없으면 추천한 뒤 본문까지 작성합니다.
5. **환경설정** — API 키, 주제 영역, 추천 개수, RSS, 저장 경로.
6. **출력 형식 선택** — 새 글을 Markdown(`.md`)과 HTML(`.html`) 중 어떤 형식으로 저장할지 고릅니다.
7. **기존 MD 파일 HTML 변환** — 저장 경로에 있는 `.md` 파일을 골라 `.html`로 변환합니다.
0. 종료

AI가 추천한 글감 제목은 설정 폴더의 `topics.json`에 남습니다. Windows에서는 `%APPDATA%\BlogTopicGenerator\topics.json`입니다. RSS를 참고해 추천받았다면 그 자료도 함께 저장됩니다. 글감 입력에서 그 제목을 고른 뒤 **글까지 작성**을 실행하면 됩니다. 여러 개는 `1,3`, 전체는 `a`입니다.

`python main.py menu`도 같은 대화형 화면을 엽니다.

### 파라미터로 바로 실행

메뉴 없이 기존 명령으로 바로 실행할 수도 있습니다.

### 1. Google Gemini로 글감 추천 + 블로그 글 생성
```powershell
.\.venv\Scripts\python main.py --provider gemini --category "IT/AI" --count 3
```

### 2. Build NVIDIA 모델로 글감 추천 + 블로그 글 생성
```powershell
.\.venv\Scripts\python main.py --provider nvidia --category "파이썬 개발" --count 2
```

특정 Build NVIDIA 모델을 지정하려면 먼저 사용 가능한 모델 목록을 조회한 뒤 `--model` 옵션을 사용합니다:
```powershell
# 현재 사용 가능한 NVIDIA 모델 목록 조회 (키워드 필터 가능)
.\.venv\Scripts\python main.py models --provider nvidia --filter qwen
.\.venv\Scripts\python main.py models --provider nvidia --filter llama

# 조회된 모델 ID로 실행
.\.venv\Scripts\python main.py --provider nvidia --model "nvidia/nemotron-3.5-lightning-30b-a3b" --category "개발 생산성" --count 2
```

### 3. Gemini와 NVIDIA 두 API 모두로 생성 비교
```powershell
.\.venv\Scripts\python main.py --provider both --category "클라우드 아키텍처" --topic "Docker와 Kubernetes의 핵심 차이점"
```

### 4. RSS 피드를 참고해 글감 추천 + 블로그 글 생성
```powershell
.\.venv\Scripts\python main.py --provider gemini --category "테크 트렌드" --rss-url "https://news.hada.io/rss/news" --count 3
```

수집한 RSS 항목은 글감 추천과 본문 작성에 모두 쓰입니다. 본문에는 글감과 관련된 항목만 활용하고, 글 끝에 출처 링크를 표시하도록 AI에 요청합니다.

| 실행 방식 | 본문에 쓰는 RSS 자료 |
|---|---|
| `--rss-url` 지정 (`--topic`과 함께 써도 적용) | 실행할 때 수집한 항목 |
| 메뉴에서 글감 추천부터 본문까지 한 번에 작성 | 환경설정의 RSS URL에서 수집한 항목 |
| 메뉴에서 저장된 글감 선택 | 추천할 때 `topics.json`에 함께 저장한 항목 (없으면 사용 안 함) |
| 메뉴에서 제목 직접 입력 | 사용 안 함 |

> RSS에는 보통 기사 전문이 아닌 요약만 들어 있습니다. AI가 원문에 없는 내용을 덧붙이거나 추측을 사실처럼 쓸 수 있으니, 발행 전에 출처와 대조하세요.

### 5. 글감만 추천받기
```powershell
.\.venv\Scripts\python main.py --provider gemini --category "개발자 커리어" --count 5 --topics-only
```

### 6. HTML 파일로 생성 및 기존 MD 파일 변환 (`--convert`, `convert`)
마크다운을 지원하지 않는 블로그 에디터(네이버 블로그 등)에 바로 복사·붙여넣기할 수 있도록 `.md` 대신 `.html` 파일로 생성하거나, 이미 만들어 둔 `.md` 파일을 `.html`로 변환할 수 있습니다:
```powershell
# 생성 시 바로 HTML(.html) 파일로 저장
.\.venv\Scripts\python main.py --provider gemini --category "IT/AI" --count 2 --convert

# 기존 output/ 폴더의 모든 .md 파일을 .html로 일괄 변환
.\.venv\Scripts\python main.py convert

# 특정 .md 파일 하나만 변환
.\.venv\Scripts\python main.py convert output\파일명.md
```

대화형 메뉴(`.\.venv\Scripts\python main.py`)에서도 **6번(출력 형식 선택)**으로 기본 형식을 MD/HTML로 전환하거나, **7번(기존 MD 파일 HTML 변환)**으로 저장된 `.md` 파일을 골라 바로 변환할 수 있습니다.

생성된 파일은 기본적으로 `output/` 폴더에 `YYYYMMDD_HHMMSS_{provider}_{제목}.md` (또는 HTML 모드 시 `.html`) 형식으로 저장됩니다.

## NVIDIA 출력 토큰 한도

NVIDIA 모델의 응답은 요청 한 번에 최대 16,384토큰으로 제한됩니다. 추론 모델은 추론 과정도 이 한도에 포함되므로 실제 글보다 많은 토큰을 씁니다.

- 응답이 한도에 걸려 잘리면 글을 저장하지 않고 오류를 표시합니다. `--length short`로 분량을 줄이거나 다른 모델을 사용하세요.
- 모델마다 허용하는 한도가 달라 요청이 거부될 수 있습니다. 이때는 `blog_generator/providers/nvidia_provider.py`의 `MAX_OUTPUT_TOKENS` 값을 낮추세요.

## 요청 시간 제한과 재시도

서버가 혼잡하거나 응답이 늦으면 자동으로 다시 요청합니다.

| 항목 | Gemini | NVIDIA |
|---|---|---|
| 시간 제한 (시도 1회당) | 120초 | 300초 |
| 시도 횟수 (첫 요청 포함) | 최대 3회 | 최대 3회 |
| 재시도 간격 | 약 5초, 10초 | 약 0.5초, 1초 (서버가 대기 시간을 지정하면 그에 따름) |
| 모두 시간 초과될 때 걸리는 시간 | 약 6분 | 약 15분 |

시간 초과, 연결 실패, 사용량 초과(429), 서버 오류(5xx)일 때 재시도합니다. 잘못된 요청이나 API 키 오류는 재시도하지 않습니다.

재시도할 때마다 이유와 대기 시간, 시도 횟수를 화면에 표시합니다. 모두 실패하면 오류를 표시하고 다음 글감이나 프로바이더로 넘어갑니다. 503 오류가 계속되면 나중에 다시 실행하거나 `--model`로 다른 모델을 지정하세요.

시간 제한과 시도 횟수는 `blog_generator/providers/` 폴더의 `gemini_provider.py`와 `nvidia_provider.py` 위쪽에 있는 상수에서 바꿀 수 있습니다.

## 라이선스

이 프로젝트는 [MIT 라이선스](LICENSE)로 배포됩니다. 저작권 표시와 라이선스 문구를 유지하면 상업적 이용을 포함해 자유롭게 사용, 수정, 재배포할 수 있습니다. 소프트웨어는 어떠한 보증도 없이 "있는 그대로" 제공됩니다.

Copyright (c) 2026 Yongho Cho
