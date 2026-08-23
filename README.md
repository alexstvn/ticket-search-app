# Ticket Resolution Search

A local web app that lets someone describe a ticket issue in plain English and get back the most similar previously-resolved tickets — or jump straight to a ticket by typing its number. Everything runs on your own machine; no data is sent anywhere unless you choose to enable an AI search mode.

---

## How it works

| Search mode | What it does | Needs AI? |
|---|---|---|
| **Standard** | Pure semantic similarity — finds tickets that *mean* the same thing even if the words differ | No |
| **Smart Search** | Combines keyword matching (BM25) with semantic similarity for better precision | No |
| **Azure AI** | Rewrites your query via Azure OpenAI before searching, improving results for vague queries | Yes — Azure credentials |
| **Ollama AI** | Same as Azure AI but uses a locally-installed model instead | Yes — Ollama installed |

Standard and Smart Search work fully offline after the one-time index build. AI modes are optional extras.

---

## Prerequisites

Before you begin, make sure the following are installed on your Windows machine.

- **Python 3.10 or newer** — download from [python.org](https://www.python.org/downloads/). During installation, tick **"Add Python to PATH"**.

To check Python version, run in terminal:

```
python --version
```

---

## Setup

### 1. Extract the zip and open a terminal

Right-click the zip file → **Extract All**. Navigate into the extracted folder:

```
cd ticket_search_app
```

All commands below assume you are in the `ticket_search_app` folder unless stated otherwise.

---

### 2. Create a virtual environment

A virtual environment keeps the project's dependencies isolated from the rest of your machine.

```
cd backend
python -m venv venv
```

Activate it (you must do this every time you open a new terminal window):

```
venv\Scripts\activate
```

You will see `(venv)` appear at the start of your prompt when it is active.

> **Note:** If PowerShell blocks the activation with a script execution policy error, run this once and then try again:
> ```
> Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
> ```

---

### 3. Install dependencies

With the virtual environment active:

```
pip install -r requirements.txt
```

This installs FastAPI, FAISS, sentence-transformers, and all other required packages. It may take a few minutes on first run.

---

### 4. Add your ticket data

Replace the sample file with your real export:

1. Copy your Excel file into `backend\data\`
2. Rename it to `tickets.xlsx` (or keep your filename and update `config.py` → `RAW_EXCEL_PATH`)

The file must have these column headers (exact spelling, including spaces):

| Column | Description |
|---|---|
| `Number` | Ticket number, e.g. INC0012345 |
| `Reference` | Alternate reference ID |
| `Priority` | e.g. 1 - Critical, 2 - High |
| `Created` | Date the ticket was opened |
| `Updated` | Date last modified |
| `Resolved` | Date resolved |
| `Response Date` | SLA response date |
| `State` | e.g. Resolved, Closed |
| `Assignment group` | Team assigned to the ticket |
| `Assigned` | Person assigned |
| `Short description` | One-line summary |
| `Description` | Full problem description |
| `Close notes` | Resolution summary |
| `Comments and Work notes` | Chronological notes thread |

If your column names differ, edit the `COL_*` values near the top of `backend\config.py` to match.

A **300-row synthetic sample** is already in place so you can test the whole app before loading real data.

---

### 5. Build the search index

This reads your Excel file and builds the FAISS vector index used for semantic search. Run it once now, and again any time you replace the data file.

```
python build_index.py
```

- The first run downloads the embedding model (~90 MB) — an internet connection is needed for this step only.
- For 200,000 rows, expect roughly **10–25 minutes** on a typical laptop CPU. A progress bar is shown.
- Output files are written to `backend\data\index\` and do not need to be touched directly.

---

### 6. Start the app

```
uvicorn main:app --reload
```

Open **http://localhost:8000** in your browser. The server hosts both the API and the web UI, so no separate frontend step is needed.

To stop the server, press `Ctrl + C` in the terminal.

> **Next time you use it**, open a terminal, navigate to `ticket_search_app\backend`, activate the virtual environment (`venv\Scripts\activate`), and run `uvicorn main:app --reload`.

---

## Optional: Enable AI search modes

Both AI modes are entirely optional. Standard and Smart Search work without them.

### Azure OpenAI

Azure AI mode rewrites your search query using GPT before searching, which helps when your query is vague or uses different terminology from the tickets.

**What you need:**
- An Azure subscription with an Azure OpenAI resource created
- A model deployment (e.g. `gpt-4o`) inside that resource

**Step 1 — Find your credentials in the Azure Portal**

1. Go to [portal.azure.com](https://portal.azure.com)
2. Open your **Azure OpenAI** resource
3. Go to **Keys and Endpoint** (in the left sidebar under *Resource Management*)
4. Copy **Endpoint** and **Key 1**
5. Go to **Azure OpenAI Studio** → **Deployments** and copy your deployment name

**Step 2 — Create a `.env` file**

In the `backend\` folder, create a file named `.env` (no other extension) with the following content, replacing the placeholder values:

```
AZURE_OPENAI_ENDPOINT=https://your-resource-name.openai.azure.com/
AZURE_OPENAI_API_KEY=your-key-here
AZURE_OPENAI_DEPLOYMENT=gpt-4o
AZURE_OPENAI_API_VERSION=2024-02-01
```

> **Security:** Do not share the `.env` file or commit it to version control. It contains your API key.

**Step 3 — Install the dotenv loader**

```
pip install python-dotenv
```

Then add these two lines to the very top of `backend\main.py` (before any other imports):

```python
from dotenv import load_dotenv
load_dotenv()
```

**Step 4 — Restart the server**

Stop uvicorn (`Ctrl + C`) and start it again:

```
uvicorn main:app --reload
```

In the app, select **Azure AI** from the search mode dropdown. If configured correctly the mode indicator will show a green dot and the model name.

---

### Ollama (local AI, no internet required after setup)

Ollama runs an AI model entirely on your own computer. No data ever leaves your machine, and no API key is needed.

**Step 1 — Install Ollama**

Download and run the Windows installer from [ollama.com](https://ollama.com). Ollama installs as a background service that starts automatically with Windows.

**Step 2 — Pull a model**

Open **Command Prompt** or **PowerShell** and run:

```
ollama pull llama3.2
```

This downloads the model (~2 GB). You only need to do this once. To see all available models, visit [ollama.com/library](https://ollama.com/library).

If you prefer a different model, pull that instead and update `OLLAMA_MODEL` in `backend\config.py`:

```python
OLLAMA_MODEL = "mistral"   # or whatever you pulled
```

**Step 3 — Verify Ollama is running**

Open a browser and go to `http://localhost:11434`. If you see a response, Ollama is running. If not, open the **Ollama** app from the Start menu to start it.

**Step 4 — Restart the server**

Stop uvicorn (`Ctrl + C`) and start it again:

```
uvicorn main:app --reload
```

In the app, select **Ollama AI** from the search mode dropdown. A green dot confirms the model is ready.

> **Performance note:** Ollama runs on CPU if you do not have a supported GPU. Query rewriting may take 5–15 seconds on CPU-only machines. The `llama3.2` model is well-suited for CPU use; larger models (e.g. `llama3.1:70b`) require more RAM and will be slower.

---

## Refreshing the data

When you receive a new ticket export:

1. Replace `backend\data\tickets.xlsx` with the new file
2. Activate the virtual environment and run `python build_index.py` again
3. Restart the uvicorn server

---

## Customising the Auto-Assign logic

The **Auto-Assign** button suggests who should handle a new ticket by looking at who resolved the most similar past tickets.

### Current behaviour — Assigned column

The app reads the **Assigned** column from the ticket data and treats whoever is listed there as the resolver for each past ticket.

This is a single line in `auto_assign()` in `backend\main.py`:

```python
resolver = safe_get(row, config.COL_ASSIGNED) or None
```

To change *who* is considered for autoassigned, edit that line in `auto_assign()` in `backend\main.py`.
After editing, restart the server — no index rebuild is required.

**__How the ranking works after the resolver is identified__**

Once a resolver is identified for each matched ticket, `auto_assign()` sums up the **match percentage** of every ticket that person resolved. The top three scorers (provided the second and third place scores are at least 15% of the winner's score) are returned as suggestions. To change the number of suggestions or the cut-off threshold, edit the constants in the `auto_assign()` function in `backend\main.py`.

---

## Tuning

All tunable settings are in `backend\config.py`:

| Setting | What it controls |
|---|---|
| `EMBED_MODEL_NAME` | Embedding model. Default is fast and small. Try `BAAI/bge-small-en-v1.5` for better quality at the cost of a longer index build. Re-run `build_index.py` after changing. |
| `TICKET_PREFIXES` | Patterns that trigger direct ticket lookup (e.g. `INC`, `RITM`, `CHG`). Add any your organisation uses. |
| `SEARCH_TEXT_COLUMNS` | Which columns the semantic model reads to judge similarity. |
| `RESOLUTION_COLUMNS` | Which columns appear in the "Resolution" section of the detail panel. |
| `HYBRID_SEMANTIC_WEIGHT` / `HYBRID_BM25_WEIGHT` | Balance between keyword and semantic scoring in Smart Search mode. Must sum to 1.0. |

---

## Project layout

```
ticket_search_app/
├── backend/
│   ├── main.py              # FastAPI server (API + serves the frontend)
│   ├── build_index.py       # Run once to build the search index from your Excel file
│   ├── config.py            # All settings — column names, model choice, paths
│   ├── keyword_search.py    # BM25 index used by Smart Search mode
│   ├── llm_service.py       # Azure OpenAI and Ollama clients
│   ├── feedback_store.py    # Stores helpful/not-relevant feedback to improve ranking
│   ├── requirements.txt
│   └── data/
│       ├── tickets.xlsx     # Your source data (replace the sample with your file)
│       └── index/           # Generated FAISS index and metadata (do not edit)
└── frontend/
    ├── index.html
    ├── style.css
    └── app.js
```

---

## Troubleshooting

**`venv\Scripts\activate` is not recognised**
You are likely in the wrong folder. Make sure you `cd backend` before activating.

**`pip install` fails with a compiler error**
Install the [Visual Studio C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) and rerun.

**`build_index.py` reports missing columns**
Your Excel headers do not exactly match the expected names. Edit the `COL_*` values in `config.py` to match your file's actual headers.

**The app opens but search returns no results**
- Check that `build_index.py` completed without errors.
- Lower the **Min. match** slider — the default is 40%; try 10–20% to see if anything comes back.
- Try a very short, simple query like a word you know is in the tickets.

**Azure AI mode shows an orange dot**
Your credentials are not reaching Azure. Double-check the endpoint URL (must include `https://` and end with `/`), the API key, and the deployment name in your `.env` file.

**Ollama AI mode shows an orange dot**
Ollama is not running or the model has not been pulled. Open the Ollama app from the Start menu, then run `ollama pull llama3.2` in a terminal if you have not already done so.
