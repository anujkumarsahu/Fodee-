import { Component, type ReactNode } from "react";

/** Last line of defence: a render crash shows a friendly screen instead of a blank page. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error: unknown) { console.error("UI crash", error); }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="grid min-h-screen place-items-center p-6 text-center">
        <div><h1 className="text-2xl">Something went wrong</h1><p className="mt-2 text-muted">Please reload. If it keeps happening, contact Fodee support.</p>
          <button className="btn-primary mt-5" onClick={() => location.reload()}>Reload</button></div>
      </div>
    );
  }
}
