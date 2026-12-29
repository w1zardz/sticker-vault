---
description: "Единые правила публичного репозитория w1zardz/sticker-vault (Telegram-бот и статическая витрина стикеров docs/): IPv4 long-polling с таймаутами, сборка tools/build.py и приватность."
---

# `AGENTS.md` — единые правила `sticker-vault` (декабрь 2026)

## 1. Навигация (`CodeGraph` первым) и публичный Git

- **CodeGraph — СТРОГО ПЕРВЫМ:** перед `grep`/`rg` и массовым чтением файлов вызывай MCP `codegraph_explore` или `codegraph explore "<символы или вопрос>"` (`.codegraph/` в Git не добавлять).
- **Публичный репозиторий (`w1zardz/sticker-vault`):**
  - ⛔ Строго запрещено коммитить `.env`, токены бота, приватные IP, домашние пути ОС, личную почту/ПДн и любые AI-трейлеры (`Co-Authored-By`, `Generated-by` и др.).
  - Git identity: `w1zardz <28670589+w1zardz@users.noreply.github.com>`. Коммитить и пушить только явные пути.

## 2. Архитектура и инварианты (`bot/`, `src/`, `tools/`, `docs/`)

- `tools/build.py` и `tools/make_packs.py` дедуплицируют стикеры и собирают статическую витрину в `docs/` (`docs/index.html`, `docs/data.json`, `docs/s/`).
- В `bot/` все запросы к Telegram Bot API (`getUpdates` long-polling и загрузка медиа) обязаны использовать явный IPv4-транспорт и конечные таймауты сокета/запроса, чтобы обрывы IPv6/сети не приводили к зависанию или бесконечному `fetch failed`.
