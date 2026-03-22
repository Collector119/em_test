# Auth & Posts API

FastAPI + SQLAlchemy async + PostgreSQL + JWT (cookies)

---

## Запуск через Docker

```bash
cp .env.example .env
docker compose up --build
```

## Локальный запуск через uv

[uv](https://docs.astral.sh/uv/) — быстрый пакетный менеджер для Python, замена pip + venv.

### Установка uv

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Запуск

```bash
cp .env.example .env

uv sync

source .venv/bin/activate  # Windows: .venv\Scripts\activate

alembic upgrade head

uvicorn main:app --reload
```

Swagger: http://localhost:8000/docs

Тестовый admin: `admin@example.com` / `admin123`

---

## Переменные окружения

| Переменная | Описание |
|---|---|
| `JWK` | Секрет для подписи JWT |
| `DATABASE_URL` | Строка подключения к PostgreSQL |

---

## Схема БД

**users** — id, name, surname, email, password, role (`user`/`admin`), is_active

**posts** — id, user_id, title, text, created_at

Роль хранится прямо в таблице `users`. JWT содержит `user_id` и `role`, хранится в `HttpOnly` cookie.

---

## Аутентификация

Токен устанавливается в `HttpOnly` cookie при `/register` и `/login`, удаляется при `/logout`. `HttpOnly` запрещает чтение cookie из JavaScript, что защищает от XSS.

---

## Права доступа

| Эндпоинт | user | admin |
|---|---|---|
| GET /posts | только свои | все |
| GET /posts/{id} | только свои | любой |
| POST /posts | ✓ | ✓ |
| PUT /posts/{id} | только свои | любой |
| DELETE /posts/{id} | только свои | любой |
| GET /admin/users | ✗ | ✓ |
| PUT /admin/users/{id}/role | ✗ | ✓ |

**401** — cookie отсутствует или токен невалиден
**403** — пользователь определён, но прав недостаточно

---

## Эндпоинты

### Auth
| Метод | URL | Тело |
|---|---|---|
| POST | `/register` | name, surname, email, password, repeat_password |
| POST | `/login` | email, password |
| POST | `/logout` | — |

### User
| Метод | URL | Тело |
|---|---|---|
| PUT | `/user` | name, surname |
| DELETE | `/user` | — |

### Posts
| Метод | URL | Тело |
|---|---|---|
| GET | `/posts` | — |
| GET | `/posts/{post_id}` | — |
| POST | `/posts` | title, text |
| PUT | `/posts/{post_id}` | title, text |
| DELETE | `/posts/{post_id}` | — |

### Admin
| Метод | URL |
|---|---|
| GET | `/admin/users` |
| PUT | `/admin/users/{user_id}/role?role=admin` |

### Mock
| Метод | URL |
|---|---|
| GET | `/mock/posts` |
| GET | `/mock/users` |