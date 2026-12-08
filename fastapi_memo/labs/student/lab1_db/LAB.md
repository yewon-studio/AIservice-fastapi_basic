# LAB 1 · DB 연결과 메모 CRUD 

원본 폴더: `01_FASTAPIDB`  
SQLAlchemy 로 메모를 DB 에 저장하고, 생성·조회·수정·삭제 API 를 만듭니다.

## 학습 목표S
- 모델(테이블)과 스키마(요청/응답 모양)를 구분해서 정의한다
- `Depends(get_db)` 로 요청마다 DB 세션을 열고 닫는다
- CRUD 를 HTTP 메서드(POST/GET/PUT/DELETE)에 대응시킨다

## 실습 단계
| STEP | 파일 | 할 일 |
|---|---|---|
| STEP 1 | main.py | `Memo` 모델에 title·content 컬럼 |
| STEP 2 | main.py | `MemoCreate`·`MemoUpdate` 스키마 |
| STEP 3 | main.py | `get_db()` 세션 의존성 |
| STEP 4 | main.py | `POST /memos/` 생성 |
| STEP 5 | main.py | `GET /memos/` 목록 |
| STEP 6 | main.py | `PUT /memos/{id}` 수정 (없으면 404) |
| STEP 7 | main.py | `DELETE /memos/{id}` 삭제 (없으면 404) |

## 실행
```bash
cd labs/student/lab1_db
uvicorn main:app --reload
# /docs 에서 POST → GET → PUT → DELETE 순서로 Try it out
python check_lab.py
```

## 확인
- [ ] memo.db 파일이 생긴다 (SQLite)
- [ ] `/docs` 에서 만든 메모가 GET 목록에 나온다
- [ ] 없는 id 를 수정·삭제하면 404
- [ ] `python check_lab.py` 7 / 7 통과

## 자주 나는 오류
| 증상 | 원인 · 해결 |
|---|---|
| `sqlite3.ProgrammingError: SQLite objects created in a thread…` | `connect_args={"check_same_thread": False}` 가 빠졌습니다 (코드에 이미 들어 있음) |
| POST 가 422 | 요청 본문에 title·content 둘 다 있어야 합니다. 응답 detail 에 빠진 필드가 나옵니다 |
| `ResponseValidationError` | `MemoOut` 의 필드와 모델 컬럼 이름이 다르거나 `from_attributes=True` 가 없습니다 |
| MySQL: `Access denied` / `Unknown database` | DB(my_memo_app)와 계정(funcoding)을 먼저 만들어야 합니다 |

## 도전 과제
- `GET /memos/{id}` 단건 조회 추가 (없으면 404)
- `GET /memos/?q=회의` 제목 검색 (`Memo.title.contains(q)`)
- DB Browser for SQLite 로 memo.db 를 열어 실제 행 확인

> 개념 설명과 도식은 `lesson_plan/` 의 HTML 교안을 함께 보세요.
