# GCF Web — Frontend

Next.js 16 frontend for the General Classification Framework.

## Stack

- **Framework**: Next.js 16 (App Router)
- **UI**: React 19 + Tailwind CSS v4 + shadcn/ui
- **State**: TanStack Query (server state) + Zustand (client state)
- **Theme**: Cyberpunk dark theme with neon accents

## Development

```bash
npm install
npm run dev     # http://localhost:3000
npm run build   # Production build
npm run lint    # ESLint
```

## Structure

```
src/
├── app/                    # Next.js pages
│   ├── page.tsx            # Home (project list)
│   ├── projects/[id]/      # Project detail + AL stepper
│   └── workbench/[projectId]/ # Annotation workbench
├── components/
│   ├── al/                 # Active learning components
│   │   ├── al-stepper.tsx  # Step visualization with cycle arrows
│   │   └── step-panels.tsx # Panel for each AL step
│   └── ui/                 # shadcn/ui components
├── lib/
│   └── api.ts              # API client (typed endpoints)
└── stores/                 # Zustand stores
```

## API

The frontend connects to the FastAPI backend at `http://localhost:8001/api/v1`.
All API calls are defined in `src/lib/api.ts` with full TypeScript types.
