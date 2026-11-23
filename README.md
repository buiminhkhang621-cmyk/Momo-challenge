# Momo-challenge


flowops-ai/
│
├── backend/
│   ├── main.py                  # FastAPI entry point [BE2-B]
│   ├── config.py                # Environment config [BE2-B]
│   │
│   ├── api/                     # [BE2-B]
│   │   ├── cases.py             # Case endpoints
│   │   ├── tasks.py             # Task endpoints
│   │   ├── evidence.py          # File upload endpoints
│   │   └── ai.py                # AI endpoints / integration
│   │
│   ├── models/                  # [BE2-A]
│   │   ├── case.py
│   │   ├── task.py
│   │   ├── source.py
│   │   ├── event.py
│   │   ├── evidence.py
│   │   └── resolution.py
│   │
│   ├── schemas/                 # Shared API contracts
│   │   ├── case.py
│   │   ├── task.py
│   │   ├── ai.py
│   │   └── evidence.py
│   │
│   ├── services/                # [BE2-A]
│   │   ├── case_service.py      # Case CRUD
│   │   ├── task_service.py      # Task CRUD
│   │   ├── workflow_service.py  # Status transitions
│   │   └── approval_service.py  # Human confirmation
│   │
│   ├── db/                      # [BE2-A]
│   │   ├── database.py          # SQLite connection
│   │   └── init_db.py
│   │
│   └── tests/
│       ├── test_api.py          # [BE2-B]
│       └── test_workflow.py     # [BE2-A]
│
├── ai/                          # [BE1]
│   ├── engine.py                # LLM client / orchestration
│   ├── extraction.py            # Issue & task extraction
│   ├── matching.py              # Task matching / deduplication
│   ├── resolution.py            # Resolution summary + reply
│   ├── memory.py                # Similar case retrieval
│   │
│   ├── prompts/
│   │   ├── issue.txt
│   │   ├── task.txt
│   │   └── resolution.txt
│   │
│   └── tests/
│       └── test_ai.py
│
├── frontend/                    # Day 5–8
│
├── sample_data/                 # Demo cases & transcripts
├── docs/
│   ├── architecture.md
│   └── api_contract.md
│
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
