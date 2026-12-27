# Bharat Data Agent

Ask questions about Indian government open data from [data.gov.in](https://www.data.gov.in) and get answers with sources. The model, the search and the data all run on your own computer.

It is a retrieval (RAG) app with an agent on top. The agent can search the datasets, run SQL on them, work with files, run commands with your approval, and hand jobs to sub-agents.

![Two sub-agents answering a question, with sources](docs/screenshot.png)

- [Launch the app](#launch-the-app)
- [Use it](#use-it)
- [Put it online](#put-it-online)
- [How it works](#how-it-works)
- [Strengths](#strengths)
- [Limitations](#limitations)
- [Scope for improvement](#scope-for-improvement)
- [Data and licences](#data-and-licences)

## Launch the app

### What you need

| | |
|---|---|
| Python | 3.9 or newer. Nothing to `pip install` |
| Memory | 8 GB is a tight fit for the default model. 16 GB is comfortable |
| Disk | About 4 GB free |
| System | Developed on Linux x64. It has also answered a test question correctly on an Intel Mac (macOS 15). The launcher supports Windows and Apple silicon Macs too, but the app has not been tested on them |
| Internet | For the first start, for adding datasets, and for web pages you let the agent open |

### Start it

1. Check your Python version with `python3 --version` (Windows: `py --version`). If it is missing or older than 3.9, install it from [python.org](https://www.python.org/downloads/).
2. Get the code: clone this repository with `git clone`, or choose **Code > Download ZIP** on GitHub and unzip it.
3. Open a terminal in the folder that contains `start.py`.
4. Run:

   | System | Command |
   |---|---|
   | macOS, Linux | `python3 start.py` |
   | Windows | `py start.py` |

5. Wait for `Ready: http://127.0.0.1:8760` in the terminal. Your browser opens the page by itself and shows the progress.
6. Ask a question, such as `Which state had the most jail inmates in 2017?` The answer should be Uttar Pradesh, with 96,383.

The first start downloads [llama.cpp](https://github.com/ggml-org/llama.cpp), which runs the models, and two model files: about 2.6 GB in all. If the download stops, run the command again and it resumes. Later starts skip this.

To stop the app, press `Ctrl+C` in the terminal.

### Options

| Option | What it does |
|---|---|
| `--model 14b` | Larger model, about 9 GB. Needs 16 GB of memory or more. Not tested yet |
| `--model 0.6b` | Small and fast, but got 0 of 3 test questions right. Only useful to try the interface |
| `--ingest ID ID ...` | Load these data.gov.in resources at start (needs an API key) |
| `--max-rows 5000` | Rows to load per dataset with `--ingest`. The default is 1,000 |
| `--no-browser` | Don't open the browser |

| Environment variable | What it does |
|---|---|
| `BHARAT_PORT` | Use another port. The app also uses the next two |
| `BHARAT_WORKSPACE` | The folder the agent may read and change. The default is `workspace/` |
| `BHARAT_CTX` | Context size in tokens. The default is 16384, or 8192 on macOS and Linux computers with less than about 10 GB of memory |
| `DATA_GOV_IN_API_KEY` | Your data.gov.in key, instead of saving it in the app |
| `LLAMA_SERVER` | Path to your own `llama-server` |

### If something goes wrong

| Problem | What to do |
|---|---|
| Certificate error on the first download (macOS) | Run `Install Certificates.command` from the Python folder in Applications, then start again |
| `Port ... is in use` | The app is already running, or set `BHARAT_PORT=8800` |
| `The chat model stopped while loading` | Usually too little memory. Close other apps. The details are in `runtime/chat.log` |
| Very slow answers | See [Limitations](#limitations). Close other apps, or use a computer with more cores. On Windows and Linux the app downloads the processor-only build of llama.cpp. To use a graphics card, install a `llama-server` built for it and set `LLAMA_SERVER` to its path |

## Use it

Try:

- `Which state had the most jail inmates in 2017?`
- `What was the average MGNREGA wage in each year?`
- `Use two explore sub-agents in parallel: one finds the state with the most household toilets (IHHLs) built, the other finds the average MGNREGA wage in each year.`
- `Save that answer to report.md`

**Permission modes.** *Ask before changes* asks before every command, web page and file change. *Accept edits* stops asking for file changes only. *Plan only* reads and plans, and changes nothing.

**Instant answers.** Rankings, totals, look-ups and comparisons that fit one table are read straight from it, without the model, and say so. Start a question with `/model` to ask the model instead.

**Analytical questions.** These are also worked out from the tables without the model:

- growth and trends: `How did the MGNREGA wage grow?`
- shares and gaps: `What share of toilets were built in Bihar?`
- above or below a number or the average: `Which states had more than 10000 jail inmates?`
- second or third place, and a state's position: `Where does Kerala rank in jail inmates?`
- two-part questions: `Which state had the most jail inmates in 2017 and what was the occupancy rate there?`
- links between two datasets: `Is there a relationship between toilets built and jail inmates?`

For "why" and "explain" questions, the closest figures appear at once. The model then writes up to two sentences about them, and any part with a figure that the data doesn't support is left out.

Times on an Intel MacBook Air (2-core i3, 8 GB of memory), one run each. "Before" is the same question answered by the model and its tools:

| Question | Before | Now |
|---|---|---|
| How did the MGNREGA wage grow from 2014-15 to 2018-19? | 6 min 47 s | 0.2 s |
| The same question, sent to the full model with `/model` | 6 min 47 s | 1 min 31 s |
| What share of jail inmates are in Uttar Pradesh? | 4 min 36 s, and wrong | 0.1 s, and right |
| Why does Uttar Pradesh have so many jail inmates? | 7 min 36 s | Figures in 0.1 s, explanation done in 35 s |

**Graphs.** Ask for a plot, graph or chart, and the app draws it in the chat straight from the table, without the model:

- `plot the temperature by year`
- `bar chart of toilets built by state`
- `plot murder convicts in Bihar and Kerala`
- `plot this data on graph`, after an answer that used a dataset

Hover over the graph to see each value, or open *Show the figures* for the table. Under the graph, the app says what it left out. If it can't tell which figures you mean, it says so and gives examples.

![A line graph of India's mean temperature](docs/graph.png)

**What is covered.** `what data do you have`, `is there district-wise data on toilets` and `can you run scripts` are answered at once. If you ask which city or state leads and the data has no cities or states, the app says so.

**Failed questions.** When the app can't answer, is slow, or you press **Not helpful**, it saves the question in `data/misses.db` on your computer so that it can be fixed. Emails, long numbers and keys are removed first. The app itself sends this file nowhere. Set `BHARAT_RECORD=0` to turn it off. The **Failed** tab in the app lists these questions by day. [How questions become fixes](loop/README.md). [Daily summaries](daily-summary).

**Updates.** `python3 update.py` tests the newest version on your computer and installs it only if the tests pass. `python3 update.py --undo` goes back. It is for folders that are not a git clone. With `"auto_update": true` in `config/settings.json`, the running app does this by itself, which is off by default.

**Commands.** Type `/` to see them: `/compact` shortens a long chat, `/init` describes your workspace in `MEMORY.md`, `/undo` takes back the last turn's file edits, and `/top <topic>` ranks something. Add your own in `config/commands/*.md`.

**Add a dataset.** Register for free on data.gov.in and copy your API key from My Account. Paste it in the Datasets tab, then add a resource ID such as `9ef84268-d588-465a-a308-a864a43d0070`. The tab loads up to 1,000 rows; use `--ingest` with `--max-rows` for more. The key is kept in `config/secrets.json`, which git ignores.

Added datasets are stored in `data/rag.db`, which is part of this repository, so git will show that file as changed.

**Skills, hooks and MCP.** Put skills in `config/skills/<name>/SKILL.md`. Hooks and MCP servers (stdio) go in `config/settings.json`:

```json
{
  "hooks": {"PreToolUse": [{"matcher": "bash", "command": "python check.py"}]},
  "mcpServers": {"name": {"command": "npx", "args": ["-y", "some-mcp-server"]}}
}
```

Hooks and MCP servers run in the workspace folder, so use full paths for scripts kept elsewhere. Git tracks `config/settings.json`, so don't put passwords or tokens in it.

## Put it online

`python -m app.public` runs a website for anyone, on the port in `PORT` (8080 by default). It is a separate, smaller server, not the local app with a wider address:

- It answers data questions and draws graphs from the tables. It has no model, so it says so when a question doesn't fit a table.
- It never loads the agent or its tools, so visitors can't reach files, commands, settings or the model.
- Chats stay in each visitor's browser. The server doesn't store them, and visitors can't see each other's.
- Each visitor can ask 30 questions a minute.
- Visitors can search all of data.gov.in in the **Datasets** tab and load a dataset with their own free key. The browser keeps the key and sends it only to data.gov.in. It passes the rows, up to 1,000, to the site, which holds them in memory for that visitor only.
- If `data/library.db` exists, the site also answers from it. It holds 19,803 small tables that cover the whole country, downloaded on 27 December 2026. The 13 main datasets are tried first.

To fill the library, add your data.gov.in key as the repository secret `DATA_GOV_IN_API_KEY` and run the **Download datasets** workflow under *Actions*. It puts the file on the branch `library-data`, ready to be checked and merged. On your own computer, use `scripts/build_library.py`.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/raiaman42/bharat-data-agent)

`render.yaml` sets it up on Render's free plan. The build runs the tests, so a commit that fails them doesn't replace the live site. A free site sleeps after 15 minutes without visitors, and the next visit takes about a minute to wake it. To prevent that, the site sends itself a request every 10 minutes from 5 AM to 1 AM in India, and `.github/workflows/wake.yml` wakes it in the morning. It may sleep at night, because Render gives 750 free hours a month and stops the site when they are used up.

The free disk is wiped on each restart. To keep the questions the site could not answer, create a private GitHub repository, set `BHARAT_QUESTIONS_REPO` to its `owner/name` and `BHARAT_QUESTIONS_TOKEN` to a GitHub token with *Contents: read and write* on that repository only. The site refuses to copy them to a public one.

## How it works

```
Browser ── app/server.py ── app/agent.py ──┬── search_data   vector + keyword search ┐
 (127.0.0.1)                (agent loop)   ├── query_data    read-only SQL           ├─ data/rag.db
                                           ├── files, bash, web_fetch, MCP           ┘  (SQLite)
                                           └── task ── sub-agents, in parallel
                              │
                      llama.cpp servers: Qwen3-4B (answers), all-MiniLM-L6-v2 (search)
```

Each question first goes to `app/quick.py`, then to `app/analyse.py`. If every meaningful word fits one table (its title, columns, values or years), the app answers from that table at once. If a word is left over, or two tables fit equally well, the model and its tools take the question.

| Job | Model | Why this one |
|---|---|---|
| Search | [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) | The most downloaded model on Hugging Face (135M in the last month, checked 27 December 2026) |
| Answers | [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) | One of the most downloaded models that can chat and use tools (7.6M in the last month, checked 27 December 2026), and small enough for a laptop. Qwen3-14B (10.9M) needs more memory, Qwen3-0.6B (9.6M) was not accurate enough, and DeepSeek-V3.2 (13.4M) is far too large. GPT-2 (26.5M) only continues text |

The app downloads GGUF versions of them by [second-state](https://huggingface.co/second-state/All-MiniLM-L6-v2-Embedding-GGUF) and [unsloth](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF), and verifies their checksums. The optional 14B and 0.6B models are not checksum-verified.

| File | What it does |
|---|---|
| `start.py` | Downloads what is missing and starts everything |
| `app/agent.py` | Agent loop, permissions, sub-agents, answer checks, chats |
| `app/quick.py` | Instant answers, read from the tables without the model |
| `app/analyse.py` | Trends, shares, gaps, positions and links, worked out from the tables |
| `app/plot.py` | Graphs, drawn from the tables |
| `app/about.py` | What the data covers and what the app can do |
| `app/misses.py` | The private list of failed questions |
| `update.py`, `loop/` | Updates, and the check that each batch of fixes must pass |
| `app/tools.py` | The tools and their limits |
| `app/store.py` | Dataset tables, search index and read-only SQL |
| `app/ingest.py` | data.gov.in downloads |
| `app/server.py`, `app/static/index.html` | Local web server and interface |
| `app/llm.py`, `app/mcp.py` | Clients for the models and for MCP servers |

Run the tests with `python3 -m unittest discover tests`. They need no model and take a few seconds. They have been run on Linux and macOS. The tests replace the model with fixed replies, so they check the app and not the quality of the answers.

## Strengths

- **Private.** The models run on your computer, so your questions and files are not sent to an AI service. After the first start it works offline. Only web pages, commands and MCP servers that you allow can go online.
- **Free to run.** There are no model API fees.
- **Simple to install.** One command, and only the Python standard library.
- **Instant answers to common questions.** Rankings, totals, look-ups and comparisons that fit one table take under a second: test questions took 0.2 to 0.6 seconds each on a 2-core Intel MacBook Air with 8 GB of memory, and all were right. They work while the model is still warming up, and no model is involved that could invent a figure.
- **Answers from the whole table.** Rankings and totals come from SQL, not from the few rows a search returns.
- **Checks on the model.** Figures that appear in no tool result are sent back to the model once, and marked if they remain. A correct difference or percentage passes when both of its source figures are in the same line. Published "Total" rows are kept out of rankings.
- **Sources.** Answers cite datasets, and the panel links to the dataset's page on data.gov.in where one was found (7 of the 13 datasets; the others link to the home page).
- **You stay in control.** Commands, web pages and file changes wait for your approval. File tools can't leave the workspace, SQL is read-only, and other websites can't use the local server.
- **Extensible.** Datasets, commands, skills, hooks and MCP servers can be added without changing the code.

## Limitations

- **Instant answers are narrow.** They work in English, on one table at a time, and depend on matching words. The included tests cover 25 questions with known answers and 26 that must go to the model. They were written along with the feature, so they are not an independent accuracy score. An instant answer can still read a question differently from how you meant it, so check the column and source it names.
- **Analytical answers have limits.** They too need every word to fit a table. Links compare the order of the states (rank correlation) and do not show that one thing causes another. The data cannot say why something happened. Their tests were also written along with the feature.
- **Graphs are simple.** There are line and bar graphs only, so a pie chart request gets bars. A graph has up to 4 lines, and the top 15 bars unless you give a number, up to 40. It shows the plain figures, not shares or growth worked out from them. There is no image download.
- **The model can be wrong.** A 4B model makes mistakes. In early tests it named the wrong state in rankings and invented wage figures. The checks fixed the cases we tested, but only a handful of questions have been tried with the real model, so there is no accuracy score yet. They can't catch a real figure used for the wrong thing. Compare important figures with the source.
- **Other open-ended questions are slow without a graphics chip.** These go to the model and its tools. On a 4-core server without one, answers took 1 to 4 minutes, and work with sub-agents took the longest. A small laptop is slower: on an Intel MacBook Air (2-core i3, 8 GB of memory), the model took 4 min 2 s and 8 min 47 s for the same ranking question, and 11 min 48 s while another chat was running. There the model also needs 3 to 3.5 minutes to warm up after each start; instant answers work meanwhile. On Intel Macs the app uses only the processor, because their graphics chips can garble the text.
- **Little data so far.** It has 13 datasets with 1,608 rows, fetched on 27 December 2026. Most cover years between 2014 and 2022, and the temperature series ends in 2012. Air quality has 300 of 3,892 rows. Mandi prices are one day's snapshot. Nothing updates by itself. An answer such as "the hottest year" holds only for the years its table covers. Instant answers state those years or that date, or the date of the last update when the dataset gives no period.
- **English only, in practice.** The search model is trained mainly on English, so expect weaker results in Hindi and other Indian languages. They have not been tested.
- **Some features are lightly tested.** Search, SQL, citations, parallel sub-agents, approvals and saving a file were tried with the real model. Undo, plan mode, `/compact`, hooks and MCP have only been tested with scripted replies. Adding a dataset from the interface and the 14B model have not been tested.
- **Approved commands have your full rights.** `bash` is not sandboxed and is not limited to the workspace. Read each command before you allow it. A web page can contain text that tries to mislead the model, so take extra care after it opens one.
- **llama.cpp is not checksum-verified.** It comes from its official GitHub release over HTTPS, but unlike the models, the file is not checked.
- **One user, one computer.** `start.py` has no login and must not be exposed to a network. For visitors, use the separate [public website](#put-it-online).
- **Not all of Claude Code.** It has no editor or GitHub integration, plugins, image input or background tasks.

## Scope for improvement

Most useful first:

1. **Measure accuracy.** Have someone else write about 100 questions with known answers, and score instant answers, the model and every change against them.
2. **More and fresher data.** Refresh datasets on a schedule, load complete tables, and search the data.gov.in catalogue from inside the app.
3. **Better models.** Offer a mid-size choice for small laptops. In a quick test, Qwen3-1.7B got 2 of 3 questions right.
4. **Indian languages.** Use a multilingual search model such as `BAAI/bge-m3`, and test Hindi questions.
5. **Speed.** Shorten prompts, reuse more of the prompt cache between sub-agents, and test graphics acceleration.
6. **Safer commands.** Run `bash` in a container or sandbox.
7. **More graphs and exports.** Plot shares, growth and two datasets together, and save graphs as images and results as CSV or Excel.
8. **Join datasets.** Match state and district names across tables, so questions can combine them.
9. **Automatic tests.** Run the test suite, now run on macOS and Linux for every change, on Windows too, and verify the downloads of llama.cpp and the optional models.
10. **An installer.** Package it so people can start it without Python or a terminal.

## Data and licences

**Data.** The datasets come from data.gov.in and were published by the ministries and departments named in the app, under the [Government Open Data License - India](https://data.gov.in/government-open-data-license-india). This project is not endorsed by the Government of India.

**Models.** Qwen3-4B-Instruct-2507 and all-MiniLM-L6-v2 are under Apache 2.0. They are downloaded, not included here. llama.cpp is under the MIT licence.

**Code.** [MIT](LICENSE). The licence covers the code, not the datasets in `data/rag.db`, which keep the government licence above.
