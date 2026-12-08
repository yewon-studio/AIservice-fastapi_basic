"""
[LAB 3] 내 메모만 보기 — 사용자와 메모 연결 (외래 키 · 세션 인증)
=====================================================================
목표
  - memo 테이블에 user_id 외래 키(ForeignKey)를 추가해 '누구의 메모인지' 저장한다.
  - 로그인한 사용자를 찾는 get_current_user() 를 의존성으로 만들어 모든 메모 API 에 적용한다.
  - 조회·수정·삭제는 '내 메모' 안에서만 하도록 필터를 건다. (남의 메모는 404)
  - 메모 목록을 JSON 대신 HTML 페이지(memos.html)로 보여 준다.

★ 테이블 구조가 바뀌었습니다
  SQLite: 이 LAB 폴더의 memo.db 는 새로 만들어지므로 그대로 실행하면 됩니다.
  MySQL : 기존 memo 테이블에 user_id 가 없어서 오류가 납니다. 실습용이므로
          DROP TABLE memo; 후 다시 실행하세요. (create_all 은 기존 테이블을 바꾸지 않습니다)

실행
  uvicorn main:app --reload
  /docs 에서 signup → login → POST /memos/ 몇 개 → 브라우저로 http://127.0.0.1:8000/memos/
점검
  python check_lab.py
=====================================================================
"""
import os  # 환경 변수(SECRET_KEY, DATABASE_URL)를 읽기 위한 표준 모듈

# FastAPI 핵심 도구들
#   Depends       : 의존성 주입 (함수의 결과를 매개변수로 자동 전달)
#   FastAPI       : 앱 객체
#   HTTPException : 상태 코드(401, 404 등)와 함께 오류 응답을 만드는 예외
#   Request       : 요청 정보(세션 포함)에 접근하기 위한 객체
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.templating import Jinja2Templates  # HTML 템플릿(Jinja2) 렌더링 도우미
from passlib.context import CryptContext  # 비밀번호 해시/검증 도구
from pydantic import BaseModel, ConfigDict  # 요청·응답 데이터 형태를 검증하는 스키마
from sqlalchemy import Column, ForeignKey, Integer, String, create_engine  # DB 컬럼/엔진
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker  # ORM 도구
from starlette.middleware.sessions import SessionMiddleware  # 쿠키 기반 세션 미들웨어

# FastAPI 앱 객체: 이 객체에 경로(API)들을 등록하고, uvicorn 이 이 객체를 실행합니다.
app = FastAPI(title="마이 메모 앱")

# 세션 쿠키를 서명(위조 방지)할 때 쓰는 비밀 키. 환경 변수가 없으면 기본값을 씁니다.
# (실제 서비스에서는 반드시 추측하기 어려운 값으로 바꿔야 합니다.)
SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret-key")

# 세션 미들웨어 등록 → 이후 request.session 을 dict 처럼 사용할 수 있습니다.
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY)

# templates 폴더의 HTML 파일을 Jinja2 문법으로 채워서 돌려주는 도우미
templates = Jinja2Templates(directory="templates")

# 비밀번호 해시 설정: bcrypt 알고리즘 사용, 오래된 방식은 자동으로 deprecated 처리
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def get_password_hash(password: str) -> str:
    """평문 비밀번호를 bcrypt 해시 문자열로 바꿉니다. (DB 에는 해시만 저장)"""
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """입력한 평문 비밀번호가 저장된 해시와 일치하는지 확인합니다."""
    return pwd_context.verify(plain_password, hashed_password)


# ---------------------------------------------------------------
# 데이터베이스 설정
# ---------------------------------------------------------------
# 접속 주소: 환경 변수 DATABASE_URL 이 없으면 현재 폴더의 SQLite 파일(memo.db)을 사용
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./memo.db")

# SQLite 는 기본적으로 '만든 스레드에서만' 쓸 수 있어서, FastAPI 처럼 여러 스레드를
# 쓰는 환경에서는 check_same_thread=False 옵션이 필요합니다. (MySQL 등은 불필요)
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

# 엔진: DB 와의 실제 연결을 관리하는 객체
engine = create_engine(DATABASE_URL, connect_args=connect_args)

# 세션 공장: 요청마다 DB 세션(작업 단위)을 하나씩 만들어 줍니다.
#   autocommit=False → commit() 을 직접 호출해야 저장됨
#   autoflush=False  → 쿼리 전에 자동으로 변경 사항을 밀어 넣지 않음
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 모든 ORM 모델 클래스가 상속받을 기본 클래스
Base = declarative_base()


class User(Base):
    """users 테이블: 회원 정보"""
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)  # 기본 키(자동 증가)
    username = Column(String(100), unique=True, index=True)  # 로그인 아이디 (중복 불가)
    email = Column(String(200))  # 이메일
    hashed_password = Column(String(512))  # bcrypt 로 해시한 비밀번호


class UserCreate(BaseModel):
    """회원가입 요청 본문의 형태"""
    username: str
    email: str
    password: str


class UserLogin(BaseModel):
    """로그인 요청 본문의 형태"""
    username: str
    password: str


