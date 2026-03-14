# Multi-Agent Meal Planner

A sophisticated multi-agent system that generates **personalized weekly meal plans** using LLM-powered agents orchestrated by **LangGraph**. The system optimizes for nutrition, budget, cooking time, and user preferences through a self-correcting violation-driven repair loop.

> **Output Analysis**: For detailed analysis of generated meal plans, including performance metrics, common patterns, and recommendations, see **[OUTPUT_ANALYSIS.md](./OUTPUT_ANALYSIS.md)**.

---

## Table of Contents

- [Features](#features)
- [Architecture Overview](#architecture-overview)
- [System Requirements](#system-requirements)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [API Reference](#api-reference)
- [Agents](#agents)
- [Tools](#tools)
- [External Services](#external-services)
- [Data Flow](#data-flow)
- [Storage Layer](#storage-layer)
- [Monitoring & Observability](#monitoring--observability)
- [Project Structure](#project-structure)
- [Testing](#testing)
- [Deployment](#deployment)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## Features

### Core Capabilities
- **Personalized Meal Plans**: Generates 7-day meal plans with breakfast, lunch, dinner, and snacks
- **Nutritional Optimization**: Meets calorie, protein, and macro targets with 15% tolerance
- **Budget Management**: Stays within weekly budget constraints with cost breakdowns
- **Time-Aware Scheduling**: Respects max cooking time limits and batch cooking preferences
- **Dietary Compliance**: Handles vegetarian, vegan, keto, paleo, pescatarian diets
- **Allergen Safety**: Strictly avoids user allergens (peanut, dairy, gluten, etc.)
- **Variety Optimization**: Ensures minimum unique dinners and limits recipe repetition

### Smart Features
- **Shopping Lists**: Aggregated, categorized ingredient lists with cost estimates
- **Prep Schedules**: Cook day optimization with batch cooking assignments
- **Ingredient Overlap**: Maximizes shared ingredients to reduce waste and cost
- **Leftover Management**: Marks appropriate meals as leftovers
- **Multi-Tier Nutrition Lookup**: Local DB → USDA API → Open Food Facts → LLM estimation

---

## Architecture Overview

### High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              CLIENT REQUEST                                  │
│                    (UserProfile + constraints + goals)                       │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              FASTAPI SERVER                                  │
│                         POST /v1/plan/sync or /v1/plan                       │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                         LANGGRAPH STATE MACHINE                              │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐    ┌─────────────┐   │
│  │  Normalize  │───▶│    Fetch    │───▶│  Normalize  │───▶│   Enrich    │   │
│  │   Input     │    │  Candidates │    │   Recipes   │    │  Nutrition  │   │
│  └─────────────┘    └─────────────┘    └─────────────┘    └─────────────┘   │
│                                                                   │          │
│                                                                   ▼          │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │                         REPAIR LOOP                                  │    │
│  │  ┌─────────────┐    ┌─────────────┐    ┌─────────────────────────┐  │    │
│  │  │   Draft     │───▶│  Evaluate   │───▶│  Conditional Router     │  │    │
│  │  │   Plan      │    │   Plan      │    │  (violation-driven)     │  │    │
│  │  └─────────────┘    └─────────────┘    └───────────┬─────────────┘  │    │
│  │                            ▲                       │                 │    │
│  │                            │           ┌───────────┼───────────┐     │    │
│  │                            │           ▼           ▼           ▼     │    │
│  │                      ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌────────┐ │    │
│  │                      │Curator  │ │Nutrition│ │Budgeter │ │Schedule│ │    │
│  │                      │ Agent   │ │  Agent  │ │ Agent   │ │ Agent  │ │    │
│  │                      └────┬────┘ └────┬────┘ └────┬────┘ └───┬────┘ │    │
│  │                           └───────────┴──────────┴───────────┘      │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                      │                                       │
│                                      ▼                                       │
│                            ┌─────────────────┐                               │
│                            │    Finalize     │                               │
│                            │    Outputs      │                               │
│                            └─────────────────┘                               │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              FINAL OUTPUT                                    │
│   MealPlan + ShoppingList + PrepSchedule + EvaluationReport + Metrics       │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Technology Stack

| Layer | Technology | Purpose |
|-------|------------|---------|
| **API** | FastAPI | REST API with async support, OpenAPI docs |
| **Orchestration** | LangGraph | State machine for agent workflow |
| **LLM** | OpenAI GPT-4 / Anthropic Claude | Agent reasoning and decision making |
| **Database** | PostgreSQL + asyncpg | Plan persistence and history |
| **Cache** | Redis | Nutrition data caching, session management |
| **Metrics** | Prometheus + Grafana | Application metrics and dashboards |
| **Logs** | ELK Stack (Elasticsearch, Logstash, Kibana) | Centralized logging |
| **Tracing** | Jaeger | Distributed tracing |
| **Containers** | Docker + Docker Compose | Deployment and local development |

---

## System Requirements

### Required
- **Python**: 3.11 or higher
- **LLM API Key**: OpenAI API key OR Anthropic API key (at least one required)

### Optional (Enhanced Features)
- **PostgreSQL**: 15+ for plan persistence (defaults to in-memory if unavailable)
- **Redis**: 7+ for caching (gracefully degrades without it)
- **Docker**: For containerized deployment
- **USDA API Key**: For authoritative nutrition data (DEMO_KEY works with rate limits)

### Hardware Recommendations
- **RAM**: 4GB minimum, 8GB recommended
- **Storage**: 1GB for application and data files
- **Network**: Stable internet for external API calls

---

## Quick Start

### 1. Clone and Setup Environment

```bash
# Clone the repository
git clone <repository-url>
cd multi-agent-meal-planner

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install dependencies
pip install -e ".[dev]"
```

### 2. Configure Environment Variables

```bash
# Copy example environment file
cp .env.example .env

# Edit .env with your API keys
# Required: At least one of OPENAI_API_KEY or ANTHROPIC_API_KEY
```

### 3. Start the API Server

```bash
# Development mode with hot reload
uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

# Or run directly
python -m src.main
```

### 4. Generate Your First Meal Plan

```bash
# Create a meal plan synchronously
curl -X POST http://localhost:8000/v1/plan/sync \
  -H "Content-Type: application/json" \
  -d '{
    "profile": {
      "profile_id": "my_first_plan",
      "name": "Test User",
      "diet": ["omnivore"],
      "allergens": [],
      "goals": {
        "calories_per_day": 2000,
        "protein_g_per_day": 100
      },
      "constraints": {
        "budget_per_week_usd": 100,
        "max_cook_time_min": 45
      }
    }
  }'
```

### 5. Access the API Documentation

Open http://localhost:8000/docs for interactive Swagger documentation.

---

## Configuration

### Environment Variables

Create a `.env` file in the project root with the following variables:

#### Required - LLM Provider (at least one)

```bash
# OpenAI (for GPT-4)
OPENAI_API_KEY=sk-your-openai-api-key

# OR Anthropic (for Claude)
ANTHROPIC_API_KEY=sk-ant-your-anthropic-api-key
```

#### Optional - External Services

```bash
# USDA FoodData Central API (nutrition data)
# Get a free key at: https://fdc.nal.usda.gov/api-key-signup.html
# DEMO_KEY works but has rate limits
USDA_API_KEY=DEMO_KEY

# External API URLs (defaults shown)
THEMEALDB_BASE_URL=https://www.themealdb.com/api/json/v1/1
OPENFOODFACTS_BASE_URL=https://world.openfoodfacts.org
```

#### Optional - Infrastructure

```bash
# PostgreSQL Database
DATABASE_URL=postgresql+asyncpg://mealplanner:mealplanner_dev@localhost:5432/mealplanner

# Redis Cache
REDIS_URL=redis://localhost:6379
```

#### Optional - Model Configuration

```bash
# LLM Model (default: gpt-4)
MODEL_NAME=gpt-4

# Temperature for LLM calls (0.0-2.0, default: 0.7)
TEMPERATURE=0.7

# Maximum repair iterations (1-20, default: 5)
MAX_ITERATIONS=5
```

#### Optional - Monitoring

```bash
# Logging level (DEBUG, INFO, WARNING, ERROR)
LOG_LEVEL=INFO

# Enable Prometheus metrics
ENABLE_METRICS=true

# Rate limiting
RATE_LIMIT_PER_MINUTE=60

# Max cost per request (USD)
MAX_COST_PER_REQUEST=0.50
```

---

## API Reference

### Base URL
```
http://localhost:8000
```

### Endpoints

#### Health Check
```http
GET /health
```
Returns service health status, version, and uptime.

**Response:**
```json
{
  "status": "healthy",
  "version": "1.0.0",
  "uptime_seconds": 3600.5
}
```

#### Readiness Check
```http
GET /ready
```
Kubernetes-compatible readiness probe.

---

#### Create Meal Plan (Async)
```http
POST /v1/plan
```
Starts asynchronous meal plan generation. Returns immediately with a task ID.

**Request Body:** `PlanRequest`
```json
{
  "profile": {
    "profile_id": "unique_id",
    "name": "User Name",
    "diet": ["omnivore"],
    "allergens": ["peanut", "shellfish"],
    "dislikes": ["mushrooms"],
    "goals": {
      "calories_per_day": 2200,
      "protein_g_per_day": 140,
      "carbs_g_per_day": 250,
      "fat_g_per_day": 70
    },
    "preferences": {
      "cuisines": ["italian", "asian"],
      "variety_min_unique_dinners": 5,
      "max_repetition_per_week": 2
    },
    "constraints": {
      "budget_per_week_usd": 100,
      "max_cook_time_min": 45
    },
    "schedule": {
      "cook_days": ["sun", "wed"],
      "batch_cooking_preferred": true
    }
  },
  "week_start": "2024-01-15",
  "max_iterations": 5
}
```

**Response:**
```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending",
  "plan": null,
  "iterations_used": 0
}
```

---

#### Get Plan Status
```http
GET /v1/plan/{task_id}
```
Retrieves the status and result of a meal plan generation task.

**Response (completed):**
```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "plan": {
    "plan_id": "...",
    "profile_id": "unique_id",
    "week_start": "2024-01-15",
    "days": [...],
    "recipes": {...},
    "nutrition_summary": {...},
    "cost_summary": {...},
    "shopping_list": {...},
    "prep_schedule": {...},
    "evaluation": {...}
  },
  "iterations_used": 3,
  "processing_time_ms": 45000
}
```

---

#### Create Meal Plan (Sync)
```http
POST /v1/plan/sync
```
Generates a meal plan synchronously (blocking). Use for testing or when immediate results are needed.

**Note:** May timeout for complex plans. Use async endpoint for production.

---

#### List Plans
```http
GET /v1/plans?limit=50&offset=0&status=completed
```
Lists all generated plans with optional filtering.

**Query Parameters:**
- `limit` (int): Maximum results (default: 50)
- `offset` (int): Pagination offset (default: 0)
- `status` (string): Filter by status (pending, running, completed, failed)

---

#### Search Recipes
```http
GET /v1/recipes/search?query=chicken&limit=10
```
Searches for recipes across local store and TheMealDB.

---

### Data Models

#### UserProfile
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `profile_id` | string | Yes | Unique identifier |
| `name` | string | No | Display name |
| `diet` | DietType[] | No | Diet restrictions |
| `allergens` | string[] | No | Allergens to avoid |
| `dislikes` | string[] | No | Disliked ingredients |
| `goals` | NutritionGoals | No | Nutrition targets |
| `preferences` | UserPreferences | No | Taste preferences |
| `constraints` | UserConstraints | No | Hard constraints |
| `schedule` | UserSchedule | No | Cooking schedule |

#### DietType (enum)
- `omnivore` - No restrictions
- `vegetarian` - No meat
- `vegan` - No animal products
- `pescatarian` - Fish but no other meat
- `keto` - Low carb, high fat
- `paleo` - No grains, dairy, legumes

#### MealType (enum)
- `breakfast`
- `lunch`
- `dinner`
- `snack`

---

## Agents

### Agent Architecture

All agents inherit from `BaseAgent` which provides:
- LLM client initialization (GPT-4 or Claude)
- Tool binding and version-tolerant execution
- Structured output parsing with Pydantic models
- Conversation management

```python
class BaseAgent:
    name: str = "base_agent"
    system_prompt: str = "..."

    async def invoke_tool_loop(self, prompt: str, max_iterations: int) -> str
    async def invoke_with_structured_output(self, prompt: str, schema: Type[BaseModel]) -> BaseModel
```

### Curator Agent

**Purpose:** Recipe selection and dietary compliance

**Responsibilities:**
- Create initial 7-day meal plans from candidate recipes
- Select recipes matching dietary restrictions and preferences
- Swap recipes when allergen/diet violations detected
- Ensure variety (minimum unique dinners, max repetition)
- Balance nutrition through recipe selection and serving sizes

**Tools:**
- `search_recipes` - Search by name, cuisine, ingredient
- `get_recipe_details` - Full recipe with nutrition/cost
- `get_recipes_by_cuisine` - Filter by area
- `get_recipes_by_category` - Filter by category
- `check_recipe_allergens` - Verify allergen safety

**Temperature:** 0.7 (creative for variety)

---

### Nutritionist Agent

**Purpose:** Nutrition optimization and macro balancing

**Responsibilities:**
- Analyze plan's nutritional content vs goals
- Calculate calorie and protein deltas
- Recommend portion adjustments
- Suggest ingredient substitutions (e.g., add protein to soup)
- Create modified recipes with improved nutrition

**Tools:**
- `lookup_nutrition` - Get nutrition data for foods
- `get_recipe_details` - Recipe nutrition breakdown
- `calculate_recipe_nutrition` - Detailed nutrition calculation

**Features:**
- **Ingredient Substitution:** Modifies recipes in-place (add chicken to vegetable soup)
- **Portion Scaling:** Adjusts servings to meet targets
- **Recipe Modification:** Creates variant recipes with improved macros

**Temperature:** 0.3 (deterministic for accuracy)

---

### Budgeter Agent

**Purpose:** Cost optimization within budget constraints

**Responsibilities:**
- Analyze total weekly cost vs budget
- Identify expensive meals and ingredients
- Find cheaper recipe alternatives
- Maximize ingredient overlap
- Optimize cost-per-protein efficiency

**Tools:**
- `get_ingredient_price` - Price estimates
- `get_recipe_details` - Cost breakdown
- `search_recipes` - Find alternatives

**Temperature:** 0.3 (deterministic for accuracy)

---

### Scheduler Agent

**Purpose:** Timeline optimization and variety management

**Responsibilities:**
- Optimize prep timing for cook days
- Manage variety (unique dinners, repetition limits)
- Plan batch cooking opportunities
- Distribute prep time across days
- Assign leftover meals

**Tools:** None (reasoning-based only)

**Features:**
- **Variety Scoring:** Rates plan diversity (1-10)
- **Batch Cooking:** Identifies batch-friendly recipes
- **Leftover Management:** Marks appropriate meals as leftovers

**Temperature:** 0.5 (balanced)

---

## Tools

### Recipe Tools

| Tool | Description | Source |
|------|-------------|--------|
| `search_recipes` | Search by name, cuisine, or ingredient | Local + TheMealDB |
| `get_recipe_details` | Full recipe with nutrition and cost | Local + TheMealDB |
| `get_recipes_by_cuisine` | Filter by area (Italian, Asian, etc.) | TheMealDB |
| `get_recipes_by_category` | Filter by category (Chicken, Vegetarian) | TheMealDB |

### Nutrition Tools

| Tool | Description | Source |
|------|-------------|--------|
| `lookup_nutrition` | Nutrition per 100g with fallback chain | Local → USDA → OFF → LLM |
| `calculate_recipe_nutrition` | Aggregate recipe nutrition | Computed |

### Pricing Tools

| Tool | Description | Source |
|------|-------------|--------|
| `get_ingredient_price` | Price per 100g and total | Local baseline DB |
| `estimate_meal_plan_cost` | Weekly cost estimate | Computed |

### Allergen Tools

| Tool | Description | Source |
|------|-------------|--------|
| `check_allergens` | Ingredient allergen flags | Ingredient mapping |
| `check_recipe_allergens` | Recipe allergen safety check | Computed |

---

## External Services

### TheMealDB API
- **Purpose:** Recipe data (ingredients, instructions, images)
- **URL:** https://www.themealdb.com/api/json/v1/1
- **Auth:** Free (API key = "1" for testing)
- **Rate Limit:** Reasonable use
- **Documentation:** https://www.themealdb.com/api.php

### USDA FoodData Central
- **Purpose:** Authoritative nutrition data
- **URL:** https://api.nal.usda.gov/fdc/v1
- **Auth:** API key required (free signup, DEMO_KEY available)
- **Rate Limit:** 1000 requests/hour with DEMO_KEY
- **Documentation:** https://fdc.nal.usda.gov/api-guide

### Open Food Facts
- **Purpose:** Packaged food nutrition data (fallback)
- **URL:** https://world.openfoodfacts.org
- **Auth:** None required
- **Rate Limit:** Reasonable use
- **Documentation:** https://openfoodfacts.github.io/openfoodfacts-server/api/

### OpenAI API
- **Purpose:** LLM reasoning for agents
- **Models:** GPT-4, GPT-4-turbo, GPT-3.5-turbo
- **Auth:** API key required
- **Pricing:** Per token (see OpenAI pricing)

### Anthropic API
- **Purpose:** Alternative LLM provider
- **Models:** Claude 3 Opus, Sonnet, Haiku
- **Auth:** API key required
- **Pricing:** Per token (see Anthropic pricing)

---

## Data Flow

### Nutrition Lookup Fallback Chain

```
Query: "chicken breast"
         │
         ▼
┌─────────────────────┐
│ 1. Memory Cache     │ ◄─── Fastest (in-process)
└─────────┬───────────┘
          │ miss
          ▼
┌─────────────────────┐
│ 2. Redis Cache      │ ◄─── Fast (persistent)
└─────────┬───────────┘
          │ miss
          ▼
┌─────────────────────┐
│ 3. Local FoodData   │ ◄─── Fast (offline, fuzzy match)
│    JSON Database    │
└─────────┬───────────┘
          │ miss
          ▼
┌─────────────────────┐
│ 4. USDA FDC API     │ ◄─── Authoritative (rate limited)
└─────────┬───────────┘
          │ miss
          ▼
┌─────────────────────┐
│ 5. Open Food Facts  │ ◄─── Packaged foods (online)
└─────────┬───────────┘
          │ miss
          ▼
┌─────────────────────┐
│ 6. LLM Estimation   │ ◄─── Last resort (estimated)
└─────────────────────┘
```

### Violation-Driven Routing

```
Evaluation Results
         │
         ▼
┌─────────────────────────────────────┐
│         Priority Router              │
│                                      │
│  1. Allergen/Diet → Curator Agent   │
│  2. Budget       → Budgeter Agent    │
│  3. Macro/Micro  → Nutritionist      │
│  4. Time/Variety → Scheduler Agent   │
│  5. No violations → Finalize         │
└─────────────────────────────────────┘
```

### Hard vs Soft Violations

| Type | Severity | Agent | Example |
|------|----------|-------|---------|
| `ALLERGEN` | Hard | Curator | "Peanut found in Pad Thai" |
| `DIET` | Hard | Curator | "Chicken in vegetarian diet" |
| `MACRO` | Soft | Nutritionist | "1800 kcal vs 2200 target (-18%)" |
| `BUDGET` | Soft | Budgeter | "$95 vs $80 budget (+$15)" |
| `TIME` | Soft | Scheduler | "60 min cook time (max 30)" |
| `VARIETY` | Soft | Scheduler | "Only 4 unique dinners (min 5)" |

---

## Storage Layer

### PostgreSQL Database

**Purpose:** Plan persistence and history

**Tables:**
- `plans` - Meal plan metadata and JSON data
  - `task_id` - Unique task identifier
  - `plan_id` - Plan identifier
  - `status` - pending, running, completed, failed
  - `profile_id` - User profile reference
  - `week_start` - Plan start date
  - `plan_data` - Full plan JSON
  - `iterations_used` - Repair iterations count
  - `processing_time_ms` - Generation time
  - `created_at`, `updated_at` - Timestamps

**Connection:** Async via `asyncpg` driver

### Redis Cache

**Purpose:** High-performance caching

**Key Prefixes:**
- `nutrition:food:{name}` - Nutrition data cache
- `recipe:{id}` - Recipe data cache
- `plan:{id}` - Plan quick access
- `session:{id}` - Session data

**Features:**
- Connection pooling
- Health check intervals
- Graceful degradation when unavailable

---

## Monitoring & Observability

### Running the Full Stack

```bash
# Start all services with Docker Compose
docker compose -f deployment/compose.yaml up

# Services will be available at:
# - API:           http://localhost:8000
# - Prometheus:    http://localhost:9090
# - Grafana:       http://localhost:3000
# - Elasticsearch: http://localhost:9200
# - Kibana:        http://localhost:5601
# - Jaeger:        http://localhost:16686
```

### Prometheus Metrics

Available at `/metrics` endpoint:

| Metric | Type | Description |
|--------|------|-------------|
| `meal_planner_plan_requests_total` | Counter | Total plan requests by status |
| `meal_planner_plan_generation_duration_seconds` | Histogram | Plan generation time |
| `meal_planner_plan_iterations` | Histogram | Iterations per plan |
| `meal_planner_tool_calls_total` | Counter | Tool invocations by name |
| `meal_planner_llm_calls_total` | Counter | LLM API calls |
| `meal_planner_tokens_total` | Counter | Token usage |
| `meal_planner_cache_operations_total` | Counter | Cache hits/misses |
| `meal_planner_active_plan_requests` | Gauge | Currently active requests |

### Grafana Dashboards

Pre-configured dashboards in `deployment/monitoring/grafana/dashboards/`:
- Plan generation performance
- Agent activity breakdown
- Cache hit rates
- Error rates and latencies

### Structured Logging

JSON logs with correlation IDs:

```json
{
  "timestamp": "2024-01-15T10:30:00Z",
  "level": "INFO",
  "trace_id": "abc123",
  "node": "draft_plan",
  "message": "LLM Curator created plan with 7 days, 28 meals"
}
```

### Jaeger Tracing

Distributed traces for:
- Full request lifecycle
- Agent invocations
- External API calls
- Database operations

---

## Project Structure

```
multi-agent-meal-planner/
├── src/
│   ├── api/                    # REST API Layer
│   │   ├── __init__.py
│   │   ├── models.py           # Pydantic models (UserProfile, MealPlan, etc.)
│   │   └── routers.py          # FastAPI endpoints
│   │
│   ├── orchestration/          # LangGraph Workflow
│   │   ├── __init__.py
│   │   ├── graph.py            # Graph definition, nodes, edges
│   │   ├── state.py            # PlanState schema
│   │   └── router.py           # Violation-driven routing
│   │
│   ├── agents/                 # LLM-Powered Agents
│   │   ├── __init__.py
│   │   ├── base.py             # BaseAgent class
│   │   ├── tools.py            # Tool definitions
│   │   ├── curator/            # Recipe selection agent
│   │   │   ├── curator.py
│   │   │   └── models.py
│   │   ├── nutritionist/       # Nutrition optimization agent
│   │   │   ├── nutritionist.py
│   │   │   └── models.py
│   │   ├── budgeter/           # Cost optimization agent
│   │   │   ├── budgeter.py
│   │   │   └── models.py
│   │   └── scheduler/          # Timeline planning agent
│   │       ├── scheduler.py
│   │       └── models.py
│   │
│   ├── tools/                  # Tool Implementations
│   │   ├── __init__.py
│   │   ├── recipes/            # Recipe data sources
│   │   │   ├── local_store.py  # Local JSON recipes
│   │   │   ├── themealdb.py    # TheMealDB API client
│   │   │   └── modification.py # Recipe modification
│   │   ├── nutrition/          # Nutrition data
│   │   │   ├── local_fooddata.py # Local USDA data
│   │   │   ├── usda_fdc.py     # USDA API client
│   │   │   ├── openfoodfacts.py # OFF API client
│   │   │   └── cache.py        # Nutrition caching
│   │   ├── pricing/            # Pricing data
│   │   │   └── local_prices.py # Baseline prices
│   │   ├── normalization/      # Data normalization
│   │   │   ├── ingredient_map.py # Name → ID mapping
│   │   │   ├── units.py        # Unit conversion
│   │   │   └── density.py      # Density data
│   │   ├── evaluator.py        # Deterministic plan evaluator
│   │   └── output_builder.py   # Shopping list, prep schedule
│   │
│   ├── storage/                # Data Persistence
│   │   ├── __init__.py
│   │   ├── database.py         # PostgreSQL connection
│   │   ├── redis.py            # Redis client
│   │   ├── models.py           # SQLAlchemy models
│   │   └── repository.py       # Data access layer
│   │
│   ├── monitoring/             # Observability
│   │   ├── __init__.py
│   │   ├── logging.py          # Structured logging
│   │   ├── metrics.py          # Prometheus metrics
│   │   └── tracing.py          # Jaeger tracing
│   │
│   ├── utils/                  # Utilities
│   │   └── config.py           # Settings management
│   │
│   └── main.py                 # FastAPI application
│
├── data/                       # Seed Data Files
│   ├── recipes_seed.json       # Curated local recipes
│   ├── prices_baseline.json    # Ingredient prices
│   ├── ingredient_synonyms.json # Name variations
│   ├── densities.json          # Density data
│   └── FoodData_Central_*.json # USDA nutrition data
│
├── tests/                      # Test Suites
│   ├── conftest.py             # Pytest fixtures
│   ├── unit/                   # Unit tests
│   ├── integration/            # Integration tests
│   └── e2e/                    # End-to-end tests
│
├── evals/                      # Evaluation Framework
│   ├── datasets/               # Test profiles
│   └── evaluators/             # Evaluation scripts
│
├── deployment/                 # Deployment Configuration
│   ├── compose.yaml            # Docker Compose
│   ├── docker/                 # Dockerfiles
│   └── monitoring/             # Monitoring configs
│       ├── prometheus.yml
│       ├── grafana/
│       ├── logstash/
│       └── filebeat/
│
├── output/                     # Generated Plans
│
├── pyproject.toml              # Project metadata
├── requirements.txt            # Dependencies
├── .env.example                # Environment template
├── OUTPUT_ANALYSIS.md          # Plan analysis
└── README.md                   # This file
```

---

## Testing

### Running Tests

```bash
# Install test dependencies
pip install -e ".[dev]"

# Run all tests
pytest

# Run with coverage
pytest --cov=src --cov-report=html

# Run specific suites
pytest tests/unit           # Unit tests
pytest tests/integration    # Integration tests
pytest tests/e2e           # End-to-end tests

# Run specific test file
pytest tests/unit/test_models.py -v
```

### Test Configuration

- All LLM calls use `temperature=0` for deterministic results
- External APIs are mocked
- Database operations are mocked in integration tests

### Test Structure

| Suite | Purpose | Mocking |
|-------|---------|---------|
| Unit | Individual components | Full mocking |
| Integration | Component interactions | Partial mocking |
| E2E | Full workflows | External APIs mocked |

---

## Deployment

### Docker Compose (Recommended)

```bash
# Start all services
docker compose -f deployment/compose.yaml up -d

# View logs
docker compose -f deployment/compose.yaml logs -f api

# Stop all services
docker compose -f deployment/compose.yaml down
```

### Manual Deployment

```bash
# Start PostgreSQL and Redis first
# Then run the API
uvicorn src.main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Production Considerations

1. **Use environment variables** for all secrets
2. **Enable HTTPS** with a reverse proxy (nginx, traefik)
3. **Set appropriate rate limits** to control costs
4. **Monitor LLM token usage** and costs
5. **Configure log rotation** for ELK stack
6. **Set up alerting** for error rates and latencies

---

## Troubleshooting

### Common Issues

#### "No LLM API key provided"
```
ValueError: At least one LLM API key is required.
```
**Solution:** Set either `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in your `.env` file.

#### "Redis not available"
```
WARNING: Redis not available. Cache disabled.
```
**Solution:** This is non-fatal. Either start Redis or ignore (caching disabled).

#### "Database connection failed"
```
Connection refused to PostgreSQL
```
**Solution:** Start PostgreSQL or let the app use in-memory storage.

#### "USDA API rate limited"
```
WARNING: USDA API error: 429 Too Many Requests
```
**Solution:** Get a free API key from https://fdc.nal.usda.gov/api-key-signup.html

#### "Plan generation timeout"
```
Request timeout after 60 seconds
```
**Solution:** Use async endpoint (`POST /v1/plan`) instead of sync for complex plans.

#### "Nutrition data not found"
```
No nutrition data found for 'exotic ingredient'
```
**Solution:** System will use LLM estimation as fallback. Check logs for confidence level.

### Debug Mode

Enable verbose logging:
```bash
LOG_LEVEL=DEBUG uvicorn src.main:app --reload
```

### Health Checks

```bash
# API health
curl http://localhost:8000/health

# Redis connectivity
redis-cli ping

# PostgreSQL connectivity
psql -h localhost -U mealplanner -c "SELECT 1"
```

---

## License

MIT License - see LICENSE file for details.

---

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Make your changes
4. Run tests (`pytest`)
5. Commit your changes (`git commit -m 'Add amazing feature'`)
6. Push to the branch (`git push origin feature/amazing-feature`)
7. Open a Pull Request

---

## Acknowledgments

- **LangGraph** - Agent orchestration framework
- **LangChain** - LLM tooling
- **TheMealDB** - Free recipe API
- **USDA FoodData Central** - Nutrition database
- **Open Food Facts** - Open food database
