# Coligo web app

One React app with two faces: the staff portal at `/` and the public student chat at `/demo`.
The look comes from Invo AI, with soft, rounded corners.

## Run it

```bash
make dev        # the API, on http://localhost:8000
make web-dev    # this app with hot reload, on http://localhost:5173
```

`make web` builds it to `web/dist`, and the API then serves it on its own port. `make web-check`
runs the linter, the tests and the build. To use an API on another address, set `COLIGO_API_URL`
before `make web-dev`.

The first account is made from `ADMIN_EMAIL` and `ADMIN_PASSWORD` when the API starts and no super
admin exists yet. Use a real-looking address: names such as `admin@coligo.local` are refused.

## Who can do what

| Role | Reach |
|---|---|
| Super admin | Every college, everything |
| College admin | Their unit and every unit below it |
| Department head | Their unit; manages its staff |
| Staff | Their unit, in the modules they were given |
| Auditor | Reads everything in their unit and below, changes nothing |

Each account also has None, View or Edit per module. The app hides what a person cannot use, but the
server decides: `api/core/access.py` adds the allowed colleges to every query.

## Where things are

| Path | What |
|---|---|
| `src/router.tsx` | Pages and who may open them |
| `src/features/` | One file per page |
| `src/components/charts.tsx` | Line chart, trend chart, heatmap, bar list |
| `src/components/ui`, `common`, `layout` | Shared parts |
| `src/lib/types.ts` | API shapes; keep in step with `api/schemas/portal.py` |
| `src/index.css` | Colours, corner sizes, shadows |
