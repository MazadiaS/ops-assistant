# Internal AI Operations Assistant + Voice Agent

**Full Project Documentation**  
Portfolio-ready Full-Stack AI System  
Designed to match production requirements of a US-based IT services company

---

## 1. Project Overview

**Name:** Internal AI Operations Assistant + Voice Agent  
**Type:** Internal tooling + conversational AI system  
**Purpose:** An internal assistant that company employees can talk to (via chat or voice) to look up client information, create tickets, summarize activity, and trigger internal workflows.

This project demonstrates:
- Full-stack development (Next.js + TypeScript + Python FastAPI)
- Advanced AI Agents with tool calling and multi-step reasoning
- Voice interface (Speech-to-Text + Text-to-Speech)
- Internal tooling and permission systems
- Real-time streaming
- Dockerized deployment and monitoring

---

## 2. Core Features

### Conversational Interface
- Modern chat UI with streaming responses
- Full conversation history
- Tool call visibility (what the agent is doing)

### Voice Mode
- Speech-to-Text (Whisper or browser Web Speech API)
- Text-to-Speech responses
- Push-to-talk or continuous listening mode

### AI Agent Capabilities
- Look up client and organization information
- Create and update tasks / tickets
- Summarize recent activity
- Search internal knowledge base
- Trigger internal automations
- Respect role-based permissions

### Admin Features
- Manage available tools and permissions
- View conversation history across users
- Monitor agent performance and costs
- Prompt and tool configuration

### Security & Permissions
- Role-based tool access
- Audit logging of every action
- Organization / team scoping

---

## 3. Tech Stack

| Layer              | Technology                                      |
|--------------------|-------------------------------------------------|
| Frontend           | Next.js 15 (App Router) + TypeScript + Tailwind CSS + shadcn/ui + Framer Motion |
| Backend            | Python 3.12 + FastAPI                           |
| Database           | PostgreSQL + pgvector (for knowledge base)      |
| Authentication     | JWT (Access + Refresh tokens)                   |
| AI                 | OpenAI / Anthropic API with Tool Calling        |
| Voice              | Whisper (STT) + TTS (OpenAI or ElevenLabs)      |
| Real-time          | Server-Sent Events (SSE) or WebSockets          |
| Background Jobs    | ARQ + Redis                                     |
| Containerization   | Docker + Docker Compose                         |
| Reverse Proxy      | Nginx                                           |
| Monitoring         | Structured JSON logs + Health endpoints + cost tracking |

---

## 4. System Architecture

```
┌─────────────────────────────────────┐
│           Next.js Frontend          │
│  (Chat UI + Voice Interface)        │
└──────────────────┬──────────────────┘
                   │ HTTPS / SSE / WebSocket
┌──────────────────▼──────────────────┐
│            FastAPI Backend          │
│  • Auth & Permissions               │
│  • AI Agent Service                 │
│  • Voice Pipeline (STT → Agent → TTS)│
│  • Knowledge Base / RAG             │
│  • Internal Tools                   │
└────────────┬────────────┬───────────┘
             │            │
     ┌───────▼──────┐  ┌──▼──────────┐
     │  PostgreSQL  │  │    Redis    │
     │  + pgvector  │  └─────────────┘
     └──────────────┘
```

**Voice Flow:**
1. User speaks → Speech-to-Text
2. Text sent to AI Agent
3. Agent uses tools if needed
4. Response generated
5. Text-to-Speech played back to user

---

## 5. Database Schema (Simplified)

**Main Tables:**
- `users` (with roles and permissions)
- `conversations`
- `messages`
- `tool_calls`
- `clients` / `organizations`
- `tasks`
- `knowledge_documents`
- `document_chunks` (with embeddings)
- `activity_logs`
- `agent_configs`

---

## 6. AI Agent Design

### System Prompt (Core)
> You are an internal Operations Assistant for the company.  
> You help employees look up information, create tasks, and perform internal actions.  
> You must respect the user’s role and only use tools they are allowed to access.  
> Be concise, accurate, and always confirm important actions.

### Available Tools (examples)
- `get_client_info`
- `search_knowledge_base`
- `create_task`
- `update_task`
- `summarize_recent_activity`
- `trigger_internal_workflow`
- `log_activity`

Tools are filtered based on the current user’s permissions.

---

## 7. Frontend Structure

```
frontend/
├── app/
│   ├── (auth)/
│   ├── (app)/
│   │   ├── chat/
│   │   ├── voice/
│   │   ├── history/
│   │   └── admin/
│   └── layout.tsx
├── components/
│   ├── chat-interface.tsx
│   ├── voice-controls.tsx
│   ├── tool-call-card.tsx
│   ├── conversation-list.tsx
│   └── ui/
├── lib/
│   ├── voice.ts
│   └── api-client.ts
└── types/
```

---

## 8. Backend Structure

```
backend/
├── app/
│   ├── main.py
│   ├── core/
│   ├── models/
│   ├── schemas/
│   ├── api/
│   │   ├── chat.py
│   │   ├── voice.py
│   │   ├── admin.py
│   │   └── tools.py
│   ├── services/
│   │   ├── agent_service.py
│   │   ├── voice_service.py
│   │   ├── rag_service.py
│   │   └── permission_service.py
│   └── tools/
├── alembic/
├── Dockerfile
└── requirements.txt
```

---

## 9. Authentication & Authorization

- JWT-based authentication
- Role-based access control (e.g. Support, Manager, Admin)
- Tool-level permissions (some tools only available to certain roles)
- Full audit trail of every tool call and action

---

## 10. Deployment

**Recommended Production Stack:**
- Frontend → Vercel or Docker
- Backend → Docker on Linux VPS
- Database → Managed PostgreSQL or self-hosted
- Redis → Docker or managed
- Voice services → OpenAI Whisper + TTS (or self-hosted alternatives)
- Reverse Proxy → Nginx + Let’s Encrypt
- Process Management → Docker Compose

Includes health checks, structured logging, cost tracking, and basic monitoring.

---

## 11. Local Development Setup

1. Clone the repository
2. Copy `.env.example` → `.env` and fill in values (including voice API keys)
3. Start infrastructure:
   ```bash
   docker compose up -d
   ```
4. Run database migrations
5. Start backend:
   ```bash
   uvicorn app.main:app --reload
   ```
6. Start frontend:
   ```bash
   npm run dev
   ```

---

## 12. Why This Project is Strong

- Demonstrates advanced AI Agent capabilities
- Includes real voice interface (STT + TTS)
- Strong focus on internal tooling and permissions
- Real-time streaming experience
- Clean architecture and production deployment
- Shows ability to build sophisticated internal systems
- Directly matches “voice agents” and “internal tooling” requirements

---

## License

MIT (or private – depending on usage)

---

**This documentation is ready to be used as the main `README.md` of the project.**
