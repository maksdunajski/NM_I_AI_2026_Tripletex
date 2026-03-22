# Tripletex AI Agent

An AI-powered accounting automation agent that bridges natural language task descriptions with the [Tripletex](https://www.tripletex.no/) ERP system via its REST API. Uses Google Gemini as the reasoning engine to solve complex accounting workflows.

## How It Works

1. A client sends a task description (in natural language) along with Tripletex credentials to the `/solve` endpoint.
2. The agent feeds the task—along with any attached files and a detailed accounting system prompt—to Google Gemini 2.5 Pro.
3. Gemini reasons about the task and issues function calls (GET/POST/PUT/DELETE) against the Tripletex API.
4. The agent executes those calls, returns results to Gemini, and repeats until the task is complete (up to 55 iterations / 265 seconds).

The agent optimizes for API cost efficiency: GET requests are free, while POST/PUT/DELETE operations and 4xx errors cost points.

## Project Structure

```
├── main.py           # FastAPI web server with /solve endpoint
├── agent.py          # Core AI agent logic and Tripletex API integration
├── openapi.json      # Tripletex OpenAPI 3.0.1 specification
├── requirements.txt  # Python dependencies
├── Dockerfile        # Container configuration
└── LICENSE           # MIT License
```

## Requirements

- Python 3.12+
- A Google Gemini API key
- Tripletex API credentials (base URL and session token)

## Setup

```bash
pip install -r requirements.txt
```

Set the required environment variable:

```bash
export GEMINI_API_KEY="your-gemini-api-key"
```

Optionally configure:

- `GEMINI_MODEL` — model to use (default: `gemini-2.5-pro`)
- `PORT` — server port (default: `8080`)

## Usage

Start the server:

```bash
python main.py
```

Send a task:

```bash
curl -X POST http://localhost:8080/solve \
  -H "Content-Type: application/json" \
  -d '{
    "task_description": "Create a new customer named Acme Corp",
    "tripletex_base_url": "https://your-instance.tripletex.dev/v2",
    "session_token": "your-session-token"
  }'
```

## Docker

```bash
docker build -t tripletex-agent .
docker run -p 8080:8080 -e GEMINI_API_KEY="your-key" tripletex-agent
```

## API Endpoints

| Method | Path      | Description                  |
|--------|-----------|------------------------------|
| GET    | `/`       | Service status               |
| GET    | `/health` | Health check                 |
| POST   | `/solve`  | Submit an accounting task    |

## License

MIT — see [LICENSE](LICENSE) for details.
