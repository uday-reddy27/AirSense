import { Component } from "react";
import { reportError } from "../report";

/** Keeps one broken component (for example the map) from blanking the whole app. */
export default class ErrorBoundary extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) { return { error }; }
  componentDidCatch(error, info) { console.error("UI error:", error, info.componentStack); reportError(error); }
  render() {
    if (!this.state.error) return this.props.children;
    if (this.props.inline) return <div className="boundary inline" role="alert">{this.props.label || "This part could not be shown."} <button className="link-btn" onClick={() => this.setState({ error: null })}>Try again</button></div>;
    return (
      <div className="boundary" role="alert">
        <h1>Something went wrong</h1>
        <p className="muted">The page hit an unexpected error. Your saved cities are safe.</p>
        <button className="btn" onClick={() => location.reload()}>Reload AirSense</button>
      </div>
    );
  }
}
