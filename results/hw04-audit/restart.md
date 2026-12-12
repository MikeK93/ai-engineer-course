# P7.9 job restart

Live run on 2026-12-11. `REDIS_URL` is unset in `.env`. The API and the worker used the code default `redis://127.0.0.1:6379/0`. That Redis answered `PING` before the run. No password is in that URL.

`python main.py api` does not run the agent. With the process environ it enqueues on arq (`ArqJobQueue`). A job stays `pending` until `python main.py job-worker` takes it. This run started that worker so the job could leave `pending`, then killed only the API.

## Processes

| Role | PID | When (UTC) |
| --- | --- | --- |
| job-worker (Start-Process) | 28636 | started 18:08:41, ready after MCP warm-up (82.5s) |
| API, first (Start-Process) | 99056 | started 18:11:22 |
| API listener (child of 99056) | 98832 | bound 127.0.0.1:8000 |
| API killed | 99056 and children 98832, 46512 | 18:13:31 |
| API, second (Start-Process) | 17712 | health ok, clock 18:16:52 |
| API listener (child of 17712) | 97008 | same restart |
| API and worker stopped | 17712 tree, 28636 tree | 18:16:53–18:17:00 |

Port 8000 was down after the first kill and again after the final kill. No `main.py` or corpus MCP process was left.

## Jobs

- Old id: `0e54e7c6cfa14f919b943f0b354a7556`
- New id: `e33d142b7b984733b52c77ac7e0835ec`

| When (UTC) | Where | id | status | processed | total |
| --- | --- | --- | --- | --- | --- |
| 18:13:29 | POST create | old | (202, id only) | | |
| 18:13:30 | GET | old | pending | 0 | 2 |
| 18:13:30 | GET, then kill API | old | running | 0 | 2 |
| 18:13:54 | Redis, API down | old | running | 1 | 2 |
| 18:13:57 | Redis, API down | old | running | 1 | 2 |
| 18:14:00 | Redis, API down | old | done | 2 | 2 |
| 18:16:53 | GET after API restart | old | done | 2 | 2 |
| 18:16:53 | POST same body | new | (202, id only) | | |
| 18:16:53 | GET once | new | pending | 0 | 2 |
| 18:16:53 | GET old again | old | done | 2 | 2 |

The first question on the old job stopped at `max_steps`. The second answered. Both updates happened while nothing was listening on port 8000. The worker (28636) was still alive.

## Traces

Auth on every call was `Authorization: Bearer <redacted>`. Body is JSON.

### 1. Create

```http
POST /jobs/listing-batch
```

```json
{"questions":["What is the asking price per residential unit at 1028 Johnson Street in Kingston? Divide the asking price by the number of residential units.","What is the offering price per unit at Lund Pointe Apartments in Port Orchard? Divide the offering price by the unit count."]}
```

`202` at 18:13:29Z

```json
{"job_id":"0e54e7c6cfa14f919b943f0b354a7556"}
```

```bash
curl.exe -sS -X POST http://127.0.0.1:8000/jobs/listing-batch -H "Authorization: Bearer <redacted>" -H "Content-Type: application/json" -d "{\"questions\":[\"What is the asking price per residential unit at 1028 Johnson Street in Kingston? Divide the asking price by the number of residential units.\",\"What is the offering price per unit at Lund Pointe Apartments in Port Orchard? Divide the offering price by the unit count.\"]}"
```

### 2. GET while the API was still up

First poll, `200` at 18:13:30Z, still `pending`:

```json
{"id":"0e54e7c6cfa14f919b943f0b354a7556","kind":"listing-batch","status":"pending","processed":0,"total":2,"result":null,"error":null,"pending_tool":null,"decision":null}
```

Next poll, `200` at 18:13:30Z. This is the mid-run GET. The API was killed at 18:13:31Z, before another poll.

```http
GET /jobs/0e54e7c6cfa14f919b943f0b354a7556
```

