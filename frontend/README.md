# PakComply frontend

React 19 + TypeScript + Vite single-page app for the PakComply dashboard. See the [root README](../README.md) for the full project layout.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Start the Vite dev server on http://localhost:5173 |
| `npm run build` | Type-check and build to `dist/` |
| `npm test` | Run Vitest, React Testing Library and axe-core accessibility tests |
| `npm run lint` | Run Oxlint |
| `npm run preview` | Serve the production build locally |

## Source layout

| Folder | Contents |
|---|---|
| `src/api/` | Axios client (base URL `/api`) and React Query hooks |
| `src/components/` | Shared UI components, each with a `.module.css` file |
| `src/views/` | Page-level screens |
| `src/i18n/` | `react-i18next` config and `en` / `ur` locale files |
| `src/mocks/` | Mock Service Worker handlers and fixture data |
| `src/styles/` | Design tokens (`tokens.css`) |
| `src/test/` | Test setup and the accessibility suite |
| `src/types/` | Shared TypeScript types |

Tests sit next to the code they cover, in `__tests__/` folders.

The API contract lives at [`docs/api/openapi.yaml`](../docs/api/openapi.yaml).