# ---------------------------------------------------------------
# [STEP 1] Memo 모델에 사용자 연결
#   user_id = Column(Integer, ForeignKey("users.id"))   ← users 테이블의 id 를 가리킴
#   title / content 는 nullable=False (빈 값 저장 방지)
#   user = relationship("User")                         ← memo.user 로 작성자 객체 접근
# ---------------------------------------------------------------
class Memo(Base):
    """memo 테이블: 메모 한 건 (누가 썼는지 user_id 로 연결)"""
    __tablename__ = "memo"
    id = Column(Integer, primary_key=True, index=True)  # 기본 키(자동 증가)

    # ===== TODO: 이 부분을 완성하세요 (위 설명의 순서를 따라가세요) =====
    # nullable=False → 제목/내용이 비어(NULL) 있는 메모는 저장되지 않습니다.
    title = Column(String(100), nullable=False)
    content = Column(String(1000), nullable=False)

    # 외래 키: users 테이블의 id 값을 가리킵니다. (이 메모의 작성자)
    # nullable=False → 작성자 없는 메모는 만들 수 없습니다.
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)

    # 관계 설정: memo.user 로 작성자(User 객체)에 바로 접근할 수 있습니다.
    # (DB 컬럼은 아니고, 파이썬 쪽에서 편하게 쓰기 위한 연결입니다.)
    user = relationship("User")


class MemoCreate(BaseModel):
    """메모 생성 요청 본문: 제목과 내용은 필수"""
    title: str
    content: str


class MemoUpdate(BaseModel):
    """메모 수정 요청 본문: 바꾸고 싶은 항목만 보내면 됨 (생략하면 None)"""
    title: str | None = None
    content: str | None = None


class MemoOut(BaseModel):
    """메모 응답 형태 (DB 모델 → JSON 변환용)"""
    # from_attributes=True → SQLAlchemy 객체(memo.title 같은 속성)를 그대로 읽어 변환
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int | None = None
    title: str
    content: str


# 정의한 모델(User, Memo)에 맞춰 테이블이 없으면 생성합니다.
# (이미 있는 테이블은 바꾸지 않으므로, 구조가 바뀌면 MySQL 은 DROP 이 필요)
Base.metadata.create_all(bind=engine)


def get_db():
    """요청마다 DB 세션을 열어 주고, 응답이 끝나면 반드시 닫는 의존성 함수"""
    db = SessionLocal()
    try:
        yield db  # 이 값이 엔드포인트의 db 매개변수로 전달됩니다.
    finally:
        db.close()  # 오류가 나도 항상 연결을 반납


# ---------------------------------------------------------------
# [STEP 2] 로그인한 사용자 찾기 (의존성)
#   username = request.session.get("username")
#   None 이면           raise HTTPException(401, "Not authorized")
#   DB 에서 User 조회 → 없으면 raise HTTPException(404, "User not found")
#   return user
#   ※ 원본 코드는 이 5줄을 메모 API 네 곳에 복사해 두었습니다. 함수로 빼서
#     Depends(get_current_user) 로 받으면 한 곳만 고치면 됩니다.
# ---------------------------------------------------------------
def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """세션에 저장된 username 으로 현재 로그인한 User 를 찾아 돌려줍니다."""
    # ===== TODO: 이 부분을 완성하세요 (위 설명의 순서를 따라가세요) =====
    # 로그인할 때 request.session["username"] 에 넣어 둔 값을 꺼냅니다.
    username = request.session.get("username")

    # 세션에 값이 없다 = 로그인하지 않았다 → 401 (인증 안 됨)
    if username is None:
        raise HTTPException(status_code=401, detail="Not authorized")

    # 세션의 username 으로 DB 에서 사용자 조회
    user = db.query(User).filter(User.username == username).first()

    # 세션에는 있는데 DB 에 없는 경우(탈퇴 등) → 404
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    return user


# ---------------------------------------------------------------
# 회원가입 · 로그인 · 로그아웃 (LAB 2 와 동일)
# ---------------------------------------------------------------
@app.post("/signup")
def signup(signup_data: UserCreate, db: Session = Depends(get_db)):
    """회원가입: 비밀번호를 해시해서 새 User 를 저장합니다."""
    hashed_password = get_password_hash(signup_data.password)  # 평문 → 해시
    new_user = User(username=signup_data.username, email=signup_data.email,
                    hashed_password=hashed_password)
    db.add(new_user)  # 저장 대기열에 추가
    db.commit()  # 실제로 DB 에 반영
    db.refresh(new_user)  # DB 가 부여한 id 등을 객체에 다시 읽어 옴
    return {"message": "Account created successfully", "user_id": new_user.id}


@app.post("/login")
def login(request: Request, signin_data: UserLogin, db: Session = Depends(get_db)):
    """로그인: 아이디·비밀번호가 맞으면 세션에 username 을 기록합니다."""
    user = db.query(User).filter(User.username == signin_data.username).first()
    # 사용자가 있고 비밀번호도 일치해야 성공
    if user and verify_password(signin_data.password, user.hashed_password):
        request.session["username"] = user.username  # 세션(쿠키)에 로그인 표시
        return {"message": "Logged in successfully"}
    # 아이디가 틀린 건지 비밀번호가 틀린 건지는 일부러 알려 주지 않습니다.
    raise HTTPException(status_code=401, detail="Invalid credentials")


