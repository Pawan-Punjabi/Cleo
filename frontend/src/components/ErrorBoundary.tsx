import React from 'react';
import { TriangleAlert } from 'lucide-react';

interface ErrorBoundaryProps {
  children: React.ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error('CLEO UI error:', error, info.componentStack);
  }

  handleReset = () => {
    this.setState({ error: null });
  };

  render() {
    if (!this.state.error) {
      return this.props.children;
    }

    return (
      <div className="h-screen w-screen bg-[var(--cleo-canvas)] text-[var(--cleo-ink)] flex items-center justify-center p-6">
        <div className="max-w-md w-full rounded-[24px] border border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] p-6 space-y-3">
          <h1 className="text-[13px] font-semibold flex items-center gap-2">
            <TriangleAlert className="w-4 h-4 text-[var(--studio-warning)]" aria-hidden="true" />
            Something went wrong
          </h1>
          <p className="text-xs text-black/60 leading-relaxed">
            The CLEO studio hit an unexpected error. Your generated runs are unaffected.
          </p>
          <pre className="text-[11px] font-mono text-[var(--studio-text-muted)] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] rounded-[8px] p-2 overflow-x-auto">
            {this.state.error.message}
          </pre>
          <div className="flex flex-wrap gap-2 pt-1">
            <button
              type="button"
              onClick={this.handleReset}
              className="rounded-[50px] px-5 min-h-[40px] bg-[var(--cleo-primary)] hover:bg-[#1a1a1a] text-[var(--cleo-on-primary)] font-medium text-[13px] transition-colors cursor-pointer"
            >
              Try again
            </button>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="rounded-[50px] px-5 min-h-[40px] bg-[var(--cleo-canvas)] hover:bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] text-[var(--cleo-ink)] font-medium text-[13px] transition-colors cursor-pointer"
            >
              Reload studio
            </button>
          </div>
        </div>
      </div>
    );
  }
}
