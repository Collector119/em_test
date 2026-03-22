import os
from contextlib import asynccontextmanager
from typing import Annotated

import bcrypt
from dotenv import load_dotenv
from jose import jwt
from fastapi import FastAPI, Depends, HTTPException, Cookie, Response
from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import create_async_engine
from starlette import status
from pydantic import BaseModel

from db_additional import Database
from models import User, Post

load_dotenv()

JWK_SECRET = os.getenv("JWK")
DATABASE_URL = os.getenv("DATABASE_URL")

engine = create_async_engine(DATABASE_URL)
db = Database(engine)


class RegisterUser(BaseModel):
    name: str
    surname: str
    email: str
    password: str
    repeat_password: str


class LoginUser(BaseModel):
    email: str
    password: str


class UpdateUser(BaseModel):
    name: str
    surname: str


class CreatePost(BaseModel):
    title: str
    text: str


class UpdatePost(BaseModel):
    title: str
    text: str


def create_jwt(user_id: str, role: str) -> str:
    return jwt.encode({"user_id": user_id, "role": role}, JWK_SECRET, algorithm="HS256")


async def verify_jwt(access_token: Annotated[str | None, Cookie()] = None) -> dict:
    if not access_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = jwt.decode(access_token, JWK_SECRET, algorithms=["HS256"])
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    return payload


async def require_admin(payload: Annotated[dict, Depends(verify_jwt)]) -> dict:
    if payload.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admins only")
    return payload


async def get_current_user(payload: Annotated[dict, Depends(verify_jwt)]) -> User:
    result = await db.execute(select(User).where(User.id == payload["user_id"]))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user


@asynccontextmanager
async def lifespan(app: FastAPI):
    await test_admin()
    yield
    await db.conn_close()


async def test_admin():
    result = await db.execute(select(User).where(User.email == "admin@example.com"))
    if result.scalar_one_or_none():
        return
    hashed = bcrypt.hashpw("admin123".encode(), bcrypt.gensalt()).decode()
    admin = User(name="Admin", surname="Admin", email="admin@example.com", password=hashed, role="admin")
    async with db.AsyncSessionCustom() as session:
        session.add(admin)
        await session.commit()


app = FastAPI(lifespan=lifespan)


@app.post("/register", status_code=status.HTTP_201_CREATED)
async def register(data: RegisterUser, response: Response):
    if data.password != data.repeat_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Passwords do not match")

    existing = await db.execute(select(User).where(User.email == data.email))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already taken")

    hashed = bcrypt.hashpw(data.password.encode(), bcrypt.gensalt()).decode()
    user = User(name=data.name, surname=data.surname, email=data.email, password=hashed)

    async with db.AsyncSessionCustom() as session:
        session.add(user)
        await session.commit()

    token = create_jwt(user.id, user.role)
    response.set_cookie(key="access_token", value=token, httponly=True)
    return {"user": {"id": user.id, "name": user.name, "surname": user.surname, "email": user.email, "role": user.role}}


