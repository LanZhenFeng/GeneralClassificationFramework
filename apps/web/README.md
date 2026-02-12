# GCF Web — Frontend

Next.js 16 frontend for the General Classification Framework.

## Stack

- **Framework**: Next.js 16 (App Router)
- **UI**: React 19 + Tailwind CSS v4 + shadcn/ui
- **State**: TanStack Query (server state management with cache & polling)
- **Visualization**: @xyflow/react (lineage DAG), Recharts (charts), Konva (canvas)
- **Theme**: Cyberpunk dark theme with neon accents (cyan, magenta, green)

## Development

```bash
npm install
npm run dev     # http://localhost:3000
npm run build   # Production build
npm run lint    # ESLint
```

## Environment

Create `.env.local` if you need to override the API URL:

```
NEXT_PUBLIC_API_URL=http://localhost:8001/api/v1
```

## Structure

```
src/
├── app/                       # Next.js pages
│   ├── page.tsx               # Home (hero + feature grid)
│   ├── projects/
│   │   ├── page.tsx           # Project list
│   │   └── [id]/
│   │       ├── page.tsx       # Project detail + AL stepper
│   │       └── images/page.tsx # Image browser
│   └── workbench/
│       └── [projectId]/page.tsx  # Full-screen annotation workbench
├── components/
│   ├── al/                    # Active learning components
│   │   ├── al-stepper.tsx     # 6-step AL workflow visualization
│   │   └── step-panels.tsx    # Panel for each AL step
│   ├── lineage/               # Data lineage components
│   │   ├── lineage-dag.tsx    # ReactFlow DAG visualization
│   │   ├── snapshot-diff.tsx  # Snapshot comparison
│   │   └── experiment-compare.tsx  # Experiment comparison
│   └── ui/                    # shadcn/ui components
├── hooks/                     # Custom React hooks
│   ├── use-annotation-flow.ts
│   ├── use-canvas-gestures.ts
│   ├── use-image-preload.ts
│   ├── use-workbench-keyboard.ts
│   └── use-workbench-navigation.ts
└── lib/
    ├── api.ts                 # Typed API client (all endpoints)
    ├── query-provider.tsx     # TanStack Query configuration
    └── utils.ts               # Utility functions
```

## API

The frontend connects to the FastAPI backend at `http://localhost:8001/api/v1`.
All API calls are defined in `src/lib/api.ts` with full TypeScript types.
