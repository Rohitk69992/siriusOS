import { Component, type ErrorInfo, type ReactNode } from 'react';
import { ErrorState } from '@/components/shared/ErrorState';

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends Component<{ children: ReactNode }, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false, message: '' };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error?.message || 'An unexpected rendering error occurred.',
    };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('SiriusOS ErrorBoundary caught error:', error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen celestial-atmosphere flex items-center justify-center p-6">
          <ErrorState
            title="Workspace view interrupted"
            message={this.state.message}
            onRetry={() => {
              this.setState({ hasError: false, message: '' });
              window.location.href = '/';
            }}
          />
        </div>
      );
    }

    return this.props.children;
  }
}