@app.post("/login")
async def login(data: LoginUser, response: Response):
    result = await db.execute(select(User).where(User.email == data.email))
    user = result.scalar_one_or_none()

    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    if not bcrypt.checkpw(data.password.encode(), user.password.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token = create_jwt(user.id, user.role)
    response.set_cookie(key="access_token", value=token, httponly=True)
    return {"user": {"id": user.id, "name": user.name, "surname": user.surname, "email": user.email, "role": user.role}}


@app.post("/logout")
async def logout(response: Response, payload: Annotated[dict, Depends(verify_jwt)]):
    response.delete_cookie("access_token")
    return {"detail": "Logged out"}


@app.put("/user")
async def update_user(current_user: Annotated[User, Depends(get_current_user)], data: UpdateUser):
    await db.execute(update(User).where(User.id == current_user.id).values(name=data.name, surname=data.surname))
    return {"id": current_user.id, "name": data.name, "surname": data.surname, "email": current_user.email}


@app.delete("/user")
async def delete_user(current_user: Annotated[User, Depends(get_current_user)]):
    await db.execute(update(User).where(User.id == current_user.id).values(is_active=False))
    return {"detail": "Account deactivated"}


@app.get("/posts")
async def get_posts(current_user: Annotated[User, Depends(get_current_user)]):
    if current_user.role == "admin":
        result = await db.execute(select(Post))
    else:
        result = await db.execute(select(Post).where(Post.user_id == current_user.id))
    posts = result.scalars().all()
    return [{"id": p.id, "user_id": p.user_id, "title": p.title, "text": p.text, "created_at": p.created_at} for p in posts]


@app.get("/posts/{post_id}")
async def get_post(post_id: str, current_user: Annotated[User, Depends(get_current_user)]):
    result = await db.execute(select(Post).where(Post.id == post_id))
    post = result.scalar_one_or_none()

    if not post:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

    if current_user.role != "admin" and post.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    return {"id": post.id, "user_id": post.user_id, "title": post.title, "text": post.text, "created_at": post.created_at}


@app.post("/posts", status_code=status.HTTP_201_CREATED)
async def create_post(current_user: Annotated[User, Depends(get_current_user)], data: CreatePost):
    post = Post(user_id=current_user.id, title=data.title, text=data.text)
    async with db.AsyncSessionCustom() as session:
        session.add(post)
        await session.commit()
    return {"id": post.id, "user_id": post.user_id, "title": post.title, "text": post.text, "created_at": post.created_at}


@app.put("/posts/{post_id}")
async def update_post(post_id: str, current_user: Annotated[User, Depends(get_current_user)], data: UpdatePost):
    result = await db.execute(select(Post).where(Post.id == post_id))
    post = result.scalar_one_or_none()

    if not post:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

    if current_user.role != "admin" and post.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    await db.execute(update(Post).where(Post.id == post_id).values(title=data.title, text=data.text))
    return {"id": post.id, "user_id": post.user_id, "title": data.title, "text": data.text, "created_at": post.created_at}


@app.delete("/posts/{post_id}")
async def delete_post(post_id: str, current_user: Annotated[User, Depends(get_current_user)]):
    result = await db.execute(select(Post).where(Post.id == post_id))
    post = result.scalar_one_or_none()

    if not post:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

    if current_user.role != "admin" and post.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    await db.execute(delete(Post).where(Post.id == post_id))
    return {"detail": "Post deleted"}


@app.get("/admin/users")
async def admin_get_users(payload: Annotated[dict, Depends(require_admin)]):
    result = await db.execute(select(User))
    users = result.scalars().all()
    return [{"id": u.id, "name": u.name, "surname": u.surname, "email": u.email, "role": u.role, "is_active": u.is_active} for u in users]


@app.put("/admin/users/{user_id}/role")
async def admin_set_role(user_id: str, role: str, payload: Annotated[dict, Depends(require_admin)]):
    if role not in ("user", "admin"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Role must be 'user' or 'admin'")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    await db.execute(update(User).where(User.id == user_id).values(role=role))
    return {"id": user.id, "email": user.email, "role": role}


@app.get("/mock/posts")
async def mock_posts(current_user: Annotated[User, Depends(get_current_user)]):
    return [
        {"id": "00000000-0000-0000-0000-000000000001", "user_id": current_user.id, "title": "Mock post 1", "text": "Text 1", "created_at": "2026-01-01T00:00:00"},
        {"id": "00000000-0000-0000-0000-000000000002", "user_id": current_user.id, "title": "Mock post 2", "text": "Text 2", "created_at": "2026-01-02T00:00:00"},
    ]


@app.get("/mock/users")
async def mock_users(payload: Annotated[dict, Depends(require_admin)]):
    return [
        {"id": "00000000-0000-0000-0000-000000000001", "name": "Alice", "surname": "Smith", "email": "alice@example.com", "role": "user", "is_active": True},
        {"id": "00000000-0000-0000-0000-000000000002", "name": "Bob", "surname": "Jones", "email": "bob@example.com", "role": "admin", "is_active": True},
    ]