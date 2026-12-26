# Lens: UI, Web Frontends & Desktop Frame Loops

Load when auditing or optimizing React/web apps, Electron/Tauri UIs, or interactive desktop/editor render loops.

## Build discipline

- **Measure production builds only** (`vite build && vite preview`, `next build && next start`, release desktop builds). Dev mode — especially React `StrictMode` — intentionally double-invokes renders and effects, inflating render counts and timings.

## Deterministic counts & profiling to capture first

- **Render & DOM counts:** component re-renders per interaction (React Profiler / counter in prod/profiling build), mounted DOM nodes (especially in lists/tables), forced synchronous layouts/reflows, canvas/GPU draws per frame.
- **Main-thread & responsiveness:** long tasks (>50 ms blocking input, >16.6 ms / 4.16 ms dropping frames at 60/240 Hz), Interaction to Next Paint (INP), input-to-paint latency.
- **Load & network:** JS/CSS transfer & parsed bundle bytes, critical-path request waterfalls, hydration time, memory / detached DOM nodes / retained event listeners.
- **Tools:** React DevTools Profiler (production profiling build), browser Performance/Coverage/Network traces (or Playwright trace/CDP `Performance.getMetrics`), bundle analyzer (`vite-bundle-visualizer`, `webpack-bundle-analyzer`, `esbuild --metafile`), desktop profiler (`sample` / Instruments).

## High-ROI architectural & structural levers (slowest first)

1. **Eliminate request & hydration waterfalls (Network — 2–10×):**
   - Lift child-component fetches to route/loader level so independent data fetches run in parallel instead of cascading mount → fetch → render → child fetch.
   - Prefetch critical data/chunks on route intent; drop unused polyfills and giant barrel imports (`import { x } from 'big-lib'` pulling whole trees) via code splitting and lazy routes.
2. **Cut unnecessary work per frame/interaction (2–50×):**
   - **Virtualize large lists/tables** (>100–200 visible/offscreen items) so DOM/layout work scales with viewport size, not dataset size.
   - **Kill render cascades:** colocate fast-changing state (hover, typing, scroll, selection) close to leaf components instead of top-level Context/store subscriptions that re-render the whole tree; avoid recreating inline objects/callbacks/derived arrays on every render when passed to heavy memoized subtrees.
   - **Batch DOM reads before writes** (prevent read→write→read layout thrashing inside loops); animate `transform`/`opacity` on the compositor rather than `top`/`left`/`width`/`height`.
3. **Unblock the main thread:**
   - Offload heavy parsing, diffing, search/indexing, syntax highlighting, or crypto to Web Workers / background threads; chunk incremental work across frames or use debounced/self-paced updates rather than re-computing on every raw keystroke/scroll/websocket message.
   - Cache expensive derived views with explicit invalidation keys (4-Line Cache Gate) rather than recomputing $O(N)$ sorts/filters on every render.

## Safety floor & traps (must pass review)

- **Stale closures & broken reactivity:** over-eager `useMemo`/`React.memo`/manual caching with missing dependencies causes silently stale UI — fix state colocation and data flow first before sprinkling memoization.
- **Accessibility & UX parity:** virtualization and lazy loading must preserve keyboard navigation, focus restoration, screen-reader semantics, find/scroll behavior, and error/loading states.
- **Memory & listener leaks:** every Web Worker, `IntersectionObserver`, `ResizeObserver`, animation frame, timer, and store/DOM listener must clean up on unmount.