```json
{"id":"0e54e7c6cfa14f919b943f0b354a7556","kind":"listing-batch","status":"running","processed":0,"total":2,"result":null,"error":null,"pending_tool":null,"decision":null}
```

```bash
curl.exe -sS http://127.0.0.1:8000/jobs/0e54e7c6cfa14f919b943f0b354a7556 -H "Authorization: Bearer <redacted>"
```

### 3. GET after the API was started again

`200` at 18:16:53Z. The worker had already finished the job during the outage.

```http
GET /jobs/0e54e7c6cfa14f919b943f0b354a7556
```

```json
{"id":"0e54e7c6cfa14f919b943f0b354a7556","kind":"listing-batch","status":"done","processed":2,"total":2,"result":[{"error":"max_steps","stop":"max_steps"},{"stop":"answer","answer":"The offering price per unit at Lund Pointe Apartments is $126,000, calculated from the offering price of $3,150,000 and the unit count of 25 [pdfs__Lund-PointeApts_OfferingMemorandum#618ea36c78ee63e88b865d1a80a8cc657ae939a5da9cfe8ae5f04cff416c44c6].","tool_status":"ok"}],"error":null,"pending_tool":null,"decision":null}
```

```bash
curl.exe -sS http://127.0.0.1:8000/jobs/0e54e7c6cfa14f919b943f0b354a7556 -H "Authorization: Bearer <redacted>"
```

### 4. Recovery POST (same body, new id)

`202` at 18:16:53Z

```http
POST /jobs/listing-batch
```

Same JSON body as the create call.

```json
{"job_id":"e33d142b7b984733b52c77ac7e0835ec"}
```

```bash
curl.exe -sS -X POST http://127.0.0.1:8000/jobs/listing-batch -H "Authorization: Bearer <redacted>" -H "Content-Type: application/json" -d "{\"questions\":[\"What is the asking price per residential unit at 1028 Johnson Street in Kingston? Divide the asking price by the number of residential units.\",\"What is the offering price per unit at Lund Pointe Apartments in Port Orchard? Divide the offering price by the unit count.\"]}"
```

One GET of the new id, `200` at 18:16:53Z, so the POST was accepted. The old id was not waited on and was not run again by this POST.

```json
{"id":"e33d142b7b984733b52c77ac7e0835ec","kind":"listing-batch","status":"pending","processed":0,"total":2,"result":null,"error":null,"pending_tool":null,"decision":null}
```

GET of the old id again, same second, still `done` 2/2 (same result body as section 3).

The worker picked up the new id in the second before it was stopped. A Redis read after both processes were dead showed that id `running`, `processed` 0, `total` 2. arq had queued a retry (`arq:queue` member `run:e33d142b7b984733b52c77ac7e0835ec`, `arq:retry` = 1). Those arq keys were deleted after this note was taken so a later worker would not spend a model call on it. The job record was left in place.

## What the API restart dropped

The API process and its clients. Not the agent.

The first kill took PIDs 99056 and 98832. That process only enqueues. The listing-batch agent was in the worker, which stayed up. Redis moved from `running` 0/2 at the kill, to `running` 1/2 at 18:13:54, to `done` 2/2 at 18:14:00, with port 8000 closed. `GET /jobs/{id}` after the API came back is how a caller sees that. This time it was already `done`.

ADR 0002 (in-process `BackgroundTasks`, agent session only in the API) would have frozen `running` with `processed` short of `total` until the record TTL, and a new API would not resume it. This run did not do that. ADR 0003 is what ran: the worker kept the loop and finished the old id. A second POST does not resume the old id; it creates another one. The old id stayed `done`.

Killing the worker is the case the README says leaves the last saved index for a new `job-worker` to retry. This run killed the worker only at the end, on the new id, and did not start another worker, so that retry was not executed. The queued retry was removed on purpose after the record above.