@app.post("/logout")
async def logout(request: Request):
    """로그아웃: 세션에서 username 을 제거합니다. (없어도 오류 없음)"""
    request.session.pop("username", None)
    return {"message": "Logged out successfully"}


# ---------------------------------------------------------------
# [STEP 3] 메모 생성: 작성자 기록
#   user: User = Depends(get_current_user) 로 로그인 사용자를 받고
#   Memo(user_id=user.id, title=..., content=...) 로 저장
# ---------------------------------------------------------------
@app.post("/memos/", response_model=MemoOut)
def create_memo(memo: MemoCreate, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    """새 메모를 만들고, 작성자(로그인한 사용자)의 id 를 함께 저장합니다."""
    # ===== TODO: 이 부분을 완성하세요 (위 설명의 순서를 따라가세요) =====
    # 요청 본문의 title/content + 로그인 사용자의 id 로 Memo 객체 생성
    new_memo = Memo(user_id=user.id, title=memo.title, content=memo.content)
    db.add(new_memo)  # 저장 대기열에 추가
    db.commit()  # DB 에 반영
    db.refresh(new_memo)  # 자동 생성된 id 를 다시 읽어 옴
    return new_memo  # response_model=MemoOut 이 JSON 으로 변환


# ---------------------------------------------------------------
# [STEP 4] 내 메모 목록 → HTML 페이지
#   memos = db.query(Memo).filter(Memo.user_id == user.id).all()
#   return templates.TemplateResponse(request, "memos.html", {"memos": memos})
#   (templates/memos.html 의 TODO 도 함께 완성하세요)
# ---------------------------------------------------------------
@app.get("/memos/")
def list_memos(request: Request, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    """로그인한 사용자 본인의 메모만 모아 HTML 페이지로 보여 줍니다."""
    # ===== TODO: 이 부분을 완성하세요 (위 설명의 순서를 따라가세요) =====
    # user_id 가 내 id 와 같은 메모만 조회 → 남의 메모는 목록에 나오지 않습니다.
    memos = db.query(Memo).filter(Memo.user_id == user.id).all()
    # memos.html 템플릿에 memos 리스트를 넘겨 렌더링 (request 는 렌더링에 필수)
    return templates.TemplateResponse(request, "memos.html", {"memos": memos})


# ---------------------------------------------------------------
# [STEP 5] 수정 · 삭제: '내 메모'에서만 찾기
#   db.query(Memo).filter(Memo.id == memo_id, Memo.user_id == user.id).first()
#   → 남의 메모 id 를 넣어도 None → 404  (존재 여부조차 알려 주지 않음)
# ---------------------------------------------------------------
@app.put("/memos/{memo_id}", response_model=MemoOut)
def update_memo(memo_id: int, memo: MemoUpdate, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    """내 메모 한 건을 수정합니다. 보낸 항목(title/content)만 바뀝니다."""
    # ===== TODO: 이 부분을 완성하세요 (위 설명의 순서를 따라가세요) =====
    # id 가 같고 + 작성자가 나인 메모만 찾습니다. (남의 메모면 None)
    db_memo = db.query(Memo).filter(Memo.id == memo_id, Memo.user_id == user.id).first()
    if db_memo is None:
        # 없는 메모든 남의 메모든 똑같이 404 → 다른 사람 메모의 존재 여부를 숨깁니다.
        raise HTTPException(status_code=404, detail="Memo not found")

    # 값이 들어온 항목만 갱신 (None 이면 '수정 안 함')
    if memo.title is not None:
        db_memo.title = memo.title
    if memo.content is not None:
        db_memo.content = memo.content

    db.commit()  # 변경 사항 저장
    db.refresh(db_memo)  # 최신 상태로 다시 읽기
    return db_memo


@app.delete("/memos/{memo_id}")
def delete_memo(memo_id: int, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    """내 메모 한 건을 삭제합니다."""
    # ===== TODO: 이 부분을 완성하세요 (위 설명의 순서를 따라가세요) =====
    # 수정과 마찬가지로 '내 메모' 안에서만 찾습니다.
    db_memo = db.query(Memo).filter(Memo.id == memo_id, Memo.user_id == user.id).first()
    if db_memo is None:
        raise HTTPException(status_code=404, detail="Memo not found")

    db.delete(db_memo)  # 삭제 대기열에 추가
    db.commit()  # DB 에 반영
    return {"message": "Memo deleted successfully"}


@app.get("/")
async def read_root(request: Request):
    """홈 페이지: home.html 을 렌더링합니다. ({{ app_name }} 자리에 값 전달)"""
    return templates.TemplateResponse(request, "home.html", {"app_name": "마이 메모 앱"})


@app.get("/about")
async def about():
    """소개: JSON 으로 message 를 돌려줍니다. (dict 를 return 하면 자동 JSON 변환)"""
    return {"message": "이것은 마이 메모 앱의 소개 페이지입니다."}
